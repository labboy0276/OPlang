"""Programs that jobs start: what comes out of them, how they end, and that nothing of them
stays. Usage: starts.py program [parts], where that is examples/agent with tests/starts in it."""
import concurrent.futures, http.server, itertools, json, os, re, signal, socket, subprocess, sys, threading, time, traceback
from client import Line, Server, check, finish, token, until

APP = sys.argv[1]
Server.ports = itertools.count(19900)
KEY = "a-key-that-only-the-agent-gets"
AGENT, QUICK, STARTED = "/tmp/starts-agent", "/tmp/starts-quick", "/tmp/starts-seen"

# ---- the program ----
# It does what the question says. What it starts has `MARK` in its arguments, to find it again.
with open(AGENT, "w") as f: f.write(r'''#!/usr/bin/python3 -I
import json, os, signal, subprocess, sys, time
does, _, rest = sys.argv[-1].partition(" "); n = int(rest) if rest.isdigit() else 0
def say(*what): print(*what, flush=True)
def child(mark, code="import time; time.sleep(300)", **how): return subprocess.Popen([sys.executable, "-I", "-c", code, mark], **how)
if does == "about": say(json.dumps({"args": sys.argv[1:], "env": dict(os.environ), "in": sys.stdin.read(), "folder": os.getcwd(), "files": os.listdir(), "mode": oct(os.stat(".").st_mode)}))
elif does == "count":
    for i in range(n): say("line", i); time.sleep(.02)
elif does == "many": sys.stdout.write("".join(f"line {i}\n" for i in range(n)))
elif does == "slow": say("first"); time.sleep(300)
elif does == "key": say("the key is", os.environ["AGENT_KEY"], "!"); sys.stderr.write("oh " + os.environ["AGENT_KEY"]); sys.exit(3)
elif does == "open": sys.stdout.write("x" * n); sys.stdout.flush()
elif does == "odd": sys.stdout.buffer.write(b"a\0b \xff\r\n\n<b>\n")
elif does == "stubborn":
    code = "import signal, time; signal.signal(signal.SIGTERM, signal.SIG_IGN); time.sleep(300)"
    child(rest, code); child(rest, code, start_new_session=True)
    child(rest, "import subprocess, sys; subprocess.Popen([sys.executable, '-I', '-c', 'import time; time.sleep(300)', sys.argv[1]], start_new_session=True)")
    signal.signal(signal.SIGTERM, signal.SIG_IGN); say("ready"); time.sleep(300)
elif does == "leaves": child(rest, start_new_session=True, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL); child(rest); say("done")
elif does == "again": open("%s", "a").write("x"); time.sleep(.2)
elif does == "killed": os.kill(os.getpid(), 9)
elif does == "locked":
    os.makedirs("pkg/mod/deep"); os.makedirs("shut/in"); open("pkg/mod/file", "w").write("x"); os.symlink("/etc", "pkg/link")
    for folder, mode in ("pkg/mod/deep", 0o500), ("pkg/mod", 0o555), ("pkg", 0o555), ("shut", 0): os.chmod(folder, mode)
    say(os.getcwd())
elif does == "spy":
    found = 0
    for p in filter(str.isdigit, os.listdir("/proc")):
        try: found += b"DATABASE_URL=" in open(f"/proc/{p}/environ", "rb").read()
        except OSError: pass
    say("found", found)
elif does == "much": sys.stdout.write(("z" * 999 + "\n") * 10400); sys.stdout.flush()
elif does == "halts": child(rest); os.kill(os.getppid(), signal.SIGSTOP); say("ready"); time.sleep(300)
elif does == "kills": child(rest); say(os.getcwd()); os.kill(os.getppid(), signal.SIGKILL); time.sleep(300)
elif does == "tidy":
    signal.signal(signal.SIGTERM, lambda *_: (time.sleep(1), say("tidied up"), os._exit(0))); say(os.getcwd()); time.sleep(300)
elif does == "reads":
    say("ready")
    for l in sys.stdin: say("got", ascii(l))
    say("no more")
elif does == "never": time.sleep(300)  # and never reads
elif does == "looks":
    say(sys.stdin.isatty(), sys.stdout.isatty(), sys.stderr.isatty(), *os.get_terminal_size(), os.getsid(0) == os.getpid(), os.tcgetpgrp(0) == os.getpid())
    open("/dev/tty", "w").write("\x1b]0;a title\x07\x1b[1;31mred\x1b[0m\n"); sys.stderr.write("an error\n")
    for i in 1, 50, 100: sys.stdout.write(f"\r{i}%%"); sys.stdout.flush(); time.sleep(.05)
    say("\nabc\x08d \x1b(Bkey", os.environ.get("AGENT_KEY", "none"))
    try:
        while True: say("got", ascii(input("? ")))
    except EOFError: say("no more")
    if rest: child(rest); child(rest, start_new_session=True)
elif does == "makes":
    if rest == "links": os.symlink("/etc/passwd", "out.txt"); os.mkfifo("more.bin")
    elif rest == "large": open("out.txt", "w").write("x" * 1001); open("more.bin", "w").write("x" * 10)
    elif rest == "folder": os.rename(os.getcwd(), os.getcwd() + "-x"); os.symlink("/etc", os.getcwd()[:-2])
    elif rest != "nothing": open("out.txt", "w").write(open("in.txt").read().upper())
    say(os.getcwd(), oct(os.stat("in.txt").st_mode) if os.path.exists("in.txt") else "", sorted(os.listdir()))
elif does == "flood":
    while True: sys.stdout.write("y" * 1000 + "\n")
''' % STARTED)
with open(QUICK, "w") as f: f.write('#!/bin/sh\nfor a; do printf "%s\\n" "$a"; done\n')
for p in AGENT, QUICK: os.chmod(p, 0o755)
os.environ.update(APP_AGENT_PATH=AGENT, APP_AGENT_KEY=KEY, APP_QUICK_PATH=QUICK)

