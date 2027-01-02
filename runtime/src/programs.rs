//! Programs of the server that jobs start. A run waits as a row, saved together with
//! what the job did. The server that visitors ask never starts one: `app work` does,
//! which is a process of its own. What a program says and how it ends become jobs, each
//! saved together with the row, so nothing is told twice or gets lost on the way.
//!
//! Between that worker and each program is a small process, see `hold.rs`.
use crate::db::Pool;
use crate::schema::{OURS, PLAIN};
use crate::server::{guarded, App, COMMIT_TIME, MAX_ARENA, STOP_TIME};
use crate::tls::Database;
use crate::hold::{Wants, WORKERS};
use crate::{Bad, Column, Ctx, FileId, Json, Query, Req, SecretKey, Stop, Table};
use bumpalo::Bump;
use rustix::fs::{openat, Mode, OFlags, CWD};
use rustix::process::{kill_process_group, Pid, Signal};
use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::io::{Read as _, Write as _};
use std::os::fd::OwnedFd;
use std::os::unix::fs::{DirBuilderExt, OpenOptionsExt};
use std::os::unix::net::UnixStream;
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::rc::Rc;
use std::sync::OnceLock;
use std::time::{Duration, Instant};
use tokio::io::{AsyncRead, AsyncReadExt, AsyncWriteExt};
use tokio::sync::{mpsc, watch, Mutex};
use tokio::task::JoinSet;
use tokio::time::{sleep, sleep_until, timeout};
use tokio_postgres::Client;

const LIST: Column = Column { sql: "text[]", ..PLAIN };
const TIME: Column = Column { sql: "timestamp with time zone", null: true, ..PLAIN };
/// Runs that wait for a worker, or that one is busy with. A row is taken once and never
/// again, and goes when the run is over, so nobody can write for a run that has ended.
pub const PROGRAMS_TABLE: Table = Table {
    name: "op_program",
    columns: &[
        Column { name: "name", ..PLAIN },
        // The id of the row that the run is about, as JSON.
        Column { name: "whose", ..PLAIN },
        Column { name: "args", ..LIST },
        // The job that hears it, and what its values are called.
        Column { name: "heard", ..LIST },
        Column { name: "ended", ..LIST },
        // Whom it counts for, as in `op_job`.
        Column { name: "starter", null: true, ..PLAIN },
        Column { name: "since", sql: "timestamp with time zone", default: Some("now()"), ..PLAIN },
        Column { name: "taken", ..TIME },
        // The last sign of life of the worker that has it.
        Column { name: "seen", ..TIME },
        Column { name: "stop", sql: "boolean", default: Some("false"), ..PLAIN },
        Column { name: "parts", sql: "bigint", default: Some("0"), ..PLAIN },
        // What it gets to read, line by line, and whether that is all.
        Column { name: "input", default: Some("'{}'"), ..LIST },
        Column { name: "closed", sql: "boolean", default: Some("false"), ..PLAIN },
        // The files that it gets, by the names that they have there.
        Column { name: "called", default: Some("'{}'"), ..LIST },
        Column { name: "files", sql: "bigint[]", default: Some("'{}'"), ..PLAIN },
        // Which try this is, for one that goes on where another was lost.
        Column { name: "tries", sql: "bigint", default: Some("1"), ..PLAIN },
    ],
    // For the next one to take: what runs, what waits of one person, and what waits of all
    // people or of the program itself, in the order in which it came.
    indexes: &[
        "(\"starter\")", "(\"starter\") WHERE \"taken\" IS NOT NULL", "(\"starter\", \"id\") WHERE \"taken\" IS NULL",
        "(\"id\") WHERE \"taken\" IS NULL AND \"starter\" IS NOT NULL", "(\"id\") WHERE \"taken\" IS NULL AND \"starter\" IS NULL",
    ],
    uniques: &["\"name\", \"whose\""],
    ..OURS
};

macro_rules! waits {
    ($whose:literal) => {
        concat!("(SELECT id FROM op_program WHERE taken IS NULL AND name = ANY($1) AND ", $whose, " ORDER BY id LIMIT 1 FOR UPDATE SKIP LOCKED)")
    };
}
/// Whoever has the fewest that run comes first, and of those whoever waits longest.
///
/// That must not take longer with every one that waits. So this first looks for the one that
/// waits longest of someone who has nothing that runs: of people, where it passes over those
/// of the few who have, which are a hundred each at most, and of the program itself. If there
/// is nobody like that, it takes the first of each who has something that runs, and of those
/// the one with the fewest. Each of these finds its one by an index of its own, in the order
/// that it needs. What it has locked and does not take is free again at once.
///
/// What runs is asked for as a time between two others, because then Postgres expects few
/// rows also when it has not counted them yet, and does not read the whole table.
const TAKE: &str = concat!(
    "WITH busy AS (SELECT starter, count(*) AS n FROM op_program WHERE taken BETWEEN '-infinity' AND 'infinity' GROUP BY starter) \
     UPDATE op_program SET taken = now(), seen = now() WHERE id = coalesce((SELECT id FROM (SELECT id FROM ",
    waits!("starter IS NOT NULL AND starter <> ALL($2) AND starter <> ALL(ARRAY(SELECT starter FROM busy WHERE starter IS NOT NULL))"), " people UNION ALL SELECT id FROM ",
    waits!("starter IS NULL AND NOT EXISTS (SELECT FROM busy WHERE starter IS NULL)"), " own) first ORDER BY id LIMIT 1), \
     (SELECT w.id FROM busy CROSS JOIN LATERAL (SELECT id FROM ", waits!("starter = busy.starter"), " one UNION ALL SELECT id FROM ", waits!("starter IS NULL AND busy.starter IS NULL"), " own) w \
     WHERE busy.starter IS NULL OR busy.starter <> ALL($2) ORDER BY busy.n, w.id LIMIT 1)) RETURNING id, name, args, starter, called, files, whose, parts"
);
/// What is new for those that run. Each worker knows how many lines it has passed on already.
const LOOK: &str = "SELECT p.id, p.stop, p.closed, p.input[m.had + 1:] FROM op_program p JOIN unnest($1::bigint[], $2::int[]) m(id, had) ON m.id = p.id";
const SIGN: &str = "UPDATE op_program p SET seen = now() FROM unnest($1::bigint[], $2::int[]) m(id, had) WHERE m.id = p.id RETURNING p.id, p.stop, p.closed, p.input[m.had + 1:]";
/// Saves the next part of what came out. When this is asked again because nobody knows
/// whether it went well, it does nothing the second time.
const SAVE: &str = "WITH run AS (UPDATE op_program SET parts = $2 WHERE id = $1 AND parts + 1 = $2 RETURNING heard, whose, starter) \
     INSERT INTO op_job (name, input, starter) \
     SELECT heard[1], jsonb_build_object(heard[2], whose::jsonb, heard[3], $2::bigint, heard[4], to_jsonb($3::text[])), starter FROM run";
// When someone wanted it to stop, it was stopped, also when its worker was gone before that
// happened. Or the app would start it again, which is the one thing that they did not want.
macro_rules! end {
    ($which:literal, $how:literal, $code:literal, $errors:literal) => {
        end!($which, $how, $code, $errors, "", "'{}'::jsonb")
    };
    ($which:literal, $how:literal, $code:literal, $errors:literal, $made:literal, $files:literal) => {
        concat!("WITH run AS (DELETE FROM op_program WHERE ", $which, " RETURNING name, ended, whose, starter, parts, tries, stop)", $made, " INSERT INTO op_job (name, input, starter) \
             SELECT ended[1], jsonb_build_object(ended[2], whose::jsonb, ended[3], jsonb_build_object('how', CASE WHEN stop AND ", $how, "::text = 'lost' THEN 'stopped' ELSE ", $how, "::text END, 'code', ", $code, "::bigint, 'errors', ", $errors, "::text, 'parts', parts, 'tries', tries, 'files', ", $files, ")), starter FROM run RETURNING id")
    };
}
const END: &str = end!("id = $1", "$2", "$3", "$4");
/// The same with files that it has made. Nothing goes by them until the job at the end has saved
/// them in a row, and that can take some tries. So they are not cleared away before that.
const END_WITH: &str = end!("id = $1", "$2", "$3", "$4",
    ", made AS (INSERT INTO op_file (name, kind, data, created) SELECT f.name, f.kind, f.data, now() + interval '7 days' \
     FROM run, unnest($5::text[], $6::text[], $7::bytea[]) f(name, kind, data) RETURNING id, name)",
    "(SELECT coalesce(jsonb_object_agg(made.name, made.id), '{}') FROM made)");
