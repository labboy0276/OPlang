//! Jobs: work that a request starts and does not wait for, or that runs by itself at
//! some times. Each waits as a row, which is saved together with everything else that
//! the request does. So a request that fails starts nothing, and what waits is still
//! there when the server has been off.
//!
//! A server takes the next one that is due and counts that as a try. Then the job runs
//! in one transaction, which locks its row at the start and removes it at the end. So
//! nobody else takes it meanwhile, whatever it saves happens once, and if the server
//! ends in the middle of it, all of that is undone and the row is still there.
use crate::auth::first_time;
use crate::limits::Held;
use crate::schema::{OURS, PLAIN};
use crate::server::{caught, guarded, App, Sure, COMMIT_TIME, LAST_COMMIT_TIME, LAST_TIME, MAX_ARENA, STOP_TIME};
use crate::tls::Database;
use crate::{Bad, Bump, Column, Ctx, Date, FromRow, Json, Key, Pool, Query, Req, Someone, Stop, Table, Time, TimeOfDay, Zone};
use std::cell::{Cell, RefCell};
use std::collections::HashMap;
use std::rc::Rc;
use std::time::{Duration, Instant};
use tokio::sync::{watch, Mutex, Notify};
use tokio::task::JoinSet;
use tokio::time::{sleep, timeout};
use tokio_postgres::{Client, Row};

const TIME: Column = Column { sql: "timestamp with time zone", default: Some("now()"), ..PLAIN };
/// Jobs that wait or run, and those that did not work so often that nobody tries them
/// again. One that runs by itself always has a row, with the next time in it.
pub const JOBS_TABLE: Table = Table {
    name: "op_job",
    columns: &[
        // For one that runs by itself, also when. Another version of the program can
        // say something else there, and then each only takes its own.
        Column { name: "name", ..PLAIN },
        Column { name: "input", sql: "jsonb", ..PLAIN },
        // The job that this is the row of, if it runs by itself.
        Column { name: "schedule", null: true, unique: true, ..PLAIN },
        // Whom it counts for, where people have a limit.
        Column { name: "starter", null: true, ..PLAIN },
        // When it was started, or when the last try was over.
        Column { name: "since", ..TIME },
        Column { name: "due", ..TIME },
        Column { name: "tries", sql: "bigint", default: Some("0"), ..PLAIN },
    ],
    // What the program itself has started waits apart from what people have, so that
    // however much waits of one, the first of the other is found at once.
    indexes: &["(\"due\", \"id\") WHERE \"starter\" IS NULL", "(\"due\", \"id\") WHERE \"starter\" IS NOT NULL", "(\"starter\", \"due\") WHERE \"starter\" IS NOT NULL"],
    ..OURS
};

/// Set when a request has started one.
pub(crate) static STARTED: Notify = Notify::const_new();
/// How long one may run.
const JOB_TIME: Duration = Duration::from_secs(600);

/// Tries before it gives up, which is after about two days.
const MAX_TRIES: i64 = 10;
/// The most minutes between two of them.
const LONGEST: i64 = 720;
/// How often to look for work that another server left behind, or that someone put there
/// by hand, and whether all that runs by itself has its row.
const LOOK_AGAIN: Duration = Duration::from_secs(20);
/// For a shorter rest than this, the line to the database stays open.
const SHORT: Duration = Duration::from_secs(1);
const PLAN_AGAIN: Duration = Duration::from_secs(60);
/// So many seconds after its time, nobody else looks after a job that runs by itself.
const LEFT_ALONE: i64 = 300;
/// So many seconds a clock may have been wrong without anyone noticing.
const WRONG_CLOCK: i64 = 3600;
/// How long a server that stops still waits to hear which job it has just taken.
const LAST_TAKE: Duration = Duration::from_secs(1);
/// The first wait after something failed.
const RETRY: Duration = Duration::from_secs(5);