# ---- those who start it ----
class Worker:
    all, logs = [], itertools.count()
    def __init__(self, s, run="exec", **env):
        self.log = f"/tmp/starts-work{next(self.logs)}.log"
        self.p = subprocess.Popen(["bash", "-c", f"{run} {APP} work"], env={**s.env, **{k: str(v) for k, v in env.items()}}, stdout=open(self.log, "w"), stderr=subprocess.STDOUT)
        self.all.append(self)
        if not until(lambda: "Starts " in self.said() or self.p.poll() is not None, 30): raise RuntimeError(self.said())
    def said(self): return open(self.log).read()
    def children(self, of=None): of = of or self.p.pid; return open(f"/proc/{of}/task/{of}/children").read().split()
    def stop(self, how=signal.SIGTERM, wait=30): self.p.send_signal(how); return self.p.wait(wait)
class Person:
    def __init__(self, s, name="ann"):
        self.s = s; r = s.ask("POST", "/login", {"email": f"{name}@example.com", "password": "a long password", "new": "yes"})
        self.cookie = token(r[2]); s.sql("update \"user\" set may_run = true")
    def ask(self, *a, **k): return self.s.ask(*a, cookie=self.cookie, **k)
    def run(self, question, which=None, again=False):
        r = self.ask("POST", "/runs", {"question": question, "model": "Small"}) if which is None else self.ask("POST", "/more", {"question": question, "which": which, **({"again": "on"} if again else {})})
        if r[0] != 303: raise RuntimeError(r[:2])
        return int(r[2].getheader("location").rsplit("/", 1)[1])
    def state(self, id): return self.s.sql(f"select state || ' ' || why from run where id = {id}")
    def over(self, id, wait=20): until(lambda: self.state(id).split()[0] in ("Done", "Failed"), wait); return self.state(id)
    def lines(self, id):
        rows = json.loads(self.s.sql(f"select coalesce(json_agg(json_build_array(part, lines) order by part), '[]') from output where run = {id}"))
        return [l for _, lines in rows for l in lines], [p for p, _ in rows]
    def out(self, id): return self.lines(id)[0]
    def stop(self, id): return self.ask("POST", f"/runs/{id}/stop", {})[0]
    def whole(self, id, n, wait=20):
        """Waits until all that it said is there. The jobs that save it can come after the one that says that it has ended."""
        until(lambda: len(self.out(id)) >= n, wait); return self.out(id)
def alive(mark):
    """The processes with this in their arguments. One that has ended has none any more."""
    found = []
    for p in filter(str.isdigit, os.listdir("/proc")):
        try: line = open(f"/proc/{p}/cmdline").read().replace("\0", " ")
        except OSError: continue
        if re.search(mark, line): found.append(line)
    return found
def waits(s): return int(s.sql("select count(*) from op_program"))