const CALL_OFF: &str = end!("name = $1 AND whose = $2 AND taken IS NULL", "'stopped'", "NULL", "''");
/// Of these, the worker is gone. Nobody starts them again: what they did stays done.
const LOST: &str = end!("taken IS NOT NULL AND seen < now() - interval '60 seconds'", "'lost'", "NULL", "''");
/// After a clock of the database that was ahead, a sign of life can be from the future. So it
/// counts from now: who is still there gives the next one soon, and who is gone is lost in a minute.
const AHEAD: &str = "UPDATE op_program SET seen = now() WHERE taken IS NOT NULL AND seen > now() + interval '60 seconds'";
/// The app has no such program any more, so no worker takes these. Not at once, because
/// while an app is updated, a newer version of it can have programs that this one does not know.
const UNKNOWN: &str = end!("taken IS NULL AND name <> ALL($1) AND since < now() - interval '1 day'", "'none'", "NULL", "'The app has no program ' || name || ' any more'");
/// Whether something of a program can come at any moment, or as soon as a worker starts. Of one
/// that was taken, the first is so until its row is gone: when its worker is gone, someone
/// still says that it is lost.
const BUSY: &str = "SELECT EXISTS (SELECT FROM op_program WHERE taken IS NOT NULL OR since > now() - interval '60 seconds'), EXISTS (SELECT FROM op_program)";

/// How often the worker looks for new runs, and for those that someone wants to stop.
const LOOK_AGAIN: Duration = Duration::from_millis(500);
/// How often it gives a sign of life. After `ALONE` without one that arrived, it ends its
/// programs, and after a minute others say that they are lost.
const SIGN_AGAIN: Duration = Duration::from_secs(5);
const ALONE: Duration = Duration::from_secs(40);
const LOST_AGAIN: Duration = Duration::from_secs(20);
/// How long it only takes programs that wait, before it looks after those that run again.
const TAKING: Duration = Duration::from_secs(1);
/// How long a program gets to end by itself, and how long until nobody waits any more.
pub(crate) const POLITE: Duration = Duration::from_secs(5);
pub(crate) const SWEEP: Duration = Duration::from_secs(5);
/// How long it gets to ask for a token before each start, how often it tries that, and how long
/// it waits in between.
const TOKEN_TIME: Duration = Duration::from_secs(60);
const TOKEN_TRIES: usize = 3;
const TOKEN_AGAIN: Duration = Duration::from_secs(2);
const AT_LAST: Duration = Duration::from_secs(20);
const STOP_WRITING: Duration = Duration::from_secs(2);
/// When a program ends because the whole service does, `hold` hears of that so soon.
pub(crate) const AS_WELL: Duration = Duration::from_millis(50);
/// What came out waits this long for more.
const GATHER: Duration = Duration::from_millis(200);
/// The longest line, and the most in one part. A longer line becomes more of them.
const LONGEST: usize = 16_000;
const PART_LINES: usize = 200;
const PART_BYTES: usize = 64_000;
/// The most that one run may say in all, and how much of its errors is kept. Many short lines
/// are little to read, but a lot of jobs.
const MOST: usize = 10_000_000;
const MOST_LINES: usize = 200_000;
const ERRORS: usize = 4_000;
/// What a program can get to read: lines, and bytes in all and in one. A terminal cuts off a
/// line that is longer than about 4,000.
const MOST_INPUT: i64 = 1_000;
const INPUT_BYTES: i64 = 1_000_000;
const INPUT_LINE: usize = 100_000;
const TERMINAL_LINE: usize = 4_000;
/// A file goes to a program in pieces of this size.
const PIECE: i32 = 1 << 20;
/// How many processes and threads one program can have, where there is a group for it.
const MOST_PROCESSES: usize = 4096;

/// A program that the app declares. Where it is and what it gets are settled before the
/// first job starts it.
pub struct Runs {
    pub(crate) name: &'static str,
    most: Duration,
    silent: Duration,
    pub(crate) more: More,
    how: OnceLock<How>,
}
/// What only some programs have.
pub struct More {
    pub input: bool,
    pub terminal: bool,
    /// Megabytes, and processors. 0 stands for no limit.
    pub memory: u64,
    pub processors: u64,
    /// The files that it makes, and how large each can be.
    pub gives: &'static [(&'static str, u64)],
    /// Whether something in its environment is asked for just before each start.
    pub fresh: bool,
}
/// What a program gets just before it starts: the name that it has there, the function that gave
/// it, and the token, if there is one.
pub type Token<'a> = (&'static str, &'static str, Option<SecretKey<'a>>);
#[derive(Clone)]
struct How {
    path: String,
    env: Vec<(&'static str, String)>,
    /// The keys among that, longest first, and what is written in place of each.
    keys: Vec<(String, String)>,
}
impl How {
    /// What is written in place of each key. A key can be a part of a longer one. What a program
    /// says is looked at line by line, so of a key with more of them, each line counts as well.
    /// Only not a short one, like a `}`, which can be anything.
    fn hides(&mut self, more: impl Iterator<Item = (String, String)>) {
        for (key, name) in more {
            if key.contains(['\n', '\r']) {
                let whole = key.trim();
                self.keys.extend(key.split(['\n', '\r']).map(str::trim).filter(|l| l.len() >= 8 || !l.is_empty() && *l == whole).map(|l| (l.to_string(), name.clone())));
            }
            self.keys.push((key, name));
        }
        self.keys.sort_by_key(|k| std::cmp::Reverse(k.0.len()));
    }
}
impl Runs {
    pub const fn new(name: &'static str, most: u64, silent: u64, more: More) -> Self {
        Runs { name, most: Duration::from_secs(most), silent: Duration::from_secs(silent), more, how: OnceLock::new() }
    }
    pub fn ready(&self, path: &str, env: Vec<(&'static str, String)>, keys: Vec<(&'static str, SecretKey)>) -> Result<(), String> {
        if !path.starts_with('/') {
            return Err(format!("the program {}: its path has to be a whole one, from the first `/`", self.name));
        }
        let mut how = How { path: path.into(), env, keys: vec![] };
        how.hides(keys.into_iter().filter(|k| !k.1.0.is_empty()).map(|(name, k)| (k.0.to_string(), format!("[{name}]"))));
        let _ = self.how.set(how);
        Ok(())
    }
}

/// How a run ended.
#[derive(Clone, Copy)]
pub struct Ended<'a> {
    how: &'a str,
    code: Option<i64>,
    errors: &'a str,
    parts: i64,
    tries: i64,
    files: &'a [(&'a str, i64)],
}
impl<'a> Ended<'a> {
    pub fn read(j: &mut Json<'a>) -> Result<Self, Bad> {
        let (mut how, mut code, mut errors, mut parts) = (None, None, None, None);
        let arena = j.arena;
        // An older version did not say these.
        let mut tries = None;
        let mut files = crate::List::new_in(arena);
        j.object(|j, n| match n {
            "how" => j.member(&mut how, "how", Json::text),
            "code" => j.member(&mut code, "code", Json::int),
            "errors" => j.member(&mut errors, "errors", Json::text),
            "parts" => j.member(&mut parts, "parts", Json::int),
            "tries" => j.member(&mut tries, "tries", Json::int),
            "files" => j.object(|j, n| {
                files.push((&*arena.alloc_str(n), j.int()?));
                Ok(())
            }),
            _ => j.skip(),
        })?;
        Ok(Ended { tries: tries.flatten().unwrap_or(1), files: files.into_bump_slice(), how: crate::given("how", how)?, code: code.flatten(), errors: crate::given("errors", errors)?, parts: crate::given("parts", parts)? })
    }
    pub fn ok(self) -> bool {
        self.how == "status" && self.code == Some(0)
    }
    pub fn stopped(self) -> bool {
        self.how == "stopped"
    }
    pub fn lost(self) -> bool {
        self.how == "lost"
    }
    pub fn code(self) -> Option<i64> {
        self.code.filter(|_| self.how == "status")
    }
    pub fn errors(self) -> &'a str {
        self.errors
    }
    pub fn parts(self) -> i64 {
        self.parts
    }
    /// 1 for the first, and one more each time that it was started again.
    pub fn tries(self) -> i64 {
        self.tries
    }
    /// A file that it has made, if it did.
    pub fn file(self, name: &str) -> Option<FileId> {
        self.files.iter().find(|f| f.0 == name).map(|f| FileId(f.1))
    }
    pub fn why(self) -> &'static str {
        match (self.how, self.code) {
            ("status", Some(0)) => "it ended well",
            ("status", _) => "it ended with an error",
            ("signal", _) => "something ended it by force",
            ("stopped", _) => "it was stopped",
            ("slow", _) => "it took too long",
            ("silent", _) => "it said nothing for too long",
            ("much", _) => "it said too much",
            ("memory", _) => "it needed too much memory",
            ("none", _) => "it could not be started",
            _ => "the server that it ran on stopped",
        }
    }
}