/// Those of the program itself have no starter.
macro_rules! first {
    ($whose:literal) => {
        concat!("(SELECT id FROM op_job WHERE due <= now() AND name = ANY($1) AND ", $whose, " ORDER BY due, id LIMIT 1 FOR UPDATE SKIP LOCKED)")
    };
}
/// Takes the next one that is due. The time it gets here only matters if this server
/// ends before the job does: whoever runs one keeps its row locked until it is done.
///
/// Nobody holds up everyone else, however many they have started. `$2` are those who
/// have enough that run, and `$3` those who had a turn lately, so they come after the
/// others. The program itself comes first with `$4`, last with `$5`, and else not at all.
///
/// This does not wait for the disk. What the job saves does, and that comes later, so
/// then this is there too. If the database crashes before that, nobody has counted this
/// try, and that is all.
const TAKE: &str = concat!(
    "UPDATE op_job SET tries = least(tries, 1000) + 1, \
     due = now() + CASE WHEN schedule IS NULL THEN least(4 ^ least(tries, 9), 720) ELSE 1 END * interval '1 minute' \
     WHERE id = coalesce(CASE WHEN $4 THEN ", first!("starter IS NULL"), " END, ",
    first!("starter IS NOT NULL AND starter <> ALL($2) AND starter <> ALL($3)"), ", ",
    first!("starter IS NOT NULL AND starter <> ALL($2)"), ", CASE WHEN $5 THEN ", first!("starter IS NULL"), " END) \
     RETURNING id, name, schedule, input::text, starter, tries, now(), set_config('synchronous_commit', 'off', true)"
);
/// Of so many people it is known that they had a turn. After that, it starts again.
const MOST_TURNS: usize = 100;
macro_rules! soon {
    ($whose:literal) => {
        concat!("(SELECT min(due) FROM op_job WHERE due > now() AND due < now() + interval '1 minute' AND name = ANY($1) AND ", $whose, ")")
    };
}
/// In how many seconds the next one is due, if that is soon.
const SOON: &str = concat!("SELECT extract(epoch FROM least(", soon!("starter IS NULL"), ", ", soon!("starter IS NOT NULL"), ") - now())::float8");
const HOLD: &str = "SELECT id FROM op_job WHERE id = $1 AND tries = $2 FOR UPDATE";
const DONE: &str = "DELETE FROM op_job WHERE id = $1 AND tries = $2";
const NEXT: &str = "UPDATE op_job SET due = $3, since = $3, tries = 0 WHERE id = $1 AND tries = $2";
const LATER: &str = "UPDATE op_job SET due = coalesce($3::timestamptz, 'infinity'), since = now() WHERE id = $1 AND tries = $2";

/// When a job runs by itself.
#[derive(Clone, Copy)]
pub enum Every {
    Minutes(i64),
    Days { on: Days, at: TimeOfDay, zone: Zone },
}
#[derive(Clone, Copy, Debug)]
pub enum Days {
    All,
    /// Monday to Friday.
    Work,
    /// Monday is 1.
    Week(i64),
    Month(i64),
}
impl Every {
    /// The first time after `now`.
    fn next(&self, now: Time) -> Time {
        match *self {
            Every::Minutes(n) => {
                let step = n * 60_000_000;
                Time((now.0.div_euclid(step) + 1) * step)
            }
            Every::Days { on, at, zone } => {
                let today = now.date_in(zone);
                let right = |d: &Date| match on {
                    Days::All => true,
                    Days::Work => d.weekday() < 6,
                    Days::Week(day) => d.weekday() == day,
                    Days::Month(day) => d.civil().2 == day,
                };
                (0..).map(|n| today.plus_days(n)).filter(right).map(|d| d.at(at, zone)).find(|t| *t > now).unwrap_or(now)
            }
        }
    }
}
/// This is in the database too, see `JOBS_TABLE`.
impl std::fmt::Display for Every {
    fn fmt(&self, f: &mut std::fmt::Formatter) -> std::fmt::Result {
        const WEEK: [&str; 7] = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"];
        match *self {
            Every::Minutes(n) => write!(f, "every {n} minutes"),
            Every::Days { on, at, zone } => {
                match on {
                    Days::All => write!(f, "every day"),
                    Days::Work => write!(f, "every weekday"),
                    Days::Week(day) => write!(f, "every {}", WEEK[(day - 1) as usize]),
                    Days::Month(day) => write!(f, "every month on day {day}"),
                }?;
                write!(f, " at {:02}:{:02}:{:02} in {}", at.hour(), at.minute(), at.0 / 1_000_000 % 60, zone.name())
            }
        }
    }
}

/// What has to happen to the row of a job that runs by itself.
#[derive(Clone, Copy, Debug, PartialEq)]
enum Fix {
    Nothing,
    Add,
    Take,
    /// It was planned with a clock that was wrong.
    Early,
}
/// That, and when the job is due next. A new version of the program can have other
/// times. While it starts, the old one still runs, so whoever starts decides. If the new
/// one turns out not to work, it is gone again, and the old one goes on with its times.
///
/// `there` says of the row whether this version has made it, and when it is due.
/// `known` is when the job was due the last time that this one looked.
fn fix(there: Option<(bool, Time)>, known: Option<Time>, every: &Every, now: Time) -> (Fix, Time) {
    match (there, known) {
        (None, _) => (Fix::Add, known.unwrap_or_else(|| every.next(now))),
        (Some((true, due)), _) if due > every.next(now.plus_seconds(WRONG_CLOCK)) => (Fix::Early, every.next(now)),
        (Some((true, due)), _) => (Fix::Nothing, due),
        // One that should have run already still does, once.
        (Some((_, due)), None) => (Fix::Take, if due <= now { due } else { every.next(now) }),
        (Some((_, due)), Some(known)) if due.min(known).plus_seconds(LEFT_ALONE) < now => (Fix::Take, due.min(known)),
        (Some(_), Some(known)) => (Fix::Nothing, known),
    }
}

