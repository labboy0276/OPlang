//! Jobs: functions that are started, and that nobody waits for. What one is given
//! waits in the database as JSON until a server has time for it. It is saved together
//! with all else that a request does, so a request that fails starts nothing.

use super::*;

/// What only goes with someone who looks at a page.
const BROWSER: [&str; 2] = ["request", "cookies"];
/// So many of one person can wait that are due. Whoever starts more hears that.
const MOST_WAITING: usize = 1000;
/// And so many with those that are due later. Or someone could name a moment before all the others
/// each time, and then none of those would count.
const MOST_LATER: usize = 10_000;
/// What starts or ends a session.
const SESSIONS: [&str; 3] = ["login", "sign_in", "logout"];

pub(super) fn uses(u: &Uses, effect: &str) -> bool {
    u.names.iter().any(|n| n.0 == effect)
}
/// The functions and jobs that `body` names, each where it does.
fn named<'p>(body: &'p [Stmt], look: &mut dyn FnMut(&'p str, Span)) {
    for s in body {
        crate::walk::stmt(s, &mut |e| crate::walk::names(e).into_iter().for_each(|(n, s)| look(n, s)));
    }
}
/// The jobs that this one starts whatever happens, and without a pause. However a program
/// ends, one of them hears it.
fn always_starts(f: &Func) -> Vec<&str> {
    fn returns(s: &Stmt) -> bool {
        match s {
            Stmt::Return(..) => true,
            Stmt::If(turns, no) => turns.iter().flat_map(|t| &t.1).chain(no).any(returns),
            Stmt::For(_, body) => body.iter().any(returns),
            _ => false,
        }
    }
    // A `?` that ends it undoes what it has started, also before that.
    let mut asks = f.job.is_none();
    f.body.iter().for_each(|s| crate::walk::stmt(s, &mut |e| asks |= matches!(e.k, E::Try(_))));
    let started = |s| match s {
        &Stmt::Ex(Expr { k: E::Call(ref on, ref args), .. }) => match (&on.k, &args[..]) {
            (E::Field(on, m, _), [Expr { k: E::Call(job, _), .. }]) if m == "start" && matches!(&on.k, E::Name(n) if n == "jobs") => if let E::Name(n) = &job.k { Some(&n[..]) } else { None },
            (E::Field(_, m, _), [_, _, _, Expr { k: E::Name(ended), .. }, ..]) if m == "start" => Some(&ended[..]),
            _ => None,
        },
        _ => None,
    };
    f.body.iter().take_while(|s| !asks && !returns(s)).filter_map(started).collect()
}
/// What a job is given, as the fields of a record. A person is kept as their id.
fn fields(f: &Func) -> Vec<Column> {
    f.params.iter().map(|(n, s, t)| Column {
        name: n.clone(), s: *s, ty: if *t == Ty::SignedIn { Ty::Id("User".into()) } else { t.clone() }, end: s.1, limits: Limits::default(), items: Limits::default(),
        unique: false, cascade: false, free: None, default: None, other: None, kept: None,
    }).collect()
}