impl<'a> Ctx<'a> {
    /// Lets a worker start one, if this job ends well.
    #[allow(clippy::too_many_arguments)]
    pub async fn start_program(&self, add: &Query, name: &str, whose: &str, args: &[String], heard: &[&str], ended: &[&str], files: &[(&str, FileId)]) -> Result<(), Stop> {
        let (called, files): (Vec<&str>, Vec<i64>) = files.iter().map(|f| (f.0, f.1.0)).unzip();
        let free = self.signed.get() || self.chosen.get();
        if self.exec(add, &[&name, &whose, &args, &heard, &ended, &(!free).then(|| self.sender()), &called, &files]).await? == 0 {
            return Err(Stop::Invalid(format!("{name} still runs for {whose}, or 100 that the same person has started are not done yet")));
        }
        Ok(())
    }
    /// Goes on with one whose worker is gone, if it can be tried again. Gives whether it does.
    #[allow(clippy::too_many_arguments)]
    pub async fn start_again(&self, add: &Query, name: &str, whose: &str, args: &[String], heard: &[&str], ended: &[&str], files: &[(&str, FileId)], how: Ended<'_>, most: i64) -> Result<bool, Stop> {
        if !how.lost() || how.tries > most {
            return Ok(false);
        }
        let (called, files): (Vec<&str>, Vec<i64>) = files.iter().map(|f| (f.0, f.1.0)).unzip();
        let free = self.signed.get() || self.chosen.get();
        // The numbers of its parts go on, so what came out of both stays apart and in order. When
        // there is one already, someone else has started it, and that one goes on.
        self.exec(add, &[&name, &whose, &args, &heard, &ended, &(!free).then(|| self.sender()), &called, &files, &how.parts, &(how.tries + 1)]).await?;
        Ok(true)
    }
    /// The id that a run is about, for a function that gives it a token.
    pub fn whose<T>(&self, whose: &'a str, read: impl FnOnce(&mut Json<'a>) -> Result<T, Bad>) -> Result<T, Stop> {
        Json::read(self.arena, whose, false, read).map_err(|b| Stop::Internal(format!("another version of the program started it, with something else: {b}")))
    }
    /// Gives one that waits or runs a line to read. For one that is over, there is nothing to do.
    pub async fn tell_program(&self, p: &Runs, whose: &str, line: &str) -> Result<(), Stop> {
        let most = if p.more.terminal { TERMINAL_LINE } else { INPUT_LINE };
        let why = if line.contains(['\n', '\r', '\0']) || p.more.terminal && line.contains(|c: char| c.is_control() && c != '\t') {
            // More lines would be more answers than the one that this is.
            "gets one line at a time, and there is a line break in this one, or another character that is a command there"
        } else if line.len() > most {
            "gets lines that are not that long"
        } else {
            let fits = "UPDATE op_program SET input = input || $3::text WHERE name = $1 AND whose = $2 AND NOT closed \
                        AND cardinality(input) < $4 AND octet_length(array_to_string(input, '')) + octet_length($3) <= $5 RETURNING id";
            if !self.own(fits, &[&p.name, &whose, &line, &(MOST_INPUT as i32), &(INPUT_BYTES as i32)]).await?.is_empty()
                || self.own("SELECT id FROM op_program WHERE name = $1 AND whose = $2 AND NOT closed", &[&p.name, &whose]).await?.is_empty()
            {
                return Ok(());
            }
            "has got as much as one run can get"
        };
        Err(Stop::Invalid(format!("{} {why}", p.name)))
    }
    /// Says that nothing more comes for it to read.
    pub async fn close_program(&self, p: &Runs, whose: &str) -> Result<(), Stop> {
        self.own("UPDATE op_program SET closed = true WHERE name = $1 AND whose = $2", &[&p.name, &whose]).await?;
        Ok(())
    }
    pub async fn stop_program(&self, name: &str, whose: &str) -> Result<(), Stop> {
        // One that waits is over at once. If a worker takes it just now, the first of these
        // waits for that and finds nothing, and the second one sees that it runs.
        if self.own(CALL_OFF, &[&name, &whose]).await?.is_empty() {
            self.own("UPDATE op_program SET stop = true WHERE name = $1 AND whose = $2", &[&name, &whose]).await?;
        }
        Ok(())
    }
}

/// Keeps other processes of the same user from reading what is in the environment of this
/// one, like the address of the database and the keys of the app.
pub(crate) fn hide() {
    use rustix::process::{set_dumpable_behavior, DumpableBehavior};
    if let Err(e) = set_dumpable_behavior(DumpableBehavior::NotDumpable) {
        log!("[note] The programs that this app starts could read its keys: {e}.");
    }
}
/// Says of runs whose worker is gone that they are over, and of those that no worker takes.
pub(crate) async fn lost(db: &Client, names: &[&str]) -> Result<(), tokio_postgres::Error> {
    db.execute(AHEAD, &[]).await?;
    match db.execute(LOST, &[]).await? {
        0 => {}
        n => log!("[note] {n} programs are lost, because the worker that ran them has stopped."),
    }
    match db.execute(UNKNOWN, &[&names]).await? {
        0 => {}
        n => log!("[note] {n} programs that waited do not start, because the app does not have them any more."),
    }
    Ok(())
}
/// How long the server can rest until it looks for news of programs, if there can be any.
pub(crate) async fn news(db: &Client) -> Result<Option<Duration>, tokio_postgres::Error> {
    let r = db.query_one(BUSY, &[]).await?;
    Ok(match (r.get(0), r.get(1)) {
        (true, _) => Some(Duration::from_millis(300)),
        (_, true) => Some(Duration::from_secs(1)),
        _ => None,
    })
}

// ---- the worker --------------------------------------------------------------

/// One that this worker has taken.
struct Run {
    id: i64,
    name: String,
    starter: Option<String>,
    /// Someone wants it to stop, or it is no longer ours.
    stop: Cell<bool>,
    gone: Cell<bool>,
    parts: Cell<i64>,
    /// When it last said something, and how much in all.
    last: Cell<Instant>,
    said: Cell<usize>,
    lines: Cell<usize>,
    /// How many lines of input went on to it, and whether it knows that there are no more.
    told: Cell<i32>,
    closed: Cell<bool>,
    line: mpsc::UnboundedSender<Vec<u8>>,
}
impl Run {
    fn tell(&self, lines: Vec<String>, closed: bool) {
        for l in lines {
            self.told.set(self.told.get() + 1);
            let _ = self.line.send(format!("i{l}\n").into());
            // It has something to do now.
            self.last.set(Instant::now());
        }
        if closed && !self.closed.replace(true) {
            let _ = self.line.send(b"c\n".to_vec());
        }
    }
    /// Says why something has to be done again. The same each second would hide what else there is
    /// to read.
    fn later(&self, why: String, told: &mut String) {
        if why != *told {
            log!("[later] program {} {}: {}", self.name, self.id, why.escape_debug());
            *told = why;
        }
    }
    fn too_much(&self) -> bool {
        self.said.get() > MOST || self.lines.get() > MOST_LINES
    }
}
struct Boss {
    at: Database,
    db: Mutex<Option<Rc<Client>>>,
    runs: RefCell<HashMap<i64, Rc<Run>>>,
    stopping: Cell<bool>,
    /// Where each program gets a group of its own, if this may make some.
    groups: Option<PathBuf>,
}
impl Boss {
    /// Asks this on a connection of its own, because a file can take long, and the sign of life
    /// must not wait for that.
    async fn apart<T>(&self, run: &Run, ask: impl AsyncFn(&Client) -> Result<T, String>) -> Option<T> {
        let mut told = String::new();
        while !run.gone.get() {
            let asked = async {
                let db = crate::connect(&self.at).await?;
                db.batch_execute(&format!("SET statement_timeout = {}", crate::db::LONG_QUERY)).await.map_err(|e| crate::why(&e))?;
                ask(&db).await
            };
            match asked.await {
                Ok(done) => return Some(done),
                Err(why) => {
                    run.later(why, &mut told);
                    sleep(Duration::from_secs(1)).await;
                }
            }
        }
        None
    }
    /// Why this run has to end, if someone wants that, or it is not ours any more.
    fn called_off(&self, run: &Run) -> Option<&'static str> {
        match () {
            _ if run.gone.get() || self.stopping.get() => Some("lost"),
            _ if run.stop.get() => Some("stopped"),
            _ => None,
        }
    }
    async fn db(&self) -> Result<Rc<Client>, String> {
        let mut db = self.db.lock().await;
        if let Some(open) = db.as_ref().filter(|c| !c.is_closed()) {
            return Ok(open.clone());
        }
        let new = Rc::new(crate::connect(&self.at).await?);
        *db = Some(new.clone());
        Ok(new)
    }
    /// Asks this until there is an answer, or until the run is not ours any more.
    async fn surely(&self, run: &Run, sql: &str, with: &[&(dyn tokio_postgres::types::ToSql + Sync)]) -> u64 {
        let mut told = String::new();
        while !run.gone.get() {
            let asked = async { self.db().await?.execute(sql, with).await.map_err(|e| crate::why(&e)) };
            match asked.await {
                Ok(n) => return n,
                Err(why) => {
                    run.later(why, &mut told);
                    sleep(Duration::from_secs(1)).await;
                }
            }
        }
        0
    }
    async fn save(&self, run: &Run, lines: &mut Vec<String>) {
        while !lines.is_empty() && !run.gone.get() {
            let (mut n, mut bytes) = (0, 0);
            while n < lines.len().min(PART_LINES) && (n == 0 || bytes + lines[n].len() <= PART_BYTES) {
                bytes += lines[n].len();
                n += 1;
            }
            let part = run.parts.get() + 1;
            // When it changes nothing, that part is there already, or the row is gone. What
            // looks at all of them once in a while says so then.
            self.surely(run, SAVE, &[&run.id, &part, &&lines[..n]]).await;
            run.parts.set(part);
            lines.drain(..n);
        }
        lines.clear();
        run.last.set(Instant::now());
    }
}