/// One that this server has taken.
pub(crate) struct Taken {
    id: i64,
    name: &'static str,
    every: Option<Every>,
    input: String,
    /// `None` for the program itself, and for those whom it trusts.
    starter: Option<String>,
    tries: i64,
    /// The time in the database when it was taken, and the same moment here.
    now: Time,
    at: Instant,
}
impl Taken {
    fn time(&self) -> Time {
        Time(self.now.0 + self.at.elapsed().as_micros() as i64)
    }
    fn call(&self) -> String {
        format!("{} {}", self.name, self.id)
    }
    /// Whom its mail counts for.
    pub(crate) fn sender(&self) -> String {
        self.starter.clone().unwrap_or_default()
    }
}
/// Minutes until the next try, after this many. The same as in `TAKE`.
fn wait(tries: i64) -> i64 {
    4_i64.pow((tries - 1).clamp(0, 9) as u32).min(LONGEST)
}

impl<'a> Ctx<'a> {
    /// Starts one, if all of this request goes well.
    pub async fn start_job(&self, add: &Query, name: &str, input: &str, when: Option<Time>) -> Result<(), Stop> {
        // Whom a service or the program trusts has no limits, so nobody has to know who
        // it was. In a job, that is about whoever started this one.
        let free = self.signed.get() || self.chosen.get();
        // Nobody can take back what a service has done, so after that nothing is refused.
        if self.exec(add, &[&name, &input, &(!free).then(|| self.sender()), &when, &self.sure()]).await? == 0 {
            if first_time(("jobs of", self.sender())) {
                log!("[job] refused to start more, because 1,000 of the same visitor wait already, or 10,000 with those that are due later");
            }
            return Err(Stop::Refused(429, "A lot of what you have started still has to be done. Try again in a few minutes."));
        }
        self.started.set(true);
        Ok(())
    }
    /// What this job was given.
    pub fn job_input<T>(&self, read: impl FnOnce(&mut Json<'a>) -> Result<T, Bad>) -> Result<T, Stop> {
        let given = self.job.map_or("{}", |j| &j.input);
        Json::read(self.arena, given, false, read).map_err(|b| Stop::Internal(format!("another version of the program started it, with something else: {b}")))
    }
    /// For whom it runs, if that account is still there.
    pub async fn person<T: Someone>(&self, q: &Query, read: impl FromRow<'a, T>, id: impl Key<'a>) -> Result<T, Stop> {
        let person = self.one(q, &[&id.write(self.arena)], read).await?.ok_or(Stop::NotFound)?;
        self.user.set(Some((person.who(), None)));
        Ok(person)
    }
}

/// What the jobs of a server share.
struct Boss {
    at: Database,
    /// One connection for taking them, and to say what became of those that failed. It
    /// is closed when there is nothing to do.
    db: Mutex<Option<Rc<Client>>>,
    /// The jobs themselves have these.
    pool: Rc<Pool>,
    /// How many may run at the same time, and whom each counts for that does.
    places: usize,
    busy: RefCell<Vec<Option<String>>>,
    turns: RefCell<Turns>,
    /// How many of them have told a service to do something.
    sure: Rc<Cell<usize>>,
    all: &'static [&'static str],
    /// What runs by itself: the job, when, and what its row is called.
    plans: Vec<(&'static str, Every, String)>,
    /// All names of rows that are for this program.
    names: Vec<String>,
    planned: Cell<Option<Instant>>,
    /// The programs that they start, whose output comes in as jobs from somewhere else.
    #[cfg(feature = "programs")]
    programs: Vec<&'static str>,
    /// When each job that runs by itself is due next, as far as this version knows.
    known: RefCell<HashMap<&'static str, Time>>,
}
/// Whose turn it is.
#[derive(Default)]
struct Turns {
    /// The people who had one since everyone else had.
    had: Vec<String>,
    /// Whether the last one was of the program itself.
    own: bool,
}
impl Turns {
    fn took(&mut self, who: &Option<String>) {
        self.own = who.is_none();
        let Some(who) = who else { return };
        // Then nobody else was waiting, and all of them may go again.
        if self.had.contains(who) || self.had.len() >= MOST_TURNS {
            self.had.clear();
        }
        self.had.push(who.clone());
    }
}
/// Whoever runs has one of these places.
struct Seat(Rc<Boss>, Option<String>);
impl Drop for Seat {
    fn drop(&mut self) {
        let mut busy = self.0.busy.borrow_mut();
        if let Some(i) = busy.iter().position(|b| *b == self.1) {
            busy.swap_remove(i);
        }
    }
}
fn trouble(e: tokio_postgres::Error) -> String {
    format!("jobs: {}", crate::why(&e))
}

/// Runs jobs until the server stops, from when it may begin with them.
pub(crate) async fn work<A: App>(at: Database, pool: Rc<Pool>, places: usize, mut begins: watch::Receiver<bool>, mut stop: watch::Receiver<bool>) {
    if !*begins.borrow() {
        log!("[note] OP_JOBS_LATER is 1, so this server begins with its jobs when it gets the signal USR1.");
        tokio::select! {
            biased;
            _ = stop.wait_for(|s| *s) => return,
            _ = begins.wait_for(|b| *b) => {}
        }
        log!("[note] This server got that signal, and begins with its jobs.");
    }
    let plans: Vec<_> = A::schedules().into_iter().map(|(job, every)| (job, every, format!("{job} {every}"))).collect();
    let names = A::JOBS.iter().map(|n| n.to_string()).chain(plans.iter().map(|p| p.2.clone())).collect();
    let boss = Rc::new(Boss {
        at, pool, places, plans, names, all: A::JOBS, db: Mutex::default(), busy: RefCell::default(), turns: RefCell::default(), sure: Rc::default(),
        planned: Cell::new(None), known: RefCell::default(),
        #[cfg(feature = "programs")]
        programs: A::PROGRAMS.iter().map(|p| p.name).collect(),
    });
    let resting = boss.pool.clone();
    tokio::task::spawn_local(async move { resting.rest().await });
    let (mut running, mut pause) = (JoinSet::new(), RETRY);
    while !*stop.borrow() {
        let (mut rest, mut fine) = (LOOK_AGAIN, true);
        if running.len() < places {
            // A database that says nothing does not keep the server from stopping.
            let late = async {
                _ = stop.wait_for(|s| *s).await;
                sleep(LAST_TAKE).await;
            };
            let next = tokio::select! { biased; n = caught(boss.next()) => n, _ = late => break };
            match next.unwrap_or(Err("jobs: this work crashed".into())) {
                Ok(Ok(job)) => {
                    boss.busy.borrow_mut().push(job.starter.clone());
                    let seat = Seat(boss.clone(), job.starter.clone());
                    running.spawn_local(async move { one::<A>(&seat.0, job).await });
                    pause = RETRY;
                    continue;
                }
                Ok(Err(soon)) => (rest, pause) = (soon.min(LOOK_AGAIN), RETRY),
                Err(why) => {
                    log!("[later] {}", why.escape_debug());
                    (rest, pause, fine) = (pause, (pause * 2).min(RETRY * 32), false);
                }
            }
            if running.is_empty() && rest > SHORT {
                *boss.db.lock().await = None;
            }
        }
        tokio::select! {
            biased;
            _ = stop.wait_for(|s| *s) => {}
            Some(_) = running.join_next(), if fine => {}
            _ = STARTED.notified(), if fine => {}
            _ = sleep(rest) => {}
        }
    }
    let all_done = async { while running.join_next().await.is_some() {} };
    if timeout(STOP_TIME, all_done).await.is_ok() {
        return;
    }
    if boss.sure.get() > 0 {
        log!("[note] The server stops when {} more jobs are done, because what they have begun cannot be undone.", boss.sure.get());
        let done = async {
            while boss.sure.get() > 0 {
                sleep(Duration::from_millis(20)).await;
            }
        };
        if timeout(LAST_TIME, done).await.is_err() {
            log!("[error] The server stops before {} jobs are done, although what they have begun cannot be undone. When they run again, they tell the service again.", boss.sure.get());
        }
    }
    while running.try_join_next().is_some() {}
    if !running.is_empty() {
        log!("[note] The server stops before {} jobs are done. What they did here is undone, and they run again soon.", running.len());
    }
}

impl Boss {
    async fn db(&self) -> Result<Rc<Client>, String> {
        let mut db = self.db.lock().await;
        if let Some(open) = db.as_ref().filter(|c| !c.is_closed()) {
            return Ok(open.clone());
        }
        let new = Rc::new(crate::connect(&self.at).await?);
        *db = Some(new.clone());
        Ok(new)
    }
    /// The next job that is due, or how long there is none.
    async fn next(&self) -> Result<Result<Taken, Duration>, String> {
        let db = self.db().await?;
        if self.planned.get().is_none_or(|t| t.elapsed() > PLAN_AGAIN) {
            self.plan(&db).await.map_err(trouble)?;
            #[cfg(feature = "programs")]
            if !self.programs.is_empty() {
                crate::programs::lost(&db, &self.programs).await.map_err(trouble)?;
            }
            self.planned.set(Some(Instant::now()));
        }
        // First, because its end can come at any moment. After the look for jobs, that end would
        // be missed, and nobody would look again for a while.
        #[cfg(feature = "programs")]
        let news = if self.programs.is_empty() { None } else { crate::programs::news(&db).await.map_err(trouble)? };
        loop {
            let (enough, own) = self.enough();
            let (had, last) = (self.turns.borrow().had.clone(), self.turns.borrow().own);
            let Some(r) = db.query_opt(TAKE, &[&self.names, &enough, &had, &(own && !last), &(own && last)]).await.map_err(trouble)? else { break };
            if let Some(job) = self.taken(&r) {
                self.turns.borrow_mut().took(&job.starter);
                // If its row is gone after that, it has not missed this time.
                job.every.into_iter().for_each(|e| _ = self.known.borrow_mut().insert(job.name, e.next(job.now)));
                if job.tries <= MAX_TRIES {
                    return Ok(Ok(job));
                }
                // It never came to an end, so nobody has said this yet.
                self.later(&job, "the server ended each time while it ran").await;
            }
        }
        let soon: Option<f64> = db.query_one(SOON, &[&self.names]).await.map_err(trouble)?.get(0);
        let soon = soon.map_or(LOOK_AGAIN, |s| Duration::from_secs_f64(s.max(0.0)));
        #[cfg(feature = "programs")]
        if let Some(news) = news {
            return Ok(Err(soon.min(news)));
        }
        Ok(Err(soon))
    }
    /// Those who have so many jobs that run that the last place is for someone else,
    /// and whether the program itself may start another one.
    fn enough(&self) -> (Vec<String>, bool) {
        let busy = self.busy.borrow();
        let many = |s: &&Option<String>| self.places > 1 && busy.iter().filter(|b| b == s).count() >= self.places - 1;
        match busy.iter().find(many) {
            Some(None) => (vec![], false),
            who => (who.cloned().flatten().into_iter().collect(), true),
        }
    }
    fn taken(&self, r: &Row) -> Option<Taken> {
        let (name, schedule): (&str, Option<&str>) = (r.get(1), r.get(2));
        let plan = schedule.and_then(|s| self.plans.iter().find(|p| p.0 == s));
        let name = plan.map(|p| p.0).or_else(|| self.all.iter().copied().find(|n| *n == name))?;
        Some(Taken {
            id: r.get(0), name, every: plan.map(|p| p.1), input: r.get(3), starter: r.get(4), tries: r.get(5), now: r.get(6), at: Instant::now(),
        })
    }