impl<'p> Gen<'p> {
    /// Checks what a job takes, and when it runs by itself.
    pub(super) fn job(&mut self, f: &'p Func) {
        let mut person = false;
        for (n, s, t) in &f.params {
            if *t == Ty::SignedIn {
                if std::mem::replace(&mut person, true) {
                    self.err("OP103", "A job acts for one person.", *s).help = Some("Take the others as `Id<User>`.".into());
                }
                self.needs_user(*s);
                continue;
            }
            // Only a program tells it that, see `hears`.
            if *t == Ty::Ended {
                continue;
            }
            let item = if let Ty::List(t) = bare(t) { &**t } else { bare(t) };
            if self.in_json(item, false) {
                if let Ty::Row(n) = item {
                    self.reads(n, From::Job);
                }
                continue;
            }
            let help = match item {
                Ty::Row(t) => format!("Give it the id, like `{n}: Id<{t}>`, and load the row in the job. By then it can have changed."),
                Ty::SignedIn => "Start it for someone who is signed in, with `if let user = visitor`, or take the id: `Id<User>?`.".into(),
                t if hidden(t) => "It would wait in the database, and be in every backup. Load it or make it in the job.".into(),
                Ty::Upload | Ty::Image | Ty::File => "Save the file in a row first, and give the job the id of that.".into(),
                Ty::Html | Ty::Xml | Ty::Reply => "Give it what that is made of, and make it in the job.".into(),
                _ => "Use a type that a table column can have, or a `type` with such fields.".into(),
            };
            self.err("OP103", format!("What a job is given waits in the database, so it cannot be {}.", show(t)), *s).help = Some(help);
        }
        for (e, s) in f.uses.names.iter().filter(|u| BROWSER.contains(&u.0.as_str())) {
            self.err("OP204", format!("A job cannot use `{e}`, because nobody is there with a browser when it runs."), *s).help = Some("Take that from the request where the job is started, and give it to the job.".into());
        }
        if let Some((at, (_, s, _))) = f.every().zip(f.params.first()) {
            let when = self.src.get(at.s.0..at.s.1).unwrap_or("every ...");
            self.err("OP103", "Nobody gives this to a job that runs by itself.", *s).help =
                Some(format!("Let it load what it needs. Or make a second job for each of them, without `{when}`, that this one starts."));
        }
    }
    /// A job can start itself again, for the next hundred rows or the next hour. But if
    /// it always does that at once, it runs without end and does nothing else.
    pub(super) fn never_rests(&mut self, places: &HashMap<&str, usize>) {
        let starts: Vec<Vec<usize>> = self.p.funcs.iter().map(|f| always_starts(f).into_iter().filter_map(|n| places.get(n).copied()).collect()).collect();
        for i in circles(&starts, &callees_first(&starts)) {
            let f = &self.p.funcs[i];
            self.err("OP104", format!("`{}` ends up starting itself again each time it runs, at once and without end.", f.name), f.s).help =
                Some("Say from when on it may run, like `jobs.start(look_again(), time.now().plus_seconds(600))`. Or start it only `if` there is more to do. What always runs says `every 10 minutes`.".into());
        }
    }
    /// Sessions belong to a browser too, wherever a job gets to one.
    pub(super) fn no_sessions(&mut self) {
        let mut found = vec![];
        let p = self.p;
        let jobs = p.funcs.iter().filter(|f| f.job.is_some() && uses(&f.uses, "auth")).map(|f| (f.body.iter().collect::<Vec<_>>(), false));
        let lines = p.tests.iter().map(|t| (t.1.iter().filter_map(|c| if let Check::Do(s, _) = c { Some(s) } else { None }).collect(), true));
        let lines = lines.chain(p.first.iter().map(|f| (f.1.iter().map(|l| &l.0).collect(), true)));
        for (body, test) in jobs.chain(lines) {
            // What is left to look at, and where the first of them is called.
            let (mut next, mut seen) = (vec![(body, None::<(Span, &String)>)], HashSet::new());
            while let Some((body, by)) = next.pop() {
                for s in body {
                    crate::walk::stmt(s, &mut |e| if let E::Call(c, _) = &e.k {
                        match &c.k {
                            E::Field(on, m, _) if SESSIONS.contains(&m.as_str()) && matches!(&on.k, E::Name(n) if n == "auth") => found.push((m, by.map_or(e.s, |b| b.0), by.map(|b| b.1), test)),
                            E::Name(n) => next.extend(self.by_func.get(n.as_str()).filter(|f| f.job.is_none() && uses(&f.uses, "auth") && seen.insert(&f.name)).map(|f| (f.body.iter().collect(), Some((by.map_or(e.s, |b| b.0), &f.name))))),
                            _ => {}
                        }
                    });
                }
            }
        }
        for (m, s, within, test) in found {
            let what = within.map_or(format!("`auth.{m}` is"), |f| format!("`{f}` has `auth.{m}` in it, which is"));
            let (who, help) = if test { ("a test", "Let a visitor do it, like `as ann post \"/login\" { email: \"ann@example.com\", password: \"a long password\" }`.") } else { ("a job", "Do that in the route.") };
            self.err("OP204", format!("{what} about the session of a browser, and {who} has none."), s).help = Some(help.into());
        }
    }

    /// The Rust for one.
    pub(super) fn job_code(&mut self, f: &'p Func, out: &mut String) {
        self.ret = Ret::Job;
        let (name, cols) = (format!("J_{}", f.name), fields(f));
        let (mut parts, mut body) = (String::new(), String::new());
        for (n, s, t) in &f.params {
            let v = self.declare(n, *s, t.clone(), false);
            _ = write!(parts, "c_{n}: {v}, ");
            if *t == Ty::SignedIn {
                let u = self.people();
                let q = self.user(format!("SELECT {COLUMNS} FROM {} u WHERE {} = $1::{}", u.table, u.id, u.key));
                _ = writeln!(body, "let {v}: T_User<'a> = cx.person(&Q{q}, R{q}, {v}).await?;");
            }
        }
        if !cols.is_empty() {
            out.push_str(&(structure(&name, &cols, None, false) + &reader(&name, &cols)));
            body.insert_str(0, &format!("let {name} {{ {parts}.. }} = cx.job_input({name}::read)?;\n"));
        }
        body.push_str(&self.block(&f.body));
        self.check_effects(&f.uses, &format!("`{}`", f.name), Some(&f.name));
        self.done(&body);
        _ = write!(out, "async fn j_{}<'a>(cx: &'a Ctx<'a>) -> Result<Option<&'a str>, Stop> {{\n{body}Ok(None)\n}}\n", f.name);
    }
    /// `return` in a job. Nobody gets what it would give.
    pub(super) fn job_ends(&mut self, e: Option<&'p Expr>) -> String {
        let Some(e) = e else { return "return Ok(None);\n".into() };
        if let E::Call(f, a) = &e.k {
            if matches!(&f.k, E::Name(n) if n == "try_later") {
                return self.args("try_later", &[Ty::Text], a, e.s).map_or(String::new(), |a| format!("return Ok(Some({}));\n", a[0]));
            }
        }
        self.err("OP105", "A job gives nothing back, because nobody waits for it.", e.s).help =
            Some("`return` alone ends it. `return try_later(\"why\")` undoes what it did, and lets it run again later.".into());
        String::new()
    }