/// Starts what jobs ask for, until it is told to stop.
pub(crate) fn work<A: App>(main: tokio::runtime::Runtime, database: Database, pool: Rc<Pool>, places: usize) -> Result<(), String> {
    use tokio::signal::unix::{signal, SignalKind};
    let names: Vec<&str> = A::PROGRAMS.iter().map(|p| p.name).collect();
    for p in A::PROGRAMS {
        if let Some(how) = p.how.get().filter(|h| !Path::new(&h.path).is_file()) {
            log!("[note] There is no program {} on this computer, so each start of {} fails.", how.path, p.name);
        }
    }
    let groups = groups();
    if groups.is_none() {
        for p in A::PROGRAMS.iter().filter(|p| p.more.memory + p.more.processors > 0) {
            log!("[note] Nothing keeps {} to its `memory` and `processors` here. That takes a service of systemd with `Delegate=yes` and a user that is not root.", p.name);
        }
    }
    let (stop, stopping) = watch::channel(Until::Told);
    say!("Starts {} when a job asks for it, at most {places} at a time", names.join(", "));
    crate::server::started();
    tokio::task::LocalSet::new().block_on(&main, async {
        let mut term = signal(SignalKind::terminate()).map_err(|e| e.to_string())?;
        let mut told = async || tokio::select! { _ = term.recv() => {}, _ = tokio::signal::ctrl_c() => {} };
        let mut last = signal(SignalKind::user_defined1()).map_err(|e| e.to_string())?;
        let mut busy = Box::pin(look::<A>(database, pool, names, places, groups, stopping));
        // After an update, the worker of the old version only waits for what runs already.
        // Whoever writes the app tells its worker over its input that a newer one is there, and it
        // ends with them. Not with tokio, which would wait for that input at the end.
        let (says, mut said) = mpsc::unbounded_channel();
        let writing = std::env::var_os("OP_WRITING").is_some();
        if writing {
            std::thread::spawn(move || while let Ok(1..) = std::io::stdin().read(&mut [0; 1]) {
                let _ = says.send(());
            });
        }
        let finishing = async {
            loop {
                tokio::select! {
                    _ = last.recv() => {}
                    more = said.recv(), if writing => if more.is_none() { return },
                }
                if stop.send_replace(Until::Done) != Until::Done {
                    log!("[note] This worker starts nothing more, because a newer one does, and ends when all of its programs have.");
                }
            }
        };
        tokio::select! { _ = &mut busy => return Ok(()), _ = told() => {}, _ = finishing => {} }
        stop.send_replace(Until::Now);
        // Until all of them have ended, or someone insists. Then `hold` sees to that alone.
        tokio::select! { _ = busy => {}, _ = told() => {} }
        Ok(())
    })
}
// ---- in tests ----

/// What a test lets a program do, without a program.
pub(crate) enum Play<'a> {
    Says(&'a [&'a str]),
    Ends { code: i64, errors: &'a str, files: &'a [(&'a str, &'a str)] },
    Lost,
}
/// Does this for the first of its runs that is not over.
pub(crate) async fn play(db: &Client, p: &Runs, what: Play<'_>) -> Result<(), String> {
    let wrong = |e: tokio_postgres::Error| crate::why(&e);
    let take = "UPDATE op_program SET taken = coalesce(taken, now()), seen = now() WHERE id = (SELECT min(id) FROM op_program WHERE name = $1) RETURNING id, stop, parts";
    let Some(r) = db.query_opt(take, &[&p.name]).await.map_err(wrong)? else {
        return Err(format!("no job has started {}, or its last run is over", p.name));
    };
    let (id, stop, parts): (i64, bool, i64) = (r.get(0), r.get(1), r.get(2));
    match what {
        Play::Says(lines) => {
            db.execute(SAVE, &[&id, &(parts + 1), &lines]).await.map_err(wrong)?;
        }
        Play::Lost => {
            db.execute(END, &[&id, &"lost", &None::<i64>, &""]).await.map_err(wrong)?;
        }
        Play::Ends { code, errors, files } => {
            let how = if stop { "stopped" } else { "status" };
            let names: Vec<&str> = files.iter().map(|f| f.0).collect();
            let data: Vec<&[u8]> = files.iter().map(|f| f.1.as_bytes()).collect();
            if let Some((f, most)) = p.more.gives.iter().find(|g| files.iter().any(|f| f.0 == g.0 && f.1.len() as u64 > g.1)) {
                return Err(format!("{f} has more than {most} bytes"));
            }
            if files.is_empty() {
                db.execute(END, &[&id, &how, &Some(code), &errors]).await.map_err(wrong)?;
            } else {
                let kinds: Vec<&str> = data.iter().map(|d| crate::upload::kind(d)).collect();
                db.execute(END_WITH, &[&id, &how, &Some(code), &errors, &names, &kinds, &data]).await.map_err(wrong)?;
            }
        }
    }
    Ok(())
}

/// How long a worker goes on.
#[derive(Clone, Copy, PartialEq)]
enum Until {
    Told,
    /// Until all have ended that run now.
    Done,
    Now,
}
async fn look<A: App>(at: Database, pool: Rc<Pool>, names: Vec<&str>, places: usize, groups: Option<PathBuf>, mut stop: watch::Receiver<Until>) {
    let boss = Rc::new(Boss { at, db: Mutex::default(), runs: RefCell::default(), stopping: Cell::new(false), groups });
    let mut running = JoinSet::new();
    let resting = pool.clone();
    tokio::task::spawn_local(async move { resting.rest().await });
    let (mut signed, mut swept, mut well) = (Instant::now(), None::<Instant>, true);
    loop {
        let until = *stop.borrow_and_update();
        if until == Until::Now || until == Until::Done && boss.runs.borrow().is_empty() {
            break;
        }
        let round = async {
            let trouble = |e: tokio_postgres::Error| crate::why(&e);
            let db = boss.db().await?;
            let (mine, had): (Vec<i64>, Vec<i32>) = boss.runs.borrow().values().map(|r| (r.id, r.told.get())).unzip();
            if !mine.is_empty() {
                let (now, sign) = (Instant::now(), signed.elapsed() >= SIGN_AGAIN);
                let rows = db.query(if sign { SIGN } else { LOOK }, &[&mine, &had]).await.map_err(trouble)?;
                let found: HashMap<i64, &tokio_postgres::Row> = rows.iter().map(|r| (r.get(0), r)).collect();
                if sign {
                    signed = now;
                }
                // One that has ended since then is not in `runs` any more.
                for (id, run) in boss.runs.borrow().iter().filter(|(id, _)| mine.contains(id)) {
                    match found.get(id) {
                        Some(r) => {
                            run.stop.set(r.get(1));
                            run.tell(r.get(3), r.get(2));
                        }
                        None => run.gone.set(true),
                    }
                }
            } else {
                signed = Instant::now();
            }
            if swept.is_none_or(|t| t.elapsed() >= LOST_AGAIN) {
                lost(&db, &names).await.map_err(trouble)?;
                swept = Some(Instant::now());
            }
            // Places come free all the time, so with many that wait this could go on for long.
            let since = Instant::now();
            while until == Until::Told && boss.runs.borrow().len() < places {
                if since.elapsed() >= TAKING {
                    return Ok(true);
                }
                // The last place is for someone else.
                let full: Vec<String> = {
                    let runs = boss.runs.borrow();
                    let of = |who: &String| runs.values().filter(|r| r.starter.as_ref() == Some(who)).count();
                    runs.values().filter_map(|r| r.starter.clone()).filter(|w| places > 1 && of(w) >= places - 1).collect()
                };
                let Some(r) = db.query_opt(TAKE, &[&names, &full]).await.map_err(trouble)? else { break };
                let (name, args): (String, Vec<String>) = (r.get(1), r.get(2));
                let files: Vec<(String, i64)> = r.get::<_, Vec<String>>(4).into_iter().zip(r.get::<_, Vec<i64>>(5)).collect();
                let whose: String = r.get(6);
                let (line, lines) = mpsc::unbounded_channel();
                let Some(p) = A::PROGRAMS.iter().find(|p| p.name == name) else { continue };
                let run = Rc::new(Run {
                    id: r.get(0), name, starter: r.get(3), stop: Cell::new(false), gone: Cell::new(false), parts: Cell::new(r.get(7)), last: Cell::new(Instant::now()), said: Cell::new(0), lines: Cell::new(0),
                    told: Cell::new(0), closed: Cell::new(false), line,
                });
                boss.runs.borrow_mut().insert(run.id, run.clone());
                let (boss, pool) = (boss.clone(), pool.clone());
                running.spawn_local(async move {
                    if crate::server::caught(async {
                        let tokens = async || tokens::<A>(&pool, &run, &whose).await;
                        one(&boss, p, &run, &args, &files, lines, tokens).await
                    }).await.is_none() {
                        // Nobody gives a sign of life for it now, so it is lost in a minute.
                        log!("[error] program {} {}: watching it crashed, so it ends.", run.name, run.id);
                    }
                    boss.runs.borrow_mut().remove(&run.id);
                });
            }
            Ok::<bool, String>(false)
        };
        let mut more = false;
        // A database that says nothing must not keep it from seeing that it is alone.
        match timeout(SIGN_AGAIN * 2, round).await.unwrap_or(Err("the database does not answer".into())) {
            Ok(waiting) => (well, more) = (true, waiting),
            Err(why) => {
                if std::mem::take(&mut well) {
                    log!("[later] programs: {}", why.escape_debug());
                }
                if signed.elapsed() > ALONE {
                    boss.runs.borrow().values().for_each(|r| r.gone.set(true));
                }
            }
        }
        while running.try_join_next().is_some() {}
        if !more {
            tokio::select! { biased; _ = stop.changed() => {}, _ = sleep(LOOK_AGAIN) => {} }
        }
    }
    boss.stopping.set(true);
    let all = async { while running.join_next().await.is_some() {} };
    // Whoever writes the app stops the database too, and does not want to wait for an answer of it.
    let last = if std::env::var_os("OP_WRITING").is_some() { POLITE + STOP_WRITING } else { AT_LAST + STOP_TIME };
    if timeout(last, all).await.is_err() {
        log!("[error] The worker stops before all of its programs have ended.");
    }
}