    /// Sees to it that each job that runs by itself has its row, see `fix`.
    async fn plan(&self, db: &Client) -> Result<(), tokio_postgres::Error> {
        if self.planned.get().is_none() {
            let jobs: Vec<&str> = self.plans.iter().map(|p| p.0).collect();
            // All that was started and waits has no `schedule`.
            db.execute("DELETE FROM op_job WHERE id IN (SELECT id FROM op_job WHERE schedule IS NOT NULL AND schedule <> ALL($1) FOR UPDATE SKIP LOCKED)", &[&jobs]).await?;
            let unknown = "SELECT name, count(*) FROM op_job WHERE schedule IS NULL AND due < 'infinity' AND name <> ALL($1) GROUP BY 1 ORDER BY 1 LIMIT 20";
            for r in db.query(unknown, &[&self.names]).await? {
                log!("[note] {} jobs wait that are called {}, and the program has no such job. They stay in the table op_job until it has one, or until someone deletes them.", r.get::<_, i64>(1), r.get::<_, &str>(0).escape_debug());
            }
        }
        if self.plans.is_empty() {
            return Ok(());
        }
        let there = db.query("SELECT schedule, name, due FROM op_job WHERE schedule IS NOT NULL AND due < 'infinity'", &[]).await?;
        let now: Time = db.query_one("SELECT now()", &[]).await?.get(0);
        for (job, every, name) in &self.plans {
            let row = there.iter().find(|r| r.get::<_, &str>(0) == *job).map(|r| (r.get::<_, &str>(1) == name, r.get(2)));
            let (what, due) = fix(row, self.known.borrow().get(job).copied(), every, now);
            let query = match what {
                Fix::Nothing => None,
                Fix::Add => Some("INSERT INTO op_job (name, input, schedule, since, due) VALUES ($1, '{}', $2, $3, $3) ON CONFLICT (schedule) DO NOTHING"),
                // Whoever runs it now has locked it, and that can take long.
                Fix::Take | Fix::Early => Some(
                    "UPDATE op_job SET name = $1, due = $3, tries = 0 \
                     WHERE id = (SELECT id FROM op_job WHERE schedule = $2 AND (name <> $1 OR due > $3) FOR UPDATE SKIP LOCKED)",
                ),
            };
            let changed = if let Some(q) = query { db.execute(q, &[name, job, &due]).await? } else { 0 };
            if let (Fix::Take | Fix::Early, 0) = (what, changed) {
                // It runs, or another server was first. So this looks again in a while.
                continue;
            }
            if let (Fix::Early, Some((_, was))) = (what, row) {
                let days = (was.0 - now.0) / 86_400_000_000;
                log!("[note] The job {job} would only have run again in {days} days. That cannot be right, as after a clock that was wrong, so now it runs at its next time.");
            }
            self.known.borrow_mut().insert(job, due);
        }
        Ok(())
    }