# ---- one worker, and many runs ----
def usual():
    s = Server(APP); w = Worker(s, OP_PROGRAMS=30); ann = Person(s); ben = Person(s, "ben")
    about, key, odd, killed, long, many = (ann.run(q) for q in ("about", "key", "odd", "killed", "open 40000", "many 3000"))
    kept = json.loads(ann.whole(about, 1)[0])
    check("it gets its arguments and nothing more", kept["args"] == ["--model=Small", "--print", "--", "about"], kept)
    check("nothing of our environment", {k: v for k, v in kept["env"].items() if k != "LC_CTYPE"} == {"AGENT_KEY": "[APP_AGENT_KEY]", "PATH": "/usr/local/bin:/usr/bin:/bin"}, kept)
    check("no input, and an empty folder for itself", kept["in"] == "" and kept["files"] == [] and kept["mode"].endswith("700"), kept)
    check("that goes with it", ann.over(about).startswith("Done it ended well") and until(lambda: not os.path.exists(kept["folder"])), ann.state(about))
    check("a key that it says is not kept", ann.whole(key, 1) == ["the key is [APP_AGENT_KEY] !"], ann.out(key))
    check("nor one among its errors, which come with the end", ann.over(key) == "Failed it ended with an error\noh [APP_AGENT_KEY]", ann.state(key))
    check("signs that no text can have", ann.whole(odd, 3) == ["a\ufffdb \ufffd", "", "<b>"], ann.out(odd))
    check("ended by force", ann.over(killed) == "Failed something ended it by force", ann.state(killed))
    x = ann.whole(long, 3); check("a line without an end", [len(l) for l in x] == [16000, 16000, 8000], [len(l) for l in x])
    x = ann.whole(many, 3000); parts = ann.lines(many)[1]
    check("many lines at once, in their order", x == [f"line {i}" for i in range(3000)] and parts == list(range(1, len(parts) + 1)) and len(parts) < 40, (len(x), parts))
    bad = ann.run("--help me"); check("a question that looks like an option comes after `--`", ann.over(bad).startswith("Done"), ann.state(bad))
    id = ann.run("-x y", "quick"); check("arguments of every kind", ann.whole(id, 8) == [str(id), "--model=-x y", "page -x y", "Small", "--none", "--", "-x y", "--x y"], ann.out(id))
    id = ann.run("x", "missing"); check("a program that is not there", ann.over(id).startswith("Failed it could not be started\n/usr/local/bin/there-is-no-such-program: No such file"), ann.state(id))
    check("and the worker said so when it began", "There is no program /usr/local/bin/there-is-no-such-program on this computer, so each start of missing fails" in w.said(), w.said())
    # A page that is open.
    id = ann.run("slow"); line = Line(s.port, f"/runs/{id}", ann.cookie); check("others do not see it", ben.ask("GET", f"/runs/{id}")[0] == 404 and ben.stop(id) == 404)
    check("what it says is on the page while it runs", until(lambda: ">first" in ann.ask("GET", f"/runs/{id}")[1]) and line.open and ann.state(id).startswith("Working"))
    before = time.time(); check("someone stops it", ann.stop(id) == 303 and ann.over(id) == "Failed it was stopped", ann.state(id)); took = time.time() - before
    check("soon", took < 4, took); check("the page heard of it", line.news())
    # A stop that runs before the job that starts it. The server looks at once, because the second stop of the run above starts a job.
    early = int(s.sql("insert into run (person, model, question) select id, 'Small', 'slow' from \"user\" limit 1 returning id").split()[0])
    s.sql(f"insert into op_job (name, input, due) values ('stop', '{{\"id\": {early}}}', now()), ('begin', '{{\"id\": {early}}}', now() + interval '3 seconds')"); ann.stop(id)
    gone = until(lambda: s.sql("select count(*) from op_job where name in ('stop', 'begin')") == "0", 30)
    check("a stop before it has started is not lost", gone and ann.state(early) == "Failed it was stopped" and waits(s) == 0, (gone, ann.state(early), waits(s), s.said()[-400:]))
    # How soon a line is there.
    id = ann.run("count 300"); until(lambda: ann.out(id)); seen = []
    while ann.state(id).startswith("Working") and len(seen) < 400: seen.append((time.time(), len(ann.out(id)))); time.sleep(.02)
    # A line came between two looks, and on a busy computer there is a second between those too. So this is how long nothing came for certain.
    news = [(before, t) for (t, n), (before, m) in zip(seen[1:], seen) if n != m]; gaps = [b[0] - a[1] for a, b in zip(news, news[1:])]
    check("lines come within about a second", len(gaps) >= 3 and max(gaps) < 1.5, gaps)
    # Nothing stays, however it ends.
    marks = [f"starts-mark-{s.port}-{i}" for i in range(2)]
    a, b = ann.run(f"stubborn {marks[0]}"), ann.run(f"leaves {marks[1]}")
    check("they do start others", until(lambda: len(alive(marks[0])) >= 4), alive(marks[0]))
    check("what a program leaves behind goes when it has ended", ann.over(b) == "Done it ended well" and until(lambda: not alive(marks[1])), (ann.state(b), alive(marks[1])))
    ann.stop(a); check("whoever does not want to end is ended", ann.over(a, 25) == "Failed it was stopped" and until(lambda: not alive(marks[0])), (ann.state(a), alive(marks[0])))
    id = ann.run("flood"); check("one that says too much", ann.over(id, 40) == "Failed it said too much", ann.state(id))
    size = int(s.sql(f"select sum(length(array_to_string(lines, ''))) from output where run = {id}") or 0); check("does not fill the database", size <= 11_000_000, size)
    ids = [ann.run("much") for _ in range(3)]; x = [ann.over(i, 40) for i in ids]; check("also when it ends before anyone looks", x == ["Failed it said too much"] * 3, x)
    id = ann.run("many 250000"); x = ann.over(id, 60); n = len(ann.lines(id)[1]); check("many short lines are too much as well, because each part is a job", x == "Failed it said too much" and n <= 2000, (x, n))
    # Those that turn against the process that watches them.
    marks = [f"starts-mark-{s.port}-{does}" for does in ("halts", "kills")]
    a, b = ann.run(f"halts {marks[0]}"), ann.run(f"kills {marks[1]}"); until(lambda: ann.out(a)); ann.stop(a)
    check("one that ends its watcher goes with it", ann.over(b, 10) == "Failed the server that it ran on stopped" and until(lambda: not alive(marks[1]), 5), (ann.state(b), alive(marks[1])))
    folder = ann.whole(b, 1); check("and its folder too", len(folder) == 1 and folder[0].startswith("/tmp/op-") and until(lambda: not os.path.exists(folder[0])), folder)
    check("one that halts its watcher is ended too", ann.over(a, 40) == "Failed it was stopped" and until(lambda: not alive(marks[0]), 5), (ann.state(a), alive(marks[0])))
    # Two at once for the same row: the second one waits as a job, and is tried again.
    id = ann.run("slow twice", "quiet", again=True); check("one program for a row at a time", until(lambda: f"quiet still runs for {id}" in s.said()) and waits(s) == 0, s.said()[-500:])
    check("nothing is left of any", waits(s) == 0 and until(lambda: not w.children()), [(alive(APP), open(f"/proc/{c}/status").read()[:200], open(f"/proc/{c}/cmdline").read()) for c in w.children()])
    check("the worker says nothing of what they said", KEY not in w.said() and "line 1" not in w.said())
    check("it ends when it is told to", w.stop() == 0, w.said()[-300:]); s.stop()