    /// `jobs.start(send_invoice(order.id))`, or with the moment from which it may run.
    pub(super) fn start(&mut self, a: &'p [Expr], s: Span) -> Typed {
        let none = (Ty::Unit, String::new());
        self.use_effect("jobs", s);
        let is_job = |g: &Self, n: &str| g.by_func.get(n).copied().filter(|f| f.job.is_some());
        let (call, when) = match a {
            [call] => (call, None),
            [call, when] => (call, Some(when)),
            _ => {
                self.err("OP105", format!("`jobs.start` takes a job, and maybe a moment, found {} values.", a.len()), s).help =
                    Some("Write it like `jobs.start(remind(booking.id))`, or `jobs.start(remind(booking.id), booking.starts.plus_days(-1))`.".into());
                self.visit(a);
                return none;
            }
        };
        let (n, at, given) = match &call.k {
            E::Call(c, given) if matches!(c.k, E::Name(_)) => (if let E::Name(n) = &c.k { n } else { "" }, c.s, Some(given)),
            E::Name(n) => (&n[..], call.s, None),
            _ => {
                self.err("OP105", "`jobs.start` takes a job here, with what it is given.", call.s).help = Some("Write it like `jobs.start(remind(booking.id))`.".into());
                self.visit(a);
                return none;
            }
        };
        let (Some(f), Some(given)) = (is_job(self, n), given) else {
            if is_job(self, n).is_some() {
                let d = self.err("OP105", format!("Say what `{n}` is given, also if that is nothing."), at);
                d.edit = Some(((at.1, at.1), "()".into()));
            } else if self.by_func.contains_key(n) {
                self.err("OP105", format!("`{n}` is a function, and only a job can be started."), at).help =
                    Some(format!("Call it here, or declare it with `job {n}` in place of `fn {n}`. A job gives nothing back."));
            } else {
                let known = self.others(self.p.funcs.iter().filter(|f| f.job.is_some()).map(|f| &f.name));
                self.unknown("OP101", "job", n, at, &known);
                if known.is_empty() {
                    self.diags.last_mut().unwrap().help = Some(format!("Declare it at the top level, like `job {n}(order: Id<Order>) uses db.read, mail {{ ... }}`."));
                }
            }
            given.into_iter().for_each(|a| self.visit(a));
            when.into_iter().for_each(|e| _ = self.expr(e, None));
            return none;
        };
        if f.params.iter().any(|p| p.2 == Ty::Ended) {
            self.err("OP105", format!("Only a program tells `{n}` how it ended."), call.s).help = Some(format!("Name it where the program is started: `agent.start(run.id, [], heard, {n})`."));
            self.visit(given);
            return none;
        }
        let sig: Vec<Ty> = f.params.iter().map(|p| p.2.clone()).collect();
        let args = self.args(n, &sig, given, call.s);
        let before = self.diags.len();
        let when = when.map_or("None".into(), |e| format!("Some({})", self.want(e, &Ty::Time)));
        if let Some(d) = self.diags.get_mut(before).filter(|d| d.msg.starts_with("Expected Time,")) {
            d.help = Some("This is the moment from which it may run, like `time.now().plus_days(1)`.".into());
        }
        let Some(args) = args else { return none };
        sig.iter().for_each(|t| self.as_a_whole(t, true));
        // Those that are due when this one is count: a moment that is named is a little
        // later than `now()`, and one request could start any number for it.
        let add = self.query(format!(
            "INSERT INTO op_job (name, input, starter, due) SELECT $1, $2::text::jsonb, $3, greatest($4::timestamptz, now()) \
             WHERE $5 OR (SELECT count(*) FROM (SELECT FROM op_job WHERE starter = $3 AND due <= greatest($4::timestamptz, now()) LIMIT {MOST_WAITING}) waits) < {MOST_WAITING} \
             AND ($4::timestamptz IS NULL OR $4 <= now() OR (SELECT count(*) FROM (SELECT FROM op_job WHERE starter = $3 AND due < 'infinity' LIMIT {MOST_LATER}) waits) < {MOST_LATER})"
        ));
        let (mut types, mut values, mut json) = (String::new(), String::new(), String::new());
        for (i, ((name, _, t), a)) in f.params.iter().zip(&args).enumerate() {
            _ = write!(types, "{}, ", rust(t));
            _ = write!(values, "{a}, ");
            let (lead, id) = (if i == 0 { "{" } else { "," }, if *t == Ty::SignedIn { ".c_id" } else { "" });
            _ = write!(json, "o.push_str({:?}); a.{i}{id}.json(&mut o, true); ", format!("{lead}\"{name}\":"));
        }
        let open = if json.is_empty() { "o.push('{'); " } else { "" };
        (Ty::Unit, format!("{{ let a: ({types}) = ({values}); let when = {when}; let mut o = cx.buf(); {open}{json}o.push('}}'); cx.start_job(&Q{add}, {n:?}, rt::done(o), when).await? }}"))
    }