    /// After one that did not work: when it runs again, if it does.
    async fn later(&self, job: &Taken, why: &str) {
        let (now, minutes) = (job.time(), wait(job.tries));
        let (last, again) = (job.tries >= MAX_TRIES, now.plus_seconds(60 * minutes));
        // One that runs by itself is not tried again after its next time.
        let skips = job.every.map(|e| e.next(now)).filter(|n| last || again >= *n);
        let gives_up = last && skips.is_none();
        let what = match (skips, last) {
            (Some(_), _) => "and will run again at its next time".into(),
            (None, true) => format!("and this was the last try. It stays in the table op_job for 30 days. To run it again: UPDATE op_job SET tries = 0, due = now() WHERE id = {}", job.id),
            _ => format!("and will run again in {minutes} minute{}", if minutes == 1 { "" } else { "s" }),
        };
        let set = async {
            let db = self.db().await?;
            match skips {
                Some(at) => db.execute(NEXT, &[&job.id, &job.tries, &at]).await,
                None => db.execute(LATER, &[&job.id, &job.tries, &(!gives_up).then_some(again)]).await,
            }.map_err(trouble)
        };
        let what = match set.await {
            // The connection broke, and with it went the lock on its row.
            Ok(0) => "but it is done, or someone else has taken it since".into(),
            Ok(_) => what,
            Err(why) => {
                // Then it still has the time that it got when it was taken.
                log!("[later] {}", why.escape_debug());
                what
            }
        };
        log!("[job] {} did not work, {what}: {}", job.call(), why.escape_debug());
    }
    /// After one that has nothing to do any more.
    async fn over(&self, job: &Taken) -> Result<(), String> {
        let db = self.db().await?;
        match job.every {
            None => db.execute(DONE, &[&job.id, &job.tries]).await,
            Some(e) => db.execute(NEXT, &[&job.id, &job.tries, &e.next(job.time())]).await,
        }.map(|_| ()).map_err(trouble)
    }
}

/// Runs all that are due, one after the other, until there is none. For tests.
#[cfg(feature = "programs")]
pub(crate) async fn due<A: App>(at: Database, pool: Rc<Pool>) -> Result<(), String> {
    let boss = Boss {
        at, pool, places: 1, plans: vec![], names: A::JOBS.iter().map(|n| n.to_string()).collect(), all: A::JOBS, db: Mutex::default(), busy: RefCell::default(),
        turns: RefCell::default(), sure: Rc::default(), planned: Cell::new(None), known: RefCell::default(), programs: A::PROGRAMS.iter().map(|p| p.name).collect(),
    };
    for _ in 0..MOST_DUE {
        match boss.next().await? {
            Ok(job) => one::<A>(&boss, job).await,
            Err(_) => return Ok(()),
        }
    }
    Err(format!("after {MOST_DUE} jobs, there are still others that they have started"))
}
#[cfg(feature = "programs")]
const MOST_DUE: usize = 10_000;

/// Runs one from its start to its end.
async fn one<A: App>(boss: &Boss, job: Taken) {
    // What it does is what a request does that nobody waits for, and that may take longer.
    let Ok(req) = hyper::Request::post("/").body(()) else { return };
    let req = Req::new(req.into_parts().0, [127, 0, 0, 1].into(), Some(Sure::new(&boss.sure)));
    let arena = Bump::new();
    arena.set_allocation_limit(Some(MAX_ARENA));
    let mut cx = Ctx::new(&arena, &req, &boss.pool);
    cx.job = Some(&job);
    match &job.starter {
        None => cx.chosen.set(true),
        Some(who) if who.starts_with("visitor") => cx.steady.set(Some(Instant::now())),
        Some(_) => {}
    }
    let (cx, mut held) = (&cx, Held::default());
    let run = async {
        if cx.own(HOLD, &[&job.id, &job.tries]).await?.is_empty() {
            return Err(Stop::Conflict);
        }
        let end = A::job(cx, job.name).await?;
        if end.is_none() {
            match job.every {
                None => cx.own(DONE, &[&job.id, &job.tries]).await?,
                Some(e) => cx.own(NEXT, &[&job.id, &job.tries, &e.next(job.time())]).await?,
            };
        }
        Ok(end)
    };
    let mut end = guarded(cx, &mut held, JOB_TIME, run).await;
    let well = matches!(end, Ok(None));
    if let Err(e) = cx.end(well, if cx.sure() { LAST_COMMIT_TIME } else { COMMIT_TIME }).await {
        end = Err(e);
    }
    if cx.sure() && !matches!(end, Ok(None)) {
        // Someone may have to look at what the service did.
        let then = match end {
            Err(Stop::NotFound) => "something was not there that it asks for with `?`. So it is over, and what it did here is undone",
            _ => "it did not work. When it runs again, it tells the service again",
        };
        log!("[error] job {}: it told a service to do something, and then {then}.", job.call());
    }
    let why = match end {
        Ok(None) => return cx.pass_on(),
        Err(Stop::NotFound) => {
            log!("[job] {} is over, because something is not there that it asks for with `?`", job.call());
            if let Err(why) = boss.over(&job).await {
                log!("[later] {}", why.escape_debug());
            }
            return;
        }
        Ok(Some(why)) => why.to_string(),
        Err(Stop::Invalid(why)) => why,
        Err(Stop::Refused(_, why)) => why.into(),
        Err(Stop::Conflict) => "this conflicts with a change that already happened".into(),
        Err(Stop::Busy) => format!("the server is busy, or it took more than {} minutes", JOB_TIME.as_secs() / 60),
        Err(Stop::Forbidden | Stop::SignIn) => "nobody is signed in".into(),
        Err(Stop::Internal(why)) => why,
    };
    boss.later(&job, &why).await;
}

/// After a clock of the database that was far ahead, some would wait until it really is that
/// late. These are the two of which the time cannot be right: one that was started for at once,
/// in the future, and one that waits for its next try for longer than any of them does. One
/// that was started for later keeps its time, because that can be what someone wanted.
const TOO_LATE: &str = "UPDATE op_job SET due = now(), since = least(since, now()) WHERE id IN (SELECT id FROM op_job \
     WHERE schedule IS NULL AND due > now() + interval '13 hours' AND due < 'infinity' \
     AND (tries > 0 OR tries = 0 AND due <= since) FOR UPDATE SKIP LOCKED)";

/// Removes those that nobody has run again after they did not work. Those of the program
/// itself and those of people apart, as their indexes are, so that this does not read all
/// that waits.
pub(crate) async fn tidy(db: &Client) -> Result<(), tokio_postgres::Error> {
    match db.execute(TOO_LATE, &[]).await? {
        0 => {}
        n => log!("[note] {n} jobs would only have run much later. That cannot be right, as after a clock that was wrong, so now they run at once."),
    }
    for whose in ["starter IS NULL", "starter IS NOT NULL"] {
        db.execute(&format!("DELETE FROM op_job WHERE due = 'infinity' AND {whose} AND since < now() - interval '30 days'"), &[]).await?;
    }
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::parse_zone;

    fn at(day: &str, time: &str, zone: &str) -> Time {
        crate::parse_date(day).unwrap().at(crate::parse_time_of_day(time).unwrap(), parse_zone(zone).unwrap())
    }

    /// What the old version and the new one do with the time of a job, one after the other.
    #[test]
    fn times_of_another_version() {
        let at = |time| at("2026-12-24", time, "UTC");
        let every = |time| Every::Days { on: Days::All, at: crate::parse_time_of_day(time).unwrap(), zone: parse_zone("UTC").unwrap() };
        let (old, new) = (every("04:00"), every("23:00"));
        assert_eq!(fix(None, None, &old, at("01:00")), (Fix::Add, at("04:00")));
        assert_eq!(fix(Some((true, at("04:00"))), None, &old, at("01:00")), (Fix::Nothing, at("04:00")));
        // The new one decides as soon as it starts, and the old one leaves it alone.
        assert_eq!(fix(Some((false, at("04:00"))), None, &new, at("03:00")), (Fix::Take, at("23:00")));
        assert_eq!(fix(Some((false, at("23:00"))), Some(at("04:00")), &old, at("04:04")), (Fix::Nothing, at("04:00")));
        // If that still runs a while after its own time, the new one is gone.
        assert_eq!(fix(Some((false, at("23:00"))), Some(at("04:00")), &old, at("04:06")), (Fix::Take, at("04:00")));
        assert_eq!(fix(Some((false, at("02:00"))), Some(at("04:00")), &old, at("02:06")), (Fix::Take, at("02:00")));
        // The server was off when it was due.
        assert_eq!(fix(Some((false, at("04:00"))), None, &new, at("05:00")), (Fix::Take, at("04:00")));
        // One that has no such job any more has removed it.
        assert_eq!(fix(None, Some(at("04:00")), &old, at("04:01")), (Fix::Add, at("04:00")));
        // It can be late, as when the server was off, but not planned for some other day.
        assert_eq!(fix(Some((true, at("04:00"))), None, &old, at("20:00")), (Fix::Nothing, at("04:00")));
        let tomorrow = |days| at("04:00").plus_days(days);
        assert_eq!(fix(Some((true, tomorrow(1))), Some(at("04:00")), &old, at("04:01")), (Fix::Nothing, tomorrow(1)));
        assert_eq!(fix(Some((true, tomorrow(1))), None, &old, at("03:30")), (Fix::Nothing, tomorrow(1)));
        assert_eq!(fix(Some((true, tomorrow(2))), None, &old, at("04:01")), (Fix::Early, tomorrow(1)));
        assert_eq!(fix(Some((true, tomorrow(1))), None, &old, at("01:00")), (Fix::Early, at("04:00")));
    }

    #[test]
    fn next_times() {
        let zone = parse_zone("Europe/Paris").unwrap();
        let every = |on, time| Every::Days { on, at: crate::parse_time_of_day(time).unwrap(), zone };
        let next = |e: Every, day, time| e.next(at(day, time, "Europe/Paris"));
        // 2026-12-24 is a Thursday.
        for (on, day, time, want) in [
            (Days::All, "2026-12-24", "06:59", "2026-12-24"),
            // At the time itself, that one is over.
            (Days::All, "2026-12-24", "07:00", "2026-12-25"),
            (Days::Work, "2026-12-25", "08:00", "2026-12-28"),
            (Days::Week(7), "2026-12-24", "08:00", "2026-12-27"),
            (Days::Week(4), "2026-12-24", "08:00", "2026-12-31"),
            (Days::Month(24), "2026-12-24", "08:00", "2027-01-24"),
            (Days::Month(1), "2026-12-24", "08:00", "2027-01-01"),
            (Days::Month(28), "2027-02-28", "08:00", "2027-03-28"),
        ] {
            assert_eq!(next(every(on, "07:00"), day, time), at(want, "07:00", "Europe/Paris"), "{on:?} {day} {time}");
        }
        // The clocks go forward at 02:00 on this day, and back at 03:00 on the other.
        assert_eq!(next(every(Days::All, "02:30"), "2026-03-29", "00:00"), at("2026-03-29", "03:30", "Europe/Paris"));
        let twice = next(every(Days::All, "02:30"), "2026-10-25", "00:00");
        assert_eq!((twice, every(Days::All, "02:30").next(twice)), (at("2026-10-25", "00:30", "UTC"), at("2026-10-26", "01:30", "UTC")));
        // It is about the day there, and not about the one here.
        let late = Every::Days { on: Days::Week(1), at: crate::parse_time_of_day("01:00").unwrap(), zone: parse_zone("Asia/Tokyo").unwrap() };
        assert_eq!(late.next(at("2026-12-27", "15:00", "UTC")), at("2026-12-27", "16:00", "UTC"));
        assert_eq!(Every::Minutes(15).next(at("2026-12-24", "10:15", "UTC")), at("2026-12-24", "10:30", "UTC"));
        assert_eq!(Every::Minutes(1440).next(at("2026-12-24", "10:15", "UTC")), at("2026-12-25", "00:00", "UTC"));
    }

    #[test]
    fn words_for_the_row() {
        let days = |on| Every::Days { on, at: crate::parse_time_of_day("07:00").unwrap(), zone: parse_zone("Europe/Paris").unwrap() }.to_string();
        assert_eq!(days(Days::All), "every day at 07:00:00 in Europe/Paris");
        assert_eq!(days(Days::Work), "every weekday at 07:00:00 in Europe/Paris");
        assert_eq!(days(Days::Week(7)), "every sunday at 07:00:00 in Europe/Paris");
        assert_eq!(days(Days::Month(3)), "every month on day 3 at 07:00:00 in Europe/Paris");
        assert_eq!(Every::Minutes(90).to_string(), "every 90 minutes");
    }

    #[test]
    fn waits_get_longer() {
        assert_eq!((0..=12).map(wait).collect::<Vec<_>>(), [1, 1, 4, 16, 64, 256, 720, 720, 720, 720, 720, 720, 720]);
        // All of them together are about two days.
        assert_eq!((1..MAX_TRIES).map(wait).sum::<i64>() / 60, 53);
    }
}