# Each of these takes a minute, because no program can have a shorter limit.
def limits():
    s = Server(APP); w = Worker(s); ann = Person(s); a, b = ann.run("slow", "brief"), ann.run("slow", "quiet"); until(lambda: ann.out(a) and ann.out(b)); before = time.time()
    check("one that takes too long", ann.over(a, 80) == "Failed it took too long", ann.state(a)); check("one that says nothing", ann.over(b, 20) == "Failed it said nothing for too long", ann.state(b))
    check("and not before its time", time.time() - before > 55, time.time() - before); w.stop(); s.stop()

# ---- what a program gets to read, its terminal and its files ----
def reads():
    s = Server(APP); w = Worker(s, OP_PROGRAMS=30); ann = Person(s); ben = Person(s, "ben")
    tell = lambda id, line=None, which="asks", who=ann: who.ask("POST", f"/runs/{id}/answer", {"which": which, **({} if line is None else {"line": line})})[0]
    check("nothing keeps limits without groups, and the worker says so", "Nothing keeps tight to its `memory` and `processors` here" in w.said(), w.said())
    id = ann.run("reads", "asks"); ann.whole(id, 1)
    for i in range(3): tell(id, f"line {i} \u00e9"); ann.whole(id, i + 2)
    check("lines go to it one by one, and it can answer each", ann.out(id) == ["ready", *("got " + ascii(f"line {i} \u00e9\n") for i in range(3))], ann.out(id))
    check("nobody else can tell it something", tell(id, "x", who=ben) == 404); long = "z" * 100_000; tell(id, long); ann.whole(id, 11)
    check("a long line stays whole", "".join(ann.out(id)[4:]) == f"got '{long}\\n'", [len(l) for l in ann.out(id)])
    tell(id); check("the end of its input", ann.over(id).startswith("Done") and ann.out(id)[-1] == "no more", (ann.state(id), ann.out(id)[-1:]))
    tell(id, "too late"); check("what comes after its end does nothing", until(lambda: s.sql("select count(*) from op_job") == "0"), s.said()[-400:])
    id = ann.run("reads", "asks"); ann.whole(id, 1); tell(id, "a\nb"); check("a line break makes no second line", until(lambda: "asks gets one line at a time" in s.said()) and ann.out(id) == ["ready"], s.said()[-400:])
    s.sql("delete from op_job"); ann.stop(id)
    # Before it runs, and more than a pipe holds, to one that does not read.
    a = ann.run("never", "asks"); tell(a); b = ann.run("never", "asks"); [tell(b, "y" * 99_000) for _ in range(9)]; until(lambda: s.sql(f"select cardinality(input) from op_program where whose = '{b}'") == "9")
    time.sleep(1.5); s.sql(f"update op_program set stop = true"); before = time.time()
    check("one that never reads can still be stopped", ann.over(a, 9).startswith("Failed it was stopped") and ann.over(b, 9).startswith("Failed it was stopped") and time.time() - before < 5, (ann.state(a), ann.state(b)))
    # In a terminal.
    mark = f"starts-mark-{s.port}-screen"; id = ann.run(f"looks {mark}", "screen"); ann.whole(id, 5)
    check("a terminal of its own", ann.out(id)[0] == "True True True 200 50 True True", ann.out(id))
    check("without what only a terminal understands", ann.out(id)[1:5] == ["red", "an error", "100%", "abd key none"], ann.out(id))
    tell(id, "hello", "screen"); ann.whole(id, 6); check("it can be told something there, which does not come out again", ann.out(id)[5:] == ["? got 'hello'"], ann.out(id))
    tell(id, None, "screen"); check("and that nothing more comes", ann.over(id).startswith("Done") and ann.whole(id, 7)[6:] == ["? no more"], (ann.state(id), ann.out(id)))
    check("nothing of it stays", until(lambda: not alive(mark)), alive(mark)); id = ann.run("x y", "screen"); tell(id, None, "screen"); ann.over(id)
    # Files for it, and files from it.
    size = 2_500_000
    def paper(data):
        f = s.sql(f"insert into op_file (name, kind, data) values ('a', 'text/plain', convert_to({data}, 'UTF8')) returning id").split()[0]
        r = s.sql("insert into run (person, model, question) select min(id), 'Small', 'x' from \"user\" returning id").split()[0]; s.sql(f"insert into paper (run, file) values ({r}, {f})")
    made = lambda id: s.sql(f"select string_agg(f.name || ' ' || octet_length(f.data) || ' ' || left(convert_from(f.data, 'UTF8'), 20), ', ' order by f.name) from paper p join op_file f on f.id = p.file where p.run = {id} and f.name <> 'a'")
    paper("'hello'"); id = ann.run("makes it", "maker"); end = ann.over(id); out = ann.whole(id, 1)[0].split(" ", 2)
    check("it finds a file, and the one that it makes is kept", end == "Done it ended well" and out[1:] == ["0o100600", "['in.txt', 'out.txt']"] and made(id) == "out.txt 5 HELLO", (end, out, made(id)))
    check("its folder goes after that", until(lambda: not os.path.exists(out[0])), out)
    for what in "nothing", "links", "folder": id = ann.run(f"makes {what}", "maker"); end = ann.over(id); check(f"no file: {what}", end == "Done it ended well" and made(id) == "", (end, made(id)))
    check("and the worker says why", "its file more.bin is left out, because it is no file" in w.said() and "its file out.txt is left out" in w.said(), w.said()[-900:])
    id = ann.run("makes large", "maker"); ann.over(id); check("each has its own limit", made(id) == "more.bin 10 " + "x" * 10 and "because it has more than 1000 bytes" in w.said(), made(id))
    paper(f"repeat('abcdefghij', {size // 10})"); s.sql("update paper set made = true where file < (select max(id) from op_file)"); id = ann.run("tells", "maker")
    check("a large file for it", ann.over(id).startswith("Done"), ann.state(id)); id = ann.run("makes it", "maker"); ann.over(id); check("comes whole", "more than 1000 bytes" in w.said() and ann.state(id).startswith("Done"), ann.state(id))
    check("nothing is left of any", waits(s) == 0 and until(lambda: not w.children()), w.said()[-300:])
    # No room on the disk, for which a limit on the size of a file stands in here.
    paper(f"repeat('abcdefghij', {size // 10})"); full = Worker(s, run="trap '' XFSZ; ulimit -f 512; exec", OP_PROGRAMS=1); w.p.send_signal(signal.SIGUSR1)
    until(lambda: w.p.poll() is not None); id = ann.run("makes it", "maker"); end = ann.over(id)
    check("without room for its file, it does not start, and says why", end.startswith("Failed it could not be started") and "in.txt" in end and waits(s) == 0, (end, full.said()[-600:]))
    id = ann.run("about"); check("and its place is free again", ann.over(id).startswith("Done"), full.said()[-600:]); full.stop(); w = Worker(s)
    # Someone stops it while the database is slow with its file.
    w.stop(); id = ann.run("makes it", "maker"); until(lambda: waits(s) == 1)
    slow = subprocess.Popen(["psql", "-d", s.db, "-qc", "begin; lock table op_file; select pg_sleep(20)"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    until(lambda: s.sql("select count(*) from pg_locks where relation = 'op_file'::regclass and mode = 'AccessExclusiveLock' and granted") == "1"); w = Worker(s)
    until(lambda: s.sql("select count(*) from op_program where taken is not null") == "1"); s.sql("update op_program set stop = true"); end = ann.over(id, 10)
    check("one that still waits for its file can be stopped", end == "Failed it was stopped" and slow.poll() is None, (end, slow.poll(), w.said()[-400:]))
    s.sql("select pg_terminate_backend(pid) from pg_stat_activity where query like '%lock table op_file%' and pid <> pg_backend_pid()"); slow.wait(20)
    # The worker of an older version ends when its programs have, and takes no other.
    id = ann.run("count 100"); until(lambda: ann.out(id)); w.p.send_signal(signal.SIGUSR1); time.sleep(.7); other = ann.run("about"); new = Worker(s)
    check("the worker of an older version ends with its programs", ann.over(id).startswith("Done") and w.p.wait(10) == 0 and ann.over(other).startswith("Done") and new.said().count("[program] agent") == 2, (ann.state(id), ann.state(other), w.said()[-300:], new.said()[-300:]))
    new.stop(); s.stop()

# ---- when all of a service ends at once, as with systemd ----
def service():
    s = Server(APP); w = Worker(s); ann = Person(s); id = ann.run("tidy"); folder = ann.whole(id, 1)[0]
    holds = w.children(); programs = [p for h in holds for p in w.children(h)]; before = time.time()
    for p in [*programs, *holds, w.p.pid]: os.kill(int(p), signal.SIGTERM)
    ended = w.p.wait(40); took = time.time() - before
    check("a program can still tidy up", len(programs) == 1 and ended == 0 and ann.whole(id, 2)[1:] == ["tidied up"], (programs, ended, ann.out(id), w.said()[-500:]))
    check("and its folder goes, soon and without a complaint", not os.path.exists(folder) and took < 8 and "[error]" not in w.said(), (took, w.said()[-500:]))
    check("it did not end well, whatever it says itself", ann.over(id) == "Failed the server that it ran on stopped", ann.state(id))
    # Many people with many runs that wait. How fast programs start depends on the computer, so the same with few comes first.
    # Postgres counts the rows that it read without an index. Each look of this check at how many wait is one time all of them.
    read = lambda: int(s.sql("select coalesce(sum(seq_tup_read), 0) from pg_stat_user_tables where relname = 'op_program'"))
    def hundred(rows, most):
        s.sql(f"insert into op_program (name, whose, args, heard, ended, starter) select 'quick', '\"x' || i || '\"', '{{}}', '{{a,b,c,d}}', '{{a,b,c}}', 'p' || (i / 90) from generate_series(1, {rows}) i; analyze op_program")
        before, looks = read(), []
        w = Worker(s, OP_PROGRAMS=30); start = time.time(); done = until(lambda: looks.append(1) or waits(s) <= rows - 100, most); took = time.time() - start; w.stop()
        # What the worker read is counted when its connections are gone.
        until(lambda: s.sql("select count(*) from pg_stat_activity where datname = current_database() and query like '%op_program%' and query not like 'SELECT EXISTS%' and query not like 'INSERT%' and pid <> pg_backend_pid()") == "0")
        scanned = read() - before - len(looks) * rows; s.sql("delete from op_program"); return done, took, scanned
    few = hundred(100, 60); many = hundred(9000, 10 * few[1] + 10)  # one by one over all rows takes minutes
    check("many that wait do not hold up each other", few[0] and many[0], (few, many))
    check("and taking one does not read all that wait", many[2] < 20 * 9000, (few, many))
    # Places come free all the time here, for longer than a database gets to answer.
    s.sql("insert into op_program (name, whose, args, heard, ended, starter) select 'quick', '\"x' || i || '\"', '{}', '{a,b,c,d}', '{a,b,c}', 'p' || i from generate_series(1, 9000) i")
    w = Worker(s, OP_PROGRAMS=30); time.sleep(13); w.stop(); left = s.sql("select count(*) from op_program where taken is not null")
    check("nor is one forgotten while many wait", "does not answer" not in w.said() and left == "0" and waits(s) < 9000, (left, waits(s), w.said()[-500:])); s.stop()

# ---- a server or a worker that is gone ----
def broken():
    s = Server(APP); w = Worker(s); ann = Person(s)
    id = ann.run("count 150"); until(lambda: len(ann.out(id)) > 5)
    s.stop(); time.sleep(.5); s = Server(APP, db=s.db); ann.s = s
    check("a server that starts again loses no line", ann.whole(id, 150) == [f"line {i}" for i in range(150)] and ann.over(id).startswith("Done"), (ann.state(id), len(ann.out(id))))
    mark = f"starts-mark-{s.port}-gone"; id = ann.run(f"stubborn {mark}"); until(lambda: len(alive(mark)) >= 4)
    w.stop(signal.SIGKILL); check("without its worker, a program ends too", until(lambda: not alive(mark), 20), alive(mark))
    check("nobody says it is lost before that is sure", ann.state(id).startswith("Working") and waits(s) == 1, ann.state(id))
    # After a clock that was far ahead. From then on it counts as seen just now.
    s.sql("update op_program set seen = now() + interval '9 days'"); w = Worker(s)
    check("a sign of life from the future counts from now", until(lambda: s.sql("select seen <= now() from op_program") == "t", 30) and ann.state(id).startswith("Working"), (s.sql("select seen - now() from op_program"), ann.state(id)))
    w.stop(); s.sql("update op_program set seen = now() - interval '61 seconds'"); time.sleep(1); w = Worker(s)
    # The server still looks often, until someone has said so.
    check("then the run is lost, and does not start again", ann.over(id, 10) == "Failed the server that it ran on stopped" and waits(s) == 0 and not alive(mark), ann.state(id))
    id = ann.run("slow"); until(lambda: ann.out(id)); mark = f"starts-mark-{s.port}-end"; other = ann.run(f"stubborn {mark}"); until(lambda: len(alive(mark)) >= 4)
    ended = w.stop(); check("a worker that stops ends what it runs, and says so", ended == 0 and ann.over(id) == ann.over(other) == "Failed the server that it ran on stopped" and not alive(mark), (ended, ann.state(id), ann.state(other), w.said()[-500:]))
    id = ann.run("about"); there = until(lambda: waits(s) == 1); time.sleep(1); check("without a worker, a run waits", there and ann.state(id).startswith("Working") and waits(s) == 1, (ann.state(id), waits(s)))
    # One ends just after the server looked for news, and before it asks whether any still runs.
    s.sql("""begin; lock table op_program; select pg_sleep(1); with run as (delete from op_program returning ended, whose, starter, parts) insert into op_job (name, input, starter)
        select ended[1], jsonb_build_object(ended[2], whose::jsonb, ended[3], jsonb_build_object('how', 'stopped', 'code', null, 'errors', '', 'parts', parts)), starter from run; commit""")
    check("an end is not missed between two looks", ann.over(id, 8) == "Failed it was stopped", ann.state(id))
    # Nobody was there for a while. Then the server does not look often any more, but often enough.
    id = ann.run("about"); until(lambda: waits(s) == 1); s.sql("update op_program set since = now() - interval '2 minutes'"); time.sleep(1.5)
    w = Worker(s); check("what a worker does after a long wait is seen soon", ann.over(id, 8).startswith("Done"), ann.state(id)); w.stop()
    # Programs that the app does not have any more. The second one can be of a newer version, which starts just now.
    old, new = ann.run("about"), ann.run("about"); until(lambda: waits(s) == 2)
    for id, name, hours in (old, "older", 25), (new, "newer", 23): s.sql(f"update op_program set name = '{name}', since = now() - interval '{hours} hours' where whose = '{id}'")
    w = Worker(s); check("a run of a program that is gone does not wait forever", ann.over(old, 8) == "Failed it could not be started\nThe app has no program older any more", ann.state(old))
    check("but one of a program that can be new does", ann.state(new).startswith("Working") and waits(s) == 1, ann.state(new)); s.sql("delete from op_program")
    # A connection that breaks is no reason to say anything twice.
    id = ann.run("count 150"); until(lambda: len(ann.out(id)) > 5)
    for _ in range(3): s.sql("select pg_terminate_backend(pid) from pg_stat_activity where datname = current_database() and query like '%op_program%' and pid <> pg_backend_pid()"); time.sleep(.6)
    check("a connection that breaks loses nothing", ann.whole(id, 150) == [f"line {i}" for i in range(150)], (len(ann.out(id)), w.said()[-600:]))
    mark = f"starts-mark-{s.port}-gone-row"; id = ann.run(f"slow {mark}"); until(lambda: ann.out(id)); s.sql(f"delete from op_program where whose = '{id}'")
    check("a run that someone deletes ends", until(lambda: "is over: lost" in w.said() and not alive(mark)), w.said()[-300:])
    w.stop(); s.stop()

# ---- a token for each start, and going on after a worker that is gone ----
def fresh():
    asked, slow = [], threading.Event()
    class Hub(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_): pass
        def do_POST(self):
            sent = json.loads(self.rfile.read(int(self.headers["content-length"]))); sent["run"] = int(sent["run"]); asked.append(sent); n = len(asked)
            if sent["for"] == "waits": slow.wait(30)
            gives = {"refused": (403, b"{}"), "empty": (200, b'{"token": ""}')}.get(sent["for"], (200, json.dumps({"token": f"{KEY}-token-{n}"}).encode()))
            if sent["for"] == "later" and [a["for"] for a in asked].count("later") < 3: gives = 503, b""
            try: self.send_response(gives[0]); self.send_header("content-type", "application/json"); self.send_header("content-length", str(len(gives[1]))); self.end_headers(); self.wfile.write(gives[1])
            except OSError: pass  # nobody waits for it any more
    hub = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Hub); threading.Thread(target=hub.serve_forever, daemon=True).start()
    s = Server(APP, APP_HUB_URL=f"http://127.0.0.1:{hub.server_port}", OP_URL="https://site.example"); w = Worker(s); ann = Person(s)
    id = ann.run("key", "fresh"); x = ann.whole(id, 1)
    check("a token of a service gets to the program, and never comes out of it", x == ["the key is [AGENT_KEY] !"] and ann.over(id) == "Failed it ended with an error 1\noh [AGENT_KEY]" and [(a["run"], a["for"]) for a in asked] == [(id, "key")], (x, ann.state(id), asked))
    check("the function that gives it knows the address of the site", asked[0]["from"] == f"https://site.example/runs/{id}", asked)
    id = ann.run("about", "fresh"); env = json.loads(ann.whole(id, 1)[0])["env"]; check("next to a key that it is a longer one of", env["AGENT_KEY"] == "[AGENT_KEY]" and env["PLAIN"] == "[APP_AGENT_KEY]", env)
    check("each start has a new one", len(asked) == 2, asked)
    for what in "refused", "empty": id = ann.run(what, "fresh"); check(f"without one, it does not start: {what}", ann.over(id) == f"Failed it could not be started 1\n{AGENT}: `hub_token` gave no AGENT_KEY", ann.state(id))
    id = ann.run("later", "fresh"); check("it asks more than once", ann.over(id) == "Done it ended well 1" and len(asked) == 11, (ann.state(id), asked))
    id = ann.run("waits", "fresh"); until(lambda: asked[-1]["for"] == "waits"); before = time.time(); ann.s.sql("update op_program set stop = true"); end = ann.over(id, 8)
    check("one that waits for its token can be stopped", end.startswith("Failed it was stopped") and time.time() - before < 5, end); slow.set()
    # While it waits and while it runs, its row is there, and the server has its log.
    id = ann.run("slow", "fresh"); until(lambda: ann.out(id)); rows = s.sql("select row_to_json(p)::text from op_program p")
    check("its token is saved nowhere", "-token-" not in rows and '"slow"' in rows and "-token-" not in w.said() + s.said(), rows)
    # Its worker is gone, twice. Then it has had its tries.
    def gone(n):
        nonlocal w
        w.stop(signal.SIGKILL); s.sql("update op_program set seen = now() - interval '61 seconds'"); w = Worker(s); return until(lambda: len(ann.out(id)) == n, 20)
    went = gone(2), gone(3); parts = ann.lines(id); check("one whose worker is gone goes on, and its parts too", went == (True, True) and parts == (["first"] * 3, [1, 2, 3]) and ann.state(id).startswith("Working"), (went, parts, ann.state(id)))
    args = s.sql("select args[1] || ' ' || tries from op_program"); check("with other arguments, and it knows how often", args == f"--resume={id} 3", args)
    check("each of them with a token of its own", [a["run"] for a in asked].count(id) == 3, asked)
    w.stop(signal.SIGKILL); s.sql("update op_program set seen = now() - interval '61 seconds'"); w = Worker(s)
    check("but only as often as the app says", ann.over(id) == "Failed the server that it ran on stopped 3" and waits(s) == 0 and len(ann.out(id)) == 3, (ann.state(id), ann.out(id)))
    # Someone wanted it to stop, and then its server was gone.
    id = ann.run("slow", "fresh"); until(lambda: ann.out(id)); w.stop(signal.SIGKILL); s.sql("update op_program set stop = true, seen = now() - interval '61 seconds'"); w = Worker(s)
    check("one that someone has stopped does not go on after that", ann.over(id) == "Failed it was stopped 1" and waits(s) == 0, ann.state(id))
    id = ann.run("slow", "fresh"); until(lambda: ann.out(id)); ann.s.sql("update op_program set stop = true"); check("one that someone stops does not go on", ann.over(id) == "Failed it was stopped 1" and waits(s) == 0, ann.state(id))
    w.stop(); w = Worker(s, APP_HUB_URL="http://127.0.0.1:9"); id = ann.run("key", "fresh")
    check("a service that is not there", ann.over(id, 40).startswith("Failed it could not be started") and not ann.out(id), (ann.state(id), w.said()[-500:])); w.stop(); s.stop(); hub.shutdown()

# ---- two workers ----
def two():
    if os.path.exists(STARTED): os.remove(STARTED)
    s = Server(APP); both = [Worker(s, OP_PROGRAMS=3) for _ in range(2)]; ann, ben = Person(s), Person(s, "ben")
    with concurrent.futures.ThreadPoolExecutor(8) as p: ids = list(p.map(lambda _: ann.run("again"), range(12)))
    check("two workers start each run once", all([ann.over(i, 40).startswith("Done") for i in ids]) and len(open(STARTED).read()) == 12, (open(STARTED).read(), [ann.state(i) for i in ids]))
    check("and both do some of it", all(" starts" in w.said() for w in both))
    slow = [ann.run("slow") for _ in range(6)]; until(lambda: s.sql("select count(*) from op_program where taken is not null") == "4")
    id = ben.run("about"); check("whoever starts many leaves a place for others", ben.over(id).startswith("Done") and s.sql("select count(*) from op_program where taken is null") == "2")
    waited = s.sql("select string_agg(whose, ' ') from op_program where taken is null").split()
    [ann.stop(int(i)) for i in waited]; check("one that waits can be stopped, and never starts", all([ann.over(int(i), 5) == "Failed it was stopped" for i in waited]) and not any(ann.out(int(i)) for i in waited) and s.sql("select count(*) from op_program where taken is not null") == "4", waited)
    [ann.stop(i) for i in slow]; check("all of them can be stopped", all([ann.over(i, 30) == "Failed it was stopped" for i in slow]), [ann.state(i) for i in slow])
    [w.stop() for w in both]; s.stop()

# ---- as someone who is not root ----
def spied():
    s = Server(APP); nobody = "exec setpriv --reuid=65534 --regid=65534 --clear-groups"; w = Worker(s, run=nobody); ann = Person(s)
    # The same server once more, as that user, so that a program could look at both.
    other = Server(APP, db=s.db, run=nobody)
    # And as `migrate`, which waits here for a database that says nothing.
    silent = socket.create_server(("127.0.0.1", 0)); env = {**s.env, "DATABASE_URL": f"postgres://a:b@127.0.0.1:{silent.getsockname()[1]}/x?sslmode=disable"}
    migrate = subprocess.Popen(["bash", "-c", f"{nobody} {APP} migrate"], env=env, stderr=subprocess.DEVNULL); silent.settimeout(10); line = silent.accept()
    # One that hides nothing, so that this sees something at all.
    plain = subprocess.Popen(["bash", "-c", f"{nobody} sleep 60"], env=env); until(lambda: open(f"/proc/{plain.pid}/comm").read() == "sleep\n")
    id = ann.run("spy"); check("a program cannot read the settings of those who start it", ann.whole(id, 1) == ["found 1"] and migrate.poll() is None, (ann.out(id), ann.state(id), migrate.poll()))
    for p in migrate, plain: p.kill(); p.wait()
    line[0].close(); silent.close()
    # As unpacked archives are. Only root can remove something from a folder like that, and this worker is not root.
    id = ann.run("locked"); folder = ann.whole(id, 1)[0]; ann.over(id)
    check("a folder that the program has closed for everyone goes too", folder.startswith("/") and until(lambda: not os.path.exists(folder)) and "[error]" not in w.said() and os.path.exists("/etc/passwd"), (folder, ann.state(id), w.said()[-400:]))
    look = subprocess.run(["setpriv", "--reuid=65534", "--regid=65534", "--clear-groups", APP, "hold", "-", "-", "/tmp/nothing-there", "/bin/true"], capture_output=True, text=True, stdin=subprocess.DEVNULL)
    check("only a worker can use what starts them", look.returncode == 1 and "only `work` starts this" in look.stderr, look)
    w.stop(); other.stop(); s.stop()

def whole(f):
    try: f()
    except Exception: check(f"all of {f.__name__}", False, traceback.format_exc() + "".join(w.said()[-600:] for w in Worker.all))
try:
    with concurrent.futures.ThreadPoolExecutor() as p: list(p.map(whole, [f for f in (limits, usual, reads, broken, fresh, service, two, spied) if f.__name__ in sys.argv[2:] or not sys.argv[2:]]))
finally:
    for w in Worker.all:
        if w.p.poll() is None: w.p.kill()
finish("checks of programs that a program starts")