    /// The first in `body` of those functions and jobs, and where it is named. With
    /// `mailing`, whether this can lead to mail that goes out later, from a job.
    pub(super) fn led(&self, body: &'p [Stmt], to: &HashSet<&'p str>) -> Option<(&'p str, Span)> {
        let mut found = None;
        named(body, &mut |n, s| if found.is_none() && to.contains(n) { found = Some((n, s)) });
        found
    }
    /// The functions and jobs with this effect, and those that lead to one of them.
    pub(super) fn who(&self, calls: &[Vec<usize>], effect: &str) -> HashSet<&'p str> {
        let (all, mut found) = (&self.p.funcs, HashSet::new());
        let mut callers = vec![vec![]; calls.len()];
        calls.iter().enumerate().for_each(|(f, to)| to.iter().for_each(|g| callers[*g].push(f)));
        let mut next: Vec<usize> = (0..all.len()).filter(|i| uses(&all[*i].uses, effect) || effect == "mail" && self.texting(&all[*i].body)).collect();
        while let Some(i) = next.pop() {
            if found.insert(&all[i].name[..]) {
                next.extend(&callers[i]);
            }
        }
        found
    }

    /// Whether a service sends a message to someone in there.
    pub(super) fn texting(&self, body: &'p [Stmt]) -> bool {
        let mut found = false;
        body.iter().for_each(|s| crate::walk::stmt(s, &mut |e| found |= super::picked::texted(self.p, e).is_some()));
        found
    }

    /// The part of `impl App` about jobs.
    pub(super) fn jobs(&mut self, out: &mut String) {
        let all: Vec<&'p Func> = self.p.funcs.iter().filter(|f| f.job.is_some()).collect();
        if all.is_empty() {
            return;
        }
        let names: String = all.iter().map(|f| format!("{:?}, ", f.name)).collect();
        let arms: String = all.iter().map(|f| format!("{0:?} => j_{0}(cx).await, ", f.name)).collect();
        let mut every = String::new();
        for f in &all {
            let Some(Every { often, .. }) = f.every() else { continue };
            let when = match often {
                Often::Minutes(n) => format!("Minutes({n})"),
                Often::Days { on, at, zone } => {
                    let at = self.fixed_time(at, "time_of_day", Ty::TimeOfDay, "07:00");
                    let zone = self.fixed_time(zone, "zone", Ty::Zone, "Europe/Paris");
                    let on = match on {
                        Days::Week(n) => format!("Week({n})"),
                        Days::Month(n) => format!("Month({n})"),
                        on => format!("{on:?}"),
                    };
                    format!("Days {{ on: Days::{on}, at: {at}, zone: {zone} }}")
                }
            };
            _ = write!(every, "({:?}, Every::{when}), ", f.name);
        }
        _ = write!(out, "const JOBS: &'static [&'static str] = &[{names}];\nfn schedules() -> Vec<(&'static str, Every)> {{ vec![{every}] }}\n\
            async fn job<'a>(cx: &'a Ctx<'a>, name: &str) -> Result<Option<&'a str>, Stop> {{ match name {{ {arms}_ => Ok(None) }} }}\n");
    }
    /// The time or the zone of a schedule. It is known when the server starts.
    fn fixed_time(&mut self, e: &'p Expr, name: &str, t: Ty, like: &str) -> String {
        if let Some(text) = literal(e) {
            let d = self.err("OP105", format!("Write `{name}({text:?})`."), e.s);
            d.edit = Some((e.s, format!("{name}({text:?})")));
            return String::new();
        }
        let written = matches!(&e.k, E::Call(f, _) if matches!(&f.k, E::Name(n) if n == name));
        if !written && !server_says(e) {
            self.err("OP105", "This has to be known when the server starts.", e.s).help = Some(format!("Write it in place, like `{name}({like:?})`, or take it from `settings`."));
            return String::new();
        }
        self.want(e, &t)
    }
}