/// Why there is no token, for whoever reads the log.
fn short(why: Stop) -> String {
    match why {
        Stop::Internal(why) | Stop::Invalid(why) => why,
        Stop::Refused(_, why) => why.into(),
        Stop::NotFound => "something is not there that it asks for with `?`".into(),
        Stop::Conflict => "this conflicts with a change that already happened".into(),
        Stop::Busy => format!("the database or a service is busy, or it took more than {} seconds", TOKEN_TIME.as_secs()),
        Stop::Forbidden | Stop::SignIn => "nobody is signed in".into(),
    }
}
/// Asks the app for the tokens that one gets, just before it starts. They are never saved: they
/// go from here into its environment.
async fn tokens<A: App>(pool: &Rc<Pool>, run: &Run, whose: &str) -> Result<Vec<(&'static str, String)>, String> {
    let (mut told, mut tries) = (String::new(), 0);
    loop {
        // Like a page: it only reads, and keeps no connection while it waits for the service.
        let Ok(req) = hyper::Request::get("/").body(()) else { return Err("there is no token for it".into()) };
        let (req, mut arena) = (Req::new(req.into_parts().0, [127, 0, 0, 1].into(), None), Bump::new());
        arena.set_allocation_limit(Some(MAX_ARENA));
        let asked = {
            let cx = &Ctx::new(&arena, &req, pool);
            // Nobody waits for it in a browser.
            cx.chosen.set(true);
            let asked = guarded(cx, &mut crate::limits::Held::default(), TOKEN_TIME, A::tokens(cx, &run.name, arena.alloc_str(whose))).await;
            let _ = cx.end(false, COMMIT_TIME).await;
            asked.map(|all| all.into_iter().map(|(name, from, t)| (name, from, t.filter(|t| !t.0.is_empty()).map(|t| t.0.to_string()))).collect::<Vec<_>>())
        };
        arena.reset();
        tries += 1;
        // The service can be away for a moment too, and then there is none.
        let why = match asked {
            Ok(all) => match all.iter().find(|t| t.2.is_none()) {
                None => return Ok(all.into_iter().filter_map(|(name, _, t)| Some((name, t?))).collect()),
                Some((name, from, _)) => format!("`{from}` gave no {name}"),
            },
            Err(why) => {
                run.later(format!("its token: {}", short(why)), &mut told);
                "asking for its token did not work, and the log says why".into()
            }
        };
        if tries == TOKEN_TRIES {
            return Err(why);
        }
        sleep(TOKEN_AGAIN).await;
    }
}
/// Runs one from its start to its end, and says how it ended.
async fn one(boss: &Boss, p: &Runs, run: &Run, args: &[String], files: &[(String, i64)], mut lines: mpsc::UnboundedReceiver<Vec<u8>>, tokens: impl AsyncFn() -> Result<Vec<(&'static str, String)>, String>) {
    let Some(mut how) = p.how.get().cloned() else { return };
    log!("[program] {} {} starts", run.name, run.id);
    let mut tail = Tail::default();
    let folder = folder(&how);
    let group = boss.groups.as_ref().and_then(|all| group(&all.join(format!("run-{}", run.id)), &p.more, run));
    let wants = Wants { filled: !files.is_empty(), keeps: !p.more.gives.is_empty(), input: p.more.input, terminal: p.more.terminal };
    let mut off = None;
    let ready = match &folder {
        // Large files, a slow database or a service can take long. Someone can stop it before it has begun.
        Ok(f) if wants.filled || p.more.fresh => tokio::select! {
            done = async {
                if wants.filled {
                    fill(boss, run, f, files).await?;
                }
                // Last, so that as much as possible of its hour is left.
                if p.more.fresh {
                    let all = tokens().await.map_err(std::io::Error::other)?;
                    how.hides(all.iter().map(|(name, t)| (t.clone(), format!("[{name}]"))));
                    how.env.extend(all);
                }
                Ok(())
            } => done,
            why = async {
                loop {
                    if let Some(why) = boss.called_off(run) {
                        break why;
                    }
                    sleep(LOOK_AGAIN / 2).await;
                }
            } => {
                off = Some(why);
                Err(std::io::Error::other("nobody wants it any more"))
            }
        },
        Ok(_) => Ok(()),
        Err(e) => Err(std::io::Error::other(e.to_string())),
    };
    // Until here, it had nothing to say.
    run.last.set(Instant::now());
    let mut made = vec![];
    let what = how;
    let (mut how, code) = match ready.and_then(|()| folder.as_ref().map_err(|e| std::io::Error::other(e.to_string()))).and_then(|f| hold_it(&what, wants, group.as_deref(), f, args)) {
        Err(_) if off.is_some() => (off.unwrap_or("lost"), None),
        Err(why) => {
            tail.push(format!("{}: {why}", what.path).as_bytes());
            ("none", None)
        }
        Ok((mut child, mut line, out, err)) => {
            // Kept out here, because nobody may wait for the end of it.
            let (why, said, start) = (Cell::new(None::<&str>), RefCell::new(vec![]), Instant::now());
            let end_group = || {
                if let Some(group) = word(&text(&said.borrow()), "pid ").and_then(|n| Pid::from_raw(n.parse().ok()?)) {
                    let _ = kill_process_group(group, Signal::KILL);
                }
            };
            let (mut ear, mouth) = line.split();
            let mouth = Mutex::new(mouth);
            let speak = async {
                while let Some(l) = lines.recv().await {
                    if mouth.lock().await.write_all(&l).await.is_err() {
                        break;
                    }
                }
                std::future::pending::<()>().await
            };
            let end = {
                let hear = async {
                    let mut piece = [0; 256];
                    while let Ok(n @ 1..) = ear.read(&mut piece).await {
                        said.borrow_mut().extend_from_slice(&piece[..n]);
                        // It waits for us then, if we want something out of its folder.
                        if over(&text(&said.borrow())) {
                            break;
                        }
                    }
                    if !over(&text(&said.borrow())) {
                        end_group();
                    }
                };
                let work = async { tokio::join!(listen(boss, run, p, &what.keys, out, err, &mut tail), hear) };
                let limits = async {
                    let reason = loop {
                        sleep(LOOK_AGAIN / 2).await;
                        if let Some(why) = boss.called_off(run) {
                            break why;
                        }
                        break match () {
                            _ if start.elapsed() > p.most => "slow",
                            _ if run.last.get().elapsed() > p.silent => "silent",
                            _ if run.too_much() => "much",
                            _ => continue,
                        };
                    };
                    why.set(Some(reason));
                    let tell = async {
                        let _ = mouth.lock().await.write_all(b"s\n").await;
                        std::future::pending::<()>().await
                    };
                    let _ = timeout(AT_LAST, tell).await;
                };
                tokio::select! { _ = work => true, _ = limits => false, _ = speak => false }
            };
            if !end {
                end_group();
            }
            let said = text(&said.take());
            if !end || !over(&said) {
                // Someone has ended `hold` itself, or it cannot end the program.
                log!("[error] program {} {}: it could not be watched to its end, so something of it may still run.", run.name, run.id);
                let _ = child.start_kill();
            }
            if let (true, true, Ok(folder)) = (end && over(&said), wants.keeps, &folder) {
                let (folder, gives, name) = (folder.clone(), p.more.gives, format!("{} {}", run.name, run.id));
                made = tokio::task::spawn_blocking(move || fetch(&folder, gives, &name)).await.unwrap_or_default();
            }
            // Now it can take the folder away.
            drop(line);
            let _ = timeout(POLITE, child.wait()).await;
            if said.lines().any(|l| l == "left") {
                log!("[error] program {} {}: something that it started cannot be ended, and still runs.", run.name, run.id);
            }
            match why.get() {
                Some(why) => (why, None),
                // The whole service ends, so nobody knows what the program still had to do.
                None if said.lines().any(|l| l == "told") => ("lost", None),
                // It ended before anyone looked at how much that was.
                None if run.too_much() => ("much", None),
                None => match (word(&said, "code "), word(&said, "signal "), word(&said, "none ")) {
                    (Some(n), ..) => ("status", n.parse::<i64>().ok()),
                    (_, Some(n), _) => ("signal", n.parse().ok()),
                    (.., Some(why)) => {
                        tail.push(format!("{}: {why}", what.path).as_bytes());
                        ("none", None)
                    }
                    _ => ("lost", None),
                },
            }
        }
    };
    if let Some(group) = group {
        if matches!(how, "status" | "signal") && code != Some(0) && short_of_memory(&group) {
            how = "memory";
        }
        // Whatever is still in there. Then the group can go, which takes a moment.
        let _ = std::fs::write(group.join("cgroup.kill"), "1");
        for _ in 0..50 {
            if std::fs::remove_dir(&group).is_ok() {
                break;
            }
            sleep(Duration::from_millis(20)).await;
        }
    }
    // `hold` does that itself, unless someone has ended it by force.
    if let Ok(folder) = folder {
        let left = folder.clone();
        if let Ok(Err(e)) = tokio::task::spawn_blocking(move || crate::hold::clear(&folder)).await {
            log!("[error] program {} {}: its folder {} could not be removed, so what it left there stays: {e}", run.name, run.id, left.display());
        }
    }
    let errors = tail.text(&what.keys);
    if made.is_empty() {
        boss.surely(run, END, &[&run.id, &how, &code, &errors]).await;
    } else {
        let names: Vec<&str> = made.iter().map(|m| m.0).collect();
        let kinds: Vec<&str> = made.iter().map(|m| crate::upload::kind(&m.1)).collect();
        let data: Vec<&[u8]> = made.iter().map(|m| &m.1[..]).collect();
        boss.apart(run, async |db| db.execute(END_WITH, &[&run.id, &how, &code, &errors, &names, &kinds, &data]).await.map_err(|e| crate::why(&e))).await;
    }
    let shown = code.map_or(String::new(), |c| format!(" {c}"));
    log!("[program] {} {} is over: {how}{shown}", run.name, run.id);
}
/// What comes after `w` in what `hold` said.
fn word<'s>(said: &'s str, w: &str) -> Option<&'s str> {
    said.lines().find_map(|l| l.strip_prefix(w))
}
/// Whether it said how the program ended.
fn over(said: &str) -> bool {
    // Half of a line can still say something else.
    said.ends_with('\n') && ["code ", "signal ", "none "].iter().any(|w| word(said, w).is_some())
}

type Held = (tokio::process::Child, tokio::net::UnixStream, tokio::process::ChildStdout, tokio::process::ChildStderr);
/// Starts `hold` with the program in it, and gives the line to it and what comes out.
fn hold_it(how: &How, wants: Wants, group: Option<&Path>, folder: &Path, args: &[String]) -> std::io::Result<Held> {
    let (ours, theirs) = UnixStream::pair()?;
    ours.set_nonblocking(true)?;
    let mut c = Command::new("/proc/self/exe");
    c.arg("hold").arg(wants.letters()).arg(group.unwrap_or(Path::new("-"))).arg(folder).arg(&how.path).args(args).env_clear().envs(how.env.iter().map(|(n, v)| (n, v)));
    // In a group of its own, or Ctrl+C would end it before it can end the program.
    c.current_dir("/").stdin(OwnedFd::from(theirs)).stdout(Stdio::piped()).stderr(Stdio::piped()).process_group(0);
    let mut child = tokio::process::Command::from(c).spawn()?;
    let (Some(out), Some(err)) = (child.stdout.take(), child.stderr.take()) else { return Err(std::io::Error::other("nothing to listen to")) };
    Ok((child, tokio::net::UnixStream::from_std(ours)?, out, err))
}

// ---- the group of each program ----

/// Where this may make groups for its programs, if someone gave it a place for that, as systemd
/// does with `Delegate=yes`. Then this process moves into one of them itself, because the
/// limits only work where nobody is in the group above.
fn groups() -> Option<PathBuf> {
    // Whoever is root could always do that, also where the groups belong to someone else.
    if rustix::process::geteuid().is_root() {
        return None;
    }
    let mine = std::fs::read_to_string("/proc/self/cgroup").ok()?;
    let all = Path::new("/sys/fs/cgroup").join(mine.lines().find_map(|l| l.strip_prefix("0::/"))?);
    if std::fs::read_to_string(all.join("cgroup.procs")).ok()?.trim() != std::process::id().to_string() {
        return None;
    }
    let workers = all.join(WORKERS);
    if let Err(e) = std::fs::create_dir(&workers) {
        if e.kind() != std::io::ErrorKind::AlreadyExists {
            return None;
        }
    }
    as_group(&workers).ok()?;
    let can = std::fs::read_to_string(all.join("cgroup.controllers")).ok()?;
    for each in ["memory", "cpu", "pids"].iter().filter(|c| can.split_whitespace().any(|x| x == **c)) {
        if let Err(e) = std::fs::write(all.join("cgroup.subtree_control"), format!("+{each}")) {
            log!("[note] The system does not let programs have limits of their own for {each}: {e}.");
        }
    }
    Some(all)
}
/// Moves this process into a group.
pub(crate) fn as_group(group: &Path) -> std::io::Result<()> {
    std::fs::write(group.join("cgroup.procs"), "0")
}
/// Makes the group of one run, with its limits.
fn group(at: &Path, more: &More, run: &Run) -> Option<PathBuf> {
    // One with that number is left of a worker that is gone.
    let _ = std::fs::remove_dir(at);
    if let Err(e) = std::fs::create_dir(at) {
        log!("[error] program {} {}: it gets no group of its own: {e}.", run.name, run.id);
        return None;
    }
    let mut limits = vec![("pids.max", MOST_PROCESSES.to_string())];
    if more.memory > 0 {
        // Without the second one, it would go on in the swap space, and slow down everyone.
        limits.extend([("memory.max", (more.memory << 20).to_string()), ("memory.swap.max", "0".into()), ("memory.oom.group", "1".into())]);
    }
    if more.processors > 0 {
        limits.push(("cpu.max", format!("{} 100000", more.processors * 100_000)));
    }
    for (name, to) in limits {
        // Some systems have no swap space, and no file for it.
        if let Err(e) = std::fs::write(at.join(name), to) {
            if name != "memory.swap.max" {
                log!("[error] program {} {}: it runs without its limit {name}: {e}.", run.name, run.id);
            }
        }
    }
    Some(at.into())
}
/// Whether something in there was ended because there was no memory left for it.
fn short_of_memory(group: &Path) -> bool {
    let events = std::fs::read_to_string(group.join("memory.events")).unwrap_or_default();
    word(&events, "oom_kill ").is_some_and(|n| n != "0")
}

// ---- files for it and from it ----

/// Makes its folder, and puts the files there that it gets.
async fn fill(boss: &Boss, run: &Run, folder: &Path, files: &[(String, i64)]) -> std::io::Result<()> {
    std::fs::DirBuilder::new().mode(0o700).create(folder)?;
    for (name, id) in files {
        let at = &folder.join(name);
        // The database can work again in a moment. A full disk is for whoever wanted this run to
        // hear of, so that is an answer too.
        let there = boss.apart(run, async |db| {
            let piece = db.prepare("SELECT substr(data, $2, $3) FROM op_file WHERE id = $1").await.map_err(|e| crate::why(&e))?;
            // From the beginning again, if the connection broke.
            let mut to = match std::fs::OpenOptions::new().create(true).truncate(true).write(true).mode(0o600).open(at) {
                Ok(to) => to,
                Err(e) => return Ok(Err(e)),
            };
            let mut from = 1;
            loop {
                let Some(r) = db.query_opt(&piece, &[id, &from, &PIECE]).await.map_err(|e| crate::why(&e))? else { return Ok(Ok(false)) };
                let data: &[u8] = r.get(0);
                if let Err(e) = to.write_all(data) {
                    return Ok(Err(e));
                }
                from += PIECE;
                if data.len() < PIECE as usize {
                    return Ok(Ok(true));
                }
            }
        });
        match there.await {
            Some(Ok(true)) => {}
            Some(Err(e)) => return Err(std::io::Error::other(format!("the file {name} for it cannot be put there: {e}"))),
            _ => return Err(std::io::Error::other(format!("the file {name} for it is not there any more"))),
        }
    }
    Ok(())
}
/// Gets the files that it has made. Each can also be a link to something that only this process
/// may read, or a pipe that never ends, so this only takes real files, out of the real folder.
fn fetch(folder: &Path, gives: &[(&'static str, u64)], who: &str) -> Vec<(&'static str, Vec<u8>)> {
    let safe = OFlags::RDONLY | OFlags::NOFOLLOW | OFlags::NONBLOCK | OFlags::CLOEXEC;
    let Ok(folder) = openat(CWD, folder, safe | OFlags::DIRECTORY, Mode::empty()) else { return vec![] };
    let get = |name: &str, most: u64| -> Result<Option<Vec<u8>>, String> {
        let file = match openat(&folder, name, safe, Mode::empty()) {
            Ok(f) => std::fs::File::from(f),
            Err(rustix::io::Errno::NOENT) => return Ok(None),
            Err(e) => return Err(e.to_string()),
        };
        if !file.metadata().map_err(|e| e.to_string())?.is_file() {
            return Err("it is no file".into());
        }
        let mut data = vec![];
        file.take(most + 1).read_to_end(&mut data).map_err(|e| e.to_string())?;
        if data.len() as u64 > most { Err(format!("it has more than {most} bytes")) } else { Ok(Some(data)) }
    };
    gives.iter().filter_map(|(name, most)| match get(name, *most) {
        Ok(data) => Some((*name, data?)),
        Err(why) => {
            log!("[program] {who}: its file {name} is left out, because {why}");
            None
        }
    }).collect()
}

/// Saves what comes out, until nobody can write there any more.
async fn listen(boss: &Boss, run: &Run, p: &Runs, keys: &[(String, String)], mut out: impl AsyncRead + Unpin, mut err: impl AsyncRead + Unpin, tail: &mut Tail) {
    let (mut a, mut b) = (vec![0; 32 << 10], vec![0; 4 << 10]);
    let (mut lines, mut ready, mut open) = (Lines::new(keys), vec![], (true, true));
    let mut screen = p.more.terminal.then(Screen::default);
    let mut due = tokio::time::Instant::now();
    let heard = |bytes: &[u8]| {
        run.last.set(Instant::now());
        run.said.set(run.said.get() + bytes.len());
        !run.too_much()
    };
    while open.0 || open.1 {
        tokio::select! {
            r = out.read(&mut a), if open.0 => match r {
                Ok(n) if n > 0 => {
                    run.lines.set(run.lines.get() + memchr::memchr_iter(b'\n', &a[..n]).count());
                    if heard(&a[..n]) {
                        if ready.is_empty() {
                            due = tokio::time::Instant::now() + GATHER;
                        }
                        match &mut screen {
                            Some(s) => lines.push(&s.read(&a[..n]), &mut ready),
                            None => lines.push(&a[..n], &mut ready),
                        }
                    }
                }
                _ => open.0 = false,
            },
            r = err.read(&mut b), if open.1 => match r {
                Ok(n) if n > 0 => if heard(&b[..n]) { tail.push(&b[..n]) },
                _ => open.1 = false,
            },
            _ = sleep_until(due), if !ready.is_empty() => boss.save(run, &mut ready).await,
        }
        if ready.len() >= PART_LINES || ready.iter().map(String::len).sum::<usize>() >= PART_BYTES {
            boss.save(run, &mut ready).await;
        }
    }
    if let Some(s) = screen {
        lines.push(&s.last(), &mut ready);
    }
    lines.last(&mut ready);
    boss.save(run, &mut ready).await;
}

/// Puts something else where a key is.
fn without(mut text: Vec<u8>, keys: &[(String, String)]) -> Vec<u8> {
    for (key, name) in keys {
        if memchr::memmem::find(&text, key.as_bytes()).is_none() {
            continue;
        }
        let (mut out, mut from) = (Vec::with_capacity(text.len()), 0);
        for at in memchr::memmem::find_iter(&text, key.as_bytes()) {
            out.extend_from_slice(&text[from..at]);
            out.extend_from_slice(name.as_bytes());
            from = at + key.len();
        }
        out.extend_from_slice(&text[from..]);
        text = out;
    }
    text
}
/// The database takes no zeros in a text.
fn text(bytes: &[u8]) -> String {
    String::from_utf8_lossy(bytes).replace('\0', "\u{fffd}")
}
/// The most of `bytes` that fits, without half a letter at the end.
fn cut(bytes: &[u8], most: usize) -> usize {
    if bytes.len() <= most {
        return bytes.len();
    }
    (most - 3..=most).rev().find(|i| bytes[*i] & 0xc0 != 0x80).unwrap_or(most)
}
/// Takes out what only a terminal understands: colors, and ways to move around. What is written
/// over the start of a line, as with a percentage that grows, stays as the text that was last there.
#[derive(Default)]
struct Screen {
    at: Sign,
    /// Went back to the start of the line. Before the end of a line, that means nothing.
    back: bool,
    line: Vec<u8>,
}
#[derive(Default, Clone, Copy, PartialEq)]
enum Sign {
    #[default]
    Text,
    /// After the escape character.
    Begun,
    /// `[`, and numbers until a letter.
    Numbers,
    /// A text for the terminal itself, such as a title, until its end.
    Title,
    /// The escape character in such a text, which can begin its end.
    Ending,
    /// One more character belongs to it.
    One,
}
impl Screen {
    /// Gives whole lines, and what is left once a line is as long as one can be.
    fn read(&mut self, bytes: &[u8]) -> Vec<u8> {
        let mut out = vec![];
        for &b in bytes {
            self.at = match (self.at, b) {
                // This ends whatever was there before it.
                (Sign::Text | Sign::Begun | Sign::Numbers | Sign::One, 0x1b) => Sign::Begun,
                (Sign::Title, 0x1b) => Sign::Ending,
                (Sign::Title, 7) | (Sign::Ending, b'\\') => Sign::Text,
                (Sign::Ending, 0x1b) => Sign::Ending,
                (Sign::Title | Sign::Ending, _) => Sign::Title,
                (Sign::Begun, b'[') => Sign::Numbers,
                (Sign::Begun, b']' | b'P' | b'X' | b'^' | b'_') => Sign::Title,
                (Sign::Begun, 0x20..=0x2f) => Sign::One,
                (Sign::Numbers, 0x20..=0x3f) => Sign::Numbers,
                (Sign::Begun | Sign::Numbers | Sign::One, 0x20..=0x7e) => Sign::Text,
                (_, b'\n') => {
                    out.append(&mut self.line);
                    out.push(b'\n');
                    self.back = false;
                    Sign::Text
                }
                (_, b'\r') => {
                    self.back = true;
                    Sign::Text
                }
                (_, 8) => {
                    // One letter back, which can be some bytes.
                    while self.line.pop().is_some_and(|b| b & 0xc0 == 0x80) {}
                    Sign::Text
                }
                (_, b'\t' | 0x20..=0x7e | 0x80..) => {
                    if std::mem::take(&mut self.back) {
                        self.line.clear();
                    }
                    self.line.push(b);
                    Sign::Text
                }
                (at, _) => at,
            };
        }
        if self.line.len() > LONGEST {
            out.append(&mut self.line);
        }
        out
    }
    fn last(self) -> Vec<u8> {
        self.line
    }
}
/// Makes lines of what comes in.
struct Lines<'k> {
    keys: &'k [(String, String)],
    rest: Vec<u8>,
}
impl<'k> Lines<'k> {
    fn new(keys: &'k [(String, String)]) -> Self {
        Lines { keys, rest: vec![] }
    }
    fn push(&mut self, bytes: &[u8], to: &mut Vec<String>) {
        let mut from = 0;
        for end in memchr::memchr_iter(b'\n', bytes) {
            self.rest.extend_from_slice(&bytes[from..end]);
            from = end + 1;
            self.line(to);
        }
        self.rest.extend_from_slice(&bytes[from..]);
        // A program can say a lot without ending the line. A key can still be coming in at
        // the end, so that much more has to be there before the start of it goes out.
        let more = self.keys.first().map_or(0, |k| k.0.len());
        if self.rest.len() > LONGEST + more {
            self.rest = without(std::mem::take(&mut self.rest), self.keys);
            while self.rest.len() > LONGEST + more {
                let n = cut(&self.rest, LONGEST);
                to.push(text(&self.rest[..n]));
                self.rest.drain(..n);
            }
        }
    }
    fn line(&mut self, to: &mut Vec<String>) {
        let line = without(std::mem::take(&mut self.rest), self.keys);
        let mut line = line.strip_suffix(b"\r").unwrap_or(&line);
        loop {
            let n = cut(line, LONGEST);
            to.push(text(&line[..n]));
            line = &line[n..];
            if line.is_empty() {
                break;
            }
        }
    }
    /// A last line can do without its end.
    fn last(&mut self, to: &mut Vec<String>) {
        if !self.rest.is_empty() {
            self.line(to);
        }
    }
}
/// The end of what a program says about its mistakes.
#[derive(Default)]
struct Tail {
    end: Vec<u8>,
    more: bool,
}
impl Tail {
    fn push(&mut self, bytes: &[u8]) {
        self.end.extend_from_slice(bytes);
        // Enough for the longest key too, see `text`.
        const KEPT: usize = 64 << 10;
        if self.end.len() > 2 * KEPT {
            self.end.drain(..self.end.len() - KEPT);
            self.more = true;
        }
    }
    fn text(&self, keys: &[(String, String)]) -> String {
        // The first half of a key can be gone, and then nothing knows the rest of it.
        let half = if self.more { keys.first().map_or(0, |k| k.0.len()).min(self.end.len()) } else { 0 };
        let all = text(&without(self.end[half..].to_vec(), keys));
        let all = all.trim_end();
        match all.char_indices().rev().nth(ERRORS - 1) {
            Some((at, _)) => all[at..].into(),
            None => all.into(),
        }
    }
}

/// Where one run gets a folder that nobody else can look into. `hold` makes it.
fn folder(how: &How) -> std::io::Result<PathBuf> {
    let mut name = [0; 12];
    getrandom::fill(&mut name).map_err(|e| std::io::Error::other(e.to_string()))?;
    // Only a whole path is the same place for `hold`, which runs in another folder than this.
    let place = how.env.iter().find(|(n, _)| *n == "TMPDIR").map(|(_, to)| to.as_str()).filter(|to| to.starts_with('/')).unwrap_or("/tmp");
    Ok(Path::new(place).join(format!("op-{}", name.iter().map(|b| format!("{b:02x}")).collect::<String>())))
}

#[cfg(test)]
mod tests {
    use super::*;

    fn all(keys: &[(&str, &str)], pieces: &[&[u8]]) -> Vec<String> {
        let keys: Vec<_> = keys.iter().map(|(a, b)| (a.to_string(), b.to_string())).collect();
        let (mut l, mut out) = (Lines::new(&keys), vec![]);
        pieces.iter().for_each(|p| l.push(p, &mut out));
        l.last(&mut out);
        out
    }
    #[test]
    fn what_a_terminal_shows() {
        let shown = |said: &[u8]| {
            // However it arrives, the same comes out.
            let (mut whole, mut single) = (Screen::default(), Screen::default());
            let mut out = whole.read(said);
            out.extend(whole.last());
            let mut each: Vec<u8> = said.iter().flat_map(|b| single.read(&[*b])).collect();
            each.extend(single.last());
            assert_eq!(out, each);
            String::from_utf8(out).unwrap()
        };
        for (said, text) in [
            ("a\r\nb\r\n", "a\nb\n"),
            ("\x1b[1;31mred\x1b[0m \x1b[2Kand \x1b(Bplain", "red and plain"),
            ("\x1b]0;a title\x07one\x1b]8;;http://x\x1b\\two", "onetwo"),
            ("10%\r50%\r100%\r\n", "100%\n"),
            ("é€x\x08\x08y", "éy"),
            ("\x1b[31", ""),
            // An end of a line ends whatever was not finished.
            ("\x1b[31\nnext", "\nnext"),
            ("\x07\x01a\tb\x7f", "a\tb"),
        ] {
            assert_eq!(shown(said.as_bytes()), text, "{said:?}");
        }
        // One that never ends its line does not fill the memory.
        let mut s = Screen::default();
        assert!(s.read(&vec![b'x'; LONGEST * 3]).len() > LONGEST && s.last().len() <= LONGEST);
    }
    #[test]
    fn a_folder_that_is_the_same_place_for_everyone() {
        for (to, want) in [(None, "/tmp"), (Some("/var/tmp"), "/var/tmp"), (Some(""), "/tmp"), (Some("own"), "/tmp"), (Some("../own"), "/tmp")] {
            let env = to.map(|to| ("TMPDIR", to.to_string())).into_iter().collect();
            let got = folder(&How { path: "/bin/true".into(), env, keys: vec![] }).unwrap();
            assert_eq!(got.parent(), Some(Path::new(want)), "{to:?}");
        }
    }
    #[test]
    fn lines_of_what_comes_in() {
        assert_eq!(all(&[], &[b"a\nb", b"c\r\n\nd"]), ["a", "bc", "", "d"]);
        assert_eq!(all(&[], &[b"a\n"]), ["a"]);
        assert_eq!(all(&[], &[b"\xff\0"]), ["\u{fffd}\u{fffd}"]);
        // A letter that arrives in two halves.
        assert_eq!(all(&[], &["é".as_bytes().split_at(1).0, "é\n".as_bytes().split_at(1).1]), ["é"]);
    }
    #[test]
    fn a_long_line_becomes_more_of_them() {
        let long = "é".repeat(20_000);
        for pieces in [vec![long.as_bytes()], long.as_bytes().chunks(7).collect(), [long.as_bytes(), b"\n"].to_vec()] {
            let got = all(&[], &pieces);
            assert!(got.len() == 3 && got.iter().all(|l| l.len() <= LONGEST) && got.concat() == long);
        }
    }
    #[test]
    fn keys_never_come_out() {
        let keys = [("secret-key-that-is-long", "[APP_A]"), ("secret-key", "[APP_B]")];
        assert_eq!(all(&keys, &[b"x secret-key-that-", b"is-long y secret-key\n"]), ["x [APP_A] y [APP_B]"]);
        // Wherever a long line is cut.
        for before in LONGEST - 30..LONGEST + 30 {
            let line = format!("{}secret-key-that-is-long{}", "x".repeat(before), "y".repeat(100));
            for size in [1000, LONGEST + 7] {
                let got = all(&keys, &line.as_bytes().chunks(size).collect::<Vec<_>>()).concat();
                assert!(!got.contains("secret") && got.contains("[APP_A]"), "{before} {size}");
            }
        }
        let long: Vec<_> = keys.iter().map(|(a, b)| (a.to_string(), b.to_string())).collect();
        let mut t = Tail::default();
        (0..20_000).for_each(|_| t.push(b"secret-key-that-is-long "));
        let said = t.text(&long);
        assert!(said.chars().count() <= ERRORS && !said.contains("key") && said.ends_with("[APP_A]"));
    }
    #[test]
    fn a_token_that_is_only_for_one_run() {
        let p = Runs::new("x", 1, 1, More { input: false, terminal: false, memory: 0, processors: 0, gives: &[], fresh: true });
        p.ready("/x", vec![], vec![("APP_KEY", SecretKey("abc")), ("APP_NONE", SecretKey(""))]).unwrap();
        let mut how = p.how.get().unwrap().clone();
        how.hides([("abcdef".to_string(), "[GH_TOKEN]".to_string())].into_iter());
        // The longer one first, or the end of it would come out.
        assert_eq!(without(b"abcdef abc".to_vec(), &how.keys), b"[GH_TOKEN] [APP_KEY]");
        assert_eq!(without(b"abcdef abc".to_vec(), &p.how.get().unwrap().keys), b"[APP_KEY]def [APP_KEY]");
        // One of several lines comes out line by line. What is short in there can be anything.
        how.hides([("-----BEGIN KEY-----\r\nMIIEvQIBADANBg\n}\n".to_string(), "[PEM]".to_string())].into_iter());
        let (mut lines, mut said) = (Lines::new(&how.keys), vec![]);
        lines.push(b"k=-----BEGIN KEY-----\r\nMIIEvQIBADANBg\n}\nabc\n", &mut said);
        assert_eq!(said, ["k=[PEM]", "[PEM]", "}", "[APP_KEY]"]);
    }
    #[test]
    fn how_one_ended() {
        let arena = crate::Bump::new();
        let read = |s| Json::read(&arena, s, false, Ended::read).ok().unwrap();
        let e = read(r#"{"how": "status", "code": 0, "parts": 3, "errors": ""}"#);
        assert!(e.ok() && !e.stopped() && e.code() == Some(0) && e.parts() == 3);
        let e = read(r#"{"how": "signal", "code": 9, "parts": 0, "errors": "oh"}"#);
        assert!(!e.ok() && e.code().is_none() && e.errors() == "oh" && e.why() == "something ended it by force");
        // An older version did not say how often.
        let e = read(r#"{"how": "lost", "code": null, "parts": 0, "errors": ""}"#);
        assert!(e.lost() && e.tries() == 1);
        assert_eq!(read(r#"{"how": "lost", "code": null, "parts": 4, "tries": 3, "errors": ""}"#).tries(), 3);
    }
}
