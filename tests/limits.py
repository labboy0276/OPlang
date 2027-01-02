"""Checks that no visitor, and no number of them, can take the servers down.
Every check here gets a server of its own. Usage: limits.py notes_program features_program [-v] [names of checks]"""
import asyncio, concurrent.futures, fcntl, http.client, itertools, os, random, re, resource, select, signal, socket, subprocess, sys, threading, time, urllib.parse as U
from client import Holding, Line, PG, Server, check, finish, new_database, psql, someone, token, until, waiting

NOTES, FEATURES = sys.argv[1:3]
resource.setrlimit(resource.RLIMIT_NOFILE, (4096, resource.getrlimit(resource.RLIMIT_NOFILE)[1]))
PROCESSORS = sorted(os.sched_getaffinity(0))
def on(first, last):
    """Runs a server on these processors only, or on the last two of a computer that has fewer."""
    return f"exec taskset -c {','.join(map(str, PROCESSORS[first:last + 1] or PROCESSORS[-2:]))}"

def ready(wait, *all):
    """Which of these have something to read, after so many seconds at most. Not with select(), which only knows the first 1024 files."""
    asked = select.poll()
    for one in all: asked.register(one, select.POLLIN)
    there = {number for number, _ in asked.poll(wait * 1000)}
    return [one for one in all if one.fileno() in there]
def get(path): return f"GET {path} HTTP/1.1\r\nHost: x\r\n\r\n".encode()
def post(path, **form):
    b = U.urlencode(form).encode()
    return f"POST {path} HTTP/1.1\r\nHost: x\r\nConnection: close\r\nContent-Type: application/x-www-form-urlencoded\r\nContent-Length: {len(b)}\r\n\r\n".encode() + b

async def flood(s, people, until, request, seen=None):
    """Many people who send one request after the other. Returns the statuses. Whoever wants to look at them meanwhile gives the list for them."""
    seen = [] if seen is None else seen
    async def person(i):
        for n in itertools.count():
            if time.time() > until: return
            try:
                r, w = await asyncio.open_connection("127.0.0.1", s.port)
                w.write(request(i, n))
                seen.append((await asyncio.wait_for(r.read(), 30))[9:12].decode()); w.close()
            except OSError: await asyncio.sleep(0.05)
    await asyncio.gather(*map(person, range(people)))
    return seen

BIG = "/big?n=100000"  # 4 MB
JOIN = {"name": "Ann", "email": "ann@example.com", "password": "correct horse"}

def queued_requests():
    s = Server(FEATURES, OP_MEMORY_MB=300)
    check("little memory means few threads", "with 1 threads" in s.said(), s.said())
    c = s.connect(get(BIG) * 300)
    end = time.time() + 3
    while time.time() < end and s.peak() < 200: time.sleep(0.1)
    check("one connection that queues requests does not fill the memory", s.peak() < 200, f"{s.peak()} MB")
    check("others are served meanwhile", s.ask("GET", "/who", timeout=5)[0] == 200)
    c.close(); s.stop()

def slow_readers():
    s = Server(FEATURES, OP_THREADS=2, OP_MEMORY_MB=400, OP_STALL_SECONDS=4)
    slow, start = [], time.time()
    for _ in range(100):
        c = socket.socket(); c.setsockopt(socket.SOL_SOCKET, socket.SO_RCVBUF, 4096); c.connect(("127.0.0.1", s.port))
        c.sendall(get(BIG)); c.setblocking(False); slow.append((c, bytearray()))
    small, big = [], []
    while time.time() - start < 9:  # they take 10 kB a second, so never stop completely
        for c, got in slow:
            try: got += c.recv(2048)
            except OSError: pass
        small.append(s.ask("GET", "/who", timeout=5)[0])
        big.append(s.ask("GET", BIG, timeout=5)[0]) if time.time() - start > 7 else None
        time.sleep(0.2)
    refused = sum(got[9:12] == b"503" for _, got in slow)
    check("slow visitors do not fill the memory", s.peak() < 250 and refused > 30, f"{s.peak()} MB, {refused} refused")
    check("small pages work meanwhile", set(small) == {200}, small)
    check("large pages work again soon", set(big) == {200}, big)
    for c, _ in slow: c.close()
    s.stop()

def slow_senders():
    s = Server(FEATURES, OP_THREADS=1)
    def send(size, pace):
        """A form of this many bytes, at this many bytes a second. Returns the status."""
        c = s.connect(f"POST /yes HTTP/1.1\r\nHost: x\r\nContent-Type: application/x-www-form-urlencoded\r\nContent-Length: {size}\r\n\r\n".encode())
        start, sent, body = time.time(), 0, b"ok=on&more=" + b"x" * size
        while sent < size:
            due = min(size, int((time.time() - start) * pace)) - sent  # never ahead of the pace
            try: c.sendall(body[sent:sent + due]); sent += max(due, 0)
            except OSError: break
            if ready(0.05, c): break  # an answer before everything is sent
        c.settimeout(40)
        try: return c.recv(4096)[9:12].decode()
        except OSError as e: return str(e)
    # The first is a phone on a weak network. The second sends too little to be anyone.
    with concurrent.futures.ThreadPoolExecutor() as ex: seen = list(ex.map(send, (200_000, 60_000), (10_000, 1_000)))
    check("a slow visitor can send a form, and a trickle runs out of time", seen == ["200", "408"], seen)
    s.stop()

def long_loop():
    s = Server(FEATURES, OP_THREADS=1)
    start = time.time(); status = s.ask("GET", "/scan?n=99999999", timeout=20)[0]; took = time.time() - start
    check("a loop with costly turns is stopped", status == 500 and took < 9, (status, took))
    check("a loop that ends in time is not", s.ask("GET", "/scan?n=500")[:2] == (200, "0"))
    few, many = s.ask("GET", "/crawl?n=2"), s.ask("GET", "/crawl?n=200", timeout=120)
    check("a loop with few turns that are each very slow is stopped too", few[:2] == (200, "2") and many[0] == 500 and len(re.findall(r"\[error\] GET /(?:scan|crawl): the handler panicked: features\.opl:\d+: a loop ran for more than", s.said())) == 2, (few[:2], many[:2], s.said()))
    # A column that someone made required while the server runs is not the visitor's fault.
    s.sql("alter table vote add column old text not null")
    r = s.ask("POST", "/vote", {"item": "a", "voter": 1, "tag": ""})
    check("a mismatch with the database is logged", r[0] == 500 and "null value in column" in s.said(), (r[:2], s.said()))
    s.stop()

def clean_stop():
    s = Server(FEATURES, OP_THREADS=2)
    used, silent = s.connect(get("/who")), s.connect()
    used.recv(4096)
    lock = Holding(s.db, "lock table item")
    with concurrent.futures.ThreadPoolExecutor() as ex:
        saving = ex.submit(s.ask, "POST", "/items", js={"name": "last"}); until(lambda: waiting(s.db, "Lock"))
        start = time.time(); s.p.send_signal(signal.SIGTERM)
        check("idle connections close at once", used.recv(9) == silent.recv(9) == b"")
        def shut():
            # Linux resets the connection of whoever comes at the very moment when the door closes. The next one is refused.
            try: s.connect().close()
            except ConnectionResetError: return False
            except ConnectionRefusedError: return True
        check("nobody new gets in, while a request still runs", until(shut) and not saving.done())
        lock.done()
        try: status = saving.result()[0]
        except OSError as e: status = e
    check("a request that is running may finish", status == 200, status)
    code = s.p.wait(20)
    check("then the server stops", code == 0 and time.time() - start < 5, (code, time.time() - start))

def jobs():
    s = Server(FEATURES, OP_THREADS=1, OP_PROXIES=1); more = {"db": s.db, "OP_THREADS": 1, "OP_PROXIES": 1}
    def start(s, path, ip=1, **f): return s.ask("POST", f"/jobs/{path}", f, headers={"X-Forwarded-For": f"198.51.100.{ip}"})[0]
    def later(s, name, ip=1): return start(s, "later", ip, name=name, days=0)
    ran = lambda like: int(s.sql(f"select count(*) from ran where name like '{like}'"))
    rows = lambda what="count(*)", where="true": s.sql(f"select {what} from op_job where schedule is null and {where}")
    # Six jobs of one visitor, which all have to wait for someone else.
    busy = Holding(s.db, "insert into ran (name) select 'held ' || n from generate_series(1, 6) n"); began = time.time()
    for i in range(1, 7): later(s, f"held {i}")
    until(lambda: busy.waiting() == 3); later(s, "free", 2); free = until(lambda: ran("free") == 1); held = busy.waiting()
    check("jobs of one visitor leave a place for others", free and held == 3, (ran("free"), held, busy.who()))
    check("nobody else can take one that runs", s.sql("select count(*) from (select from op_job where schedule is null for update skip locked) x") == "3")
    # A visitor would hear after 10 seconds that the server is busy.
    until(lambda: time.time() - began > 11, 12)
    check("a job may wait for longer than a visitor", busy.waiting() == 3 and rows("count(*)", "tries = 1") == "3" and "did not work" not in s.said(), s.said()[-500:])
    s.sql(f"select pg_terminate_backend(pid) from pg_stat_activity where {busy.pid} = any(pg_blocking_pids(pid)) limit 1")
    check("one that loses its connection is tried again", until(lambda: s.said().count("did not work, and will run again in 1 minute") == 1) and until(lambda: busy.waiting() == 3) and rows() == "6", (rows(), s.said()[-500:]))
    start_of_end = time.time(); end = s.stop(); took = time.time() - start_of_end
    check("a server that stops does not wait forever for its jobs", end == 0 and 7 < took < 12 and "stops before 3 jobs are done" in s.said() and rows() == "6" and rows("string_agg(tries::text, '' order by tries)") == "001111", (end, took, rows(), rows("string_agg(tries::text, '')"), s.said()[-500:]))
    busy.done(); s.sql("delete from ran; update op_job set due = now() where schedule is null")
    # What another version of the program has left.
    s.sql("insert into op_job (name, input) values ('old', '{}'), ('old', '{}'), ('note', '{\"title\": \"x\"}'); update op_job set name = 'nightly every day at 04:00:00 in Europe/Paris', due = '2090-01-01' where schedule = 'nightly'; insert into op_job (name, input, schedule) values ('gone every 5 minutes', '{}', 'gone')")
    # And what nobody ran again after it did not work, of the program itself and of a person, from 31 days ago and from 29.
    s.sql("insert into op_job (name, input, starter, since, due, tries) select 'gave up', '{}', who, now() - days * interval '1 day', 'infinity', 10 from (values (null), ('x')) w(who), (values (31), (29)) d(days)")
    # And what was started, or tried, while the clock of the database was 400 days ahead. The last three have a time that can be right.
    s.sql("""insert into op_job (name, input, since, due, tries) select 'note', json_build_object('name', name), now() + since * interval '1 day', now() + due * interval '1 day', tries
        from (values ('ahead now', 400, 400, 0), ('ahead tried', 400, 400.5, 3), ('ahead taken', 0, 400, 1), ('right later', 0, 400, 0), ('right ahead', 400, 401, 0), ('right tried', 0, 0.5, 9)) v(name, since, due, tries)""")
    two = [Server(FEATURES, **more), Server(FEATURES, **more)]; said = lambda: "".join(t.said() for t in two)
    check("the next server does them, each once", until(lambda: ran("held %") == 6 and rows("count(*)", "name not in ('old', 'gave up') and coalesce(input->>'name', '') not like 'right %'") == "1"), (ran("held %"), rows(), said()[-900:]))
    check("what waits for a clock that was wrong runs at once, and what has its time keeps it", until(lambda: ran("ahead %") == 3) and ran("right %") == 0 and rows("string_agg(input->>'name' || ' ' || round(extract(epoch from due - now()) / 43200), ', ' order by input->>'name')", "input->>'name' like 'right %'") == "right ahead 802, right later 800, right tried 1" and "[note] 3 jobs would only have run much later" in said(), (ran("ahead %"), ran("right %"), rows("json_agg(op_job)", "input->>'name' like '%a%'"), said()[-900:]))
    s.sql("delete from op_job where input->>'name' like 'right %'")
    check("what another version started stays", rows("count(*)", "name = 'old'") == "2" and said().count("[note] 2 jobs wait that are called old,") == 2, said()[-900:])
    left = lambda: rows("coalesce(string_agg(coalesce(starter, 'nobody') || ' ' || round(extract(epoch from now() - since) / 86400), ', ' order by starter), '')", "name = 'gave up'")
    check("what gave up goes after 30 days, whoever started it", until(lambda: left() == "x 29, nobody 29"), left()); s.sql("delete from op_job where name = 'gave up'")
    check("or says why it does not work", until(lambda: "did not work, and will run again in 1 minute: another version of the program started it, with something else:" in said()), said()[-900:])
    plans = s.sql("select string_agg(name || ' ' || (due < now() + interval '32 days'), ', ' order by name) from op_job where schedule is not null")
    check("and its times do not count any more", plans == "each_day every 1440 minutes true, nightly every day at 03:30:00 in America/New_York true, report every month on day 28 at 06:15:30 in Asia/Tokyo true", plans)
    with concurrent.futures.ThreadPoolExecutor(8) as ex: codes = list(ex.map(lambda i: start(two[i % 2], "many", i, name=f"m{i}", n=25), range(8)))
    check("two servers share the work, and nothing happens twice", codes == [200] * 8 and until(lambda: ran("m%") == 400, 20) and until(lambda: rows("count(*)", "name = 'count_down'") == "0") and said().count("did not work") == 1, (ran("m%"), said()[-900:]))
    # A loop that would end a request.
    start(two[0], "think", name="long", seconds=7)
    check("a job may think for longer", until(lambda: ran("long") == 1, 12), said()[-500:])
    # Its connection breaks while it thinks, and somebody else is done with it before it notices.
    start(two[0], "think", name="gone", seconds=2); idle = "from pg_stat_activity where datname = current_database() and state = 'idle in transaction'"
    begun = until(lambda: s.sql(f"select count(*) {idle}") == "1"); s.sql(f"select pg_terminate_backend(pid) {idle}"); s.sql("delete from op_job where name = 'think'")
    check("a job that nobody runs again says so", begun and until(lambda: "did not work, but it is done, or someone else has taken it since: " in said()) and ran("gone") == 0 and said().count("did not work") == 2, said()[-500:])
    check("servers with jobs end in time", [t.stop() for t in two] == [0, 0] and "[later]" not in said(), said()[-500:])
    none = Server(FEATURES, **more, OP_JOBS=0); later(none, "for another"); time.sleep(0.5); left = ran("for another"), rows("count(*)", "name = 'note' and tries = 0"); one = Server(FEATURES, **more, OP_JOBS=1)
    check("a server can leave jobs to others", left == (0, "1") and "[note] OP_JOBS is 0" in none.said() and until(lambda: ran("for another") == 1), (left, none.said()[-500:], one.said()[-500:]))
    # A visitor has a hundred, and one place is enough for all of them.
    start(one, "many", name="n", n=50); check("one at a time is enough", until(lambda: ran("n %") == 100), ran("n %")); none.stop(); one.stop()
    # While a site moves, the new server leaves them to the old one, until it is told to begin.
    told = Server(FEATURES, **more, OP_JOBS_LATER=1); later(told, "when told"); time.sleep(0.5); left = ran("when told"); told.p.send_signal(signal.SIGUSR1)
    check("or begin with them when it is told to, without a restart", left == 0 and until(lambda: ran("when told") == 1) and told.said().count("Listening") == 1 and "got that signal, and begins" in told.said(), (left, ran("when told"), told.said()[-500:]))
    waits, none = Server(FEATURES, **more, OP_JOBS_LATER=1), Server(NOTES); none.p.send_signal(signal.SIGUSR1); time.sleep(0.2); began = time.time()
    check("one that is never told ends in time, and one without jobs does not mind", (told.stop(), waits.stop()) == (0, 0) and time.time() - began < 3 and "OP_JOBS_LATER is 1" in waits.said() and "got that signal" not in waits.said() and none.ask("GET", "/login")[0] == 200 and none.stop() == 0, (time.time() - began, waits.said()[-500:], none.said()[-500:]))

def turns():
    """One place for all jobs, as on a small server. However many someone starts, everyone else gets a turn."""
    off = Server(FEATURES, OP_THREADS=1, OP_PROXIES=1, OP_JOBS=0); more = {"db": off.db, "OP_THREADS": 1, "OP_PROXIES": 1}
    def start(name, ip, days=0): return off.ask("POST", "/jobs/later", {"name": name, "days": days}, headers={"X-Forwarded-For": f"198.51.100.{ip}"})[0]
    for n in range(1, 7): start(f"one {n}", 1)
    # What nobody has started is of the program itself.
    off.sql("insert into op_job (name, input) select 'note', json_build_object('name', 'own ' || n) from generate_series(1, 3) n")
    for name, ip in (("two 1", 2), ("three 1", 3), ("two 2", 2)): start(name, ip)
    one = Server(FEATURES, **more, OP_JOBS=1); ran = lambda: off.sql("select string_agg(name, ', ' order by id) from ran").split(", ")
    until(lambda: len(ran()) == 12); people = [n for n in ran() if not n.startswith("own")]
    check("everyone gets a turn", people == ["one 1", "two 1", "three 1", "one 2", "two 2", "one 3", "one 4", "one 5", "one 6"], ran())
    check("and so does the program itself", "own 3" in ran()[:7], ran()); one.stop()
    start("first", 1); off.sql("insert into op_job (name, input, starter) select name, input, starter from op_job, generate_series(1, 998) where input->>'name' = 'first'")
    codes = [start("the last one", 1), start("too much", 1), start("of someone else", 4)]
    check("a thousand that wait are enough for one person", codes == [200, 429, 200] and off.sql("select count(*) from op_job where input->>'name' = 'too much'") == "0" and off.said().count("[job] refused to start more") == 1, (codes, off.said()[-500:]))
    off.sql("update op_job set due = now() + interval '1 day'"); check("without those that are due later", start("after all", 1) == 200)
    # A moment that is named is a little later than the one at which the request began, and still due at once.
    def many(name, ip, days=0): return off.ask("POST", "/jobs/later/many", {"name": name, "n": 1500, "days": days}, headers={"X-Forwarded-For": f"198.51.100.{ip}"})[0]
    count = lambda name: off.sql(f"select count(*) from op_job where input->>'name' like '{name} %'")
    codes = [many("at once", 5), many("a week on", 6, 7), start("now", 6)]
    check("also when one request starts them all for a moment that it names", codes == [429, 429, 200] and [count("at once"), count("a week on")] == ["0", "0"], (codes, count("at once"), count("a week on")))
    # Each for a moment before all the others, so that none of those counts for it. What gave up does not wait any more.
    start("earlier", 7, 9); off.sql("insert into op_job (name, input, starter, due) select j.name, '{}', j.starter, v.due from op_job j, (select 'infinity'::timestamptz due from generate_series(1, 50) union all select now() + interval '8 days' from generate_series(1, 9998)) v where j.input->>'name' = 'earlier'")
    codes = [start("the last earlier one", 7, 7), start("one more", 7, 6), start("due now", 7), start("someone else", 8, 6)]
    check("ten thousand are enough, whenever they are due, and do not stop what is due now", codes == [200, 429, 200, 200] and off.sql("select count(*) from op_job where input->>'name' = 'one more'") == "0", codes)
    off.sql("truncate op_job"); off.sql("insert into op_job (name, input, schedule, due) values ('each_day every 1440 minutes', '{}', 'each_day', '2090-01-01')")
    new = Server(FEATURES, **more); plan = lambda: off.sql("select due < now() + interval '25 hours' from op_job where schedule = 'each_day'")
    check("a time that cannot be right is put right", until(lambda: plan() == "t") and "[note] The job each_day would only have run again in 23" in new.said(), (plan(), new.said()[-500:])); new.stop(); off.stop()

def broken_thread():
    """The system says no to one of the threads, while it waits for visitors. It cannot go on after that."""
    with open("/tmp/broken.c", "w") as f: f.write(r"""
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <stdlib.h>
#include <sys/epoll.h>
#include <unistd.h>
int epoll_wait(int fd, struct epoll_event *events, int most, int ms) {
  int (*real)(int, struct epoll_event *, int, int) = dlsym(RTLD_NEXT, "epoll_wait");
  int found = real(fd, events, most, ms);
  if (gettid() == getpid() || unlink(getenv("BREAK"))) return found;
  errno = EBADF;
  return -1;
}""")
    subprocess.run(["cc", "-shared", "-fPIC", "-o", "/tmp/broken.so", "/tmp/broken.c"], check=True)
    s = Server(FEATURES, OP_THREADS=3, LD_PRELOAD="/tmp/broken.so", BREAK="/tmp/break"); s.lost = True
    before = s.ask("GET", "/who")[0]
    open("/tmp/break", "w").close()
    try: s.ask("GET", "/who", timeout=5)
    except OSError: pass
    ended = until(lambda: s.p.poll() is not None)
    check("a server that lost a thread ends, so that it is started again", before == 200 and ended and s.p.returncode == 1 and "so it has stopped" in s.said(), (before, s.p.returncode, s.said()[-900:]))
    if not ended: s.p.kill()

def waiting_at_the_stop():
    s = Server(FEATURES, OP_THREADS=1)
    def spent(): return sum(map(int, open(f"/proc/{s.p.pid}/stat").read().rsplit(")", 1)[1].split()[11:13]))
    def answer(c):
        c.settimeout(30)
        try: return c.recv(4096)[9:12]
        except OSError as e: return e
    used = s.connect(get("/who")); used.recv(4096)
    before = spent(); long = s.connect(get("/scan?n=99999999"))
    until(lambda: spent() - before > 20)  # the only thread is at work on it now, for 5 seconds
    new = s.connect(get("/who")); used.sendall(get("/who"))
    s.p.send_signal(signal.SIGTERM)
    seen = [answer(long), answer(new), answer(used)]
    check("requests that had arrived when it was told to stop get an answer", seen == [b"500", b"200", b"200"], seen)
    check("and then it stops", s.p.wait(20) == 0)

def silent_database():
    new_database("silent")
    def between(word):
        """Someone between a program and its database. When the program says this word, nobody gets to hear anything any more, also not who connects then."""
        door, still = socket.socket(), threading.Event(); door.bind(("127.0.0.1", 0)); door.listen()
        def pair(c, d):
            while not still.is_set():
                for one in ready(0.1, c, d):
                    data = one.recv(65536)
                    if not data: c.close(); d.close(); return
                    if one is c and word in data: still.set(); break
                    (d if one is c else c).sendall(data)
            kept.append((c, d))
        def let_in():
            while True:
                c = door.accept()[0]
                if still.is_set(): kept.append(c)
                else: threading.Thread(target=pair, args=(c, socket.create_connection(PG.split(":"))), daemon=True).start()
        threading.Thread(target=let_in, daemon=True).start()
        return door.getsockname()[1], still
    def run(command, port):
        env, start = {**os.environ, "DATABASE_URL": f"postgres://postgres:test@127.0.0.1:{port}/silent"}, time.time()
        try: r = subprocess.run([FEATURES, command], env=env, capture_output=True, text=True, timeout=60); return r.returncode, r.stderr, time.time() - start
        except subprocess.TimeoutExpired: return None, "it still waits", 60
    kept = []; mute = socket.socket(); mute.bind(("127.0.0.1", 0)); mute.listen()
    subprocess.run([FEATURES, "migrate"], env={**os.environ, "DATABASE_URL": f"postgres://postgres:test@{PG}/silent"}, check=True, stdout=subprocess.DEVNULL)
    with concurrent.futures.ThreadPoolExecutor() as ex:
        # One that takes a connection and then says nothing, and one that goes silent in the middle of the work.
        first = [ex.submit(run, command, mute.getsockname()[1]) for command in ("serve", "migrate")]
        later = [ex.submit(run, "serve", between(b"pg_attribute")[0]), ex.submit(run, "migrate", between(b"pg_try_advisory_lock")[0])]
        first, later = [r.result() for r in first], [r.result() for r in later]
    check("nobody waits forever for a database that says nothing", all(code == 1 and "did not answer within" in said for code, said, _ in first), first)
    port, still = between(b"SET tries = least"); s = Server(FEATURES, db="silent", OP_THREADS=1, DATABASE_URL=f"postgres://postgres:test@127.0.0.1:{port}/silent"); until(still.is_set); start = time.time()
    try: end = s.stop()
    except subprocess.TimeoutExpired: s.p.kill(); end = "it still waits"
    check("a server can stop although the database never says which job is next", still.is_set() and end == 0 and time.time() - start < 12, (end, time.time() - start, s.said()[-500:]))
    check("also not when it goes silent later", all(code == 1 and "the database stopped answering" in said and 25 < took < 50 for code, said, took in later) and "run `migrate` again" in later[1][1], later)

def database_trouble():
    # A wait for what someone else holds, which the database ends. Someone there does that, and no short
    # limit for every statement: on a busy computer, what the server asks at its start can take longer.
    s = Server(FEATURES, OP_THREADS=1); lock = someone(s.db, "lock table item", 8)
    with concurrent.futures.ThreadPoolExecutor() as ex:
        late = ex.submit(s.ask, "POST", "/items", js={"name": "late"}); until(lambda: waiting(s.db, "Lock"))
        s.sql("select pg_cancel_backend(pid) from pg_stat_activity where datname = current_database() and wait_event_type = 'Lock'")
        r = late.result()
    lock.kill()
    check("a wait that the database ends is busy, not broken", r[0] == 503 and "57014" in s.said(), (r[:2], s.said()))
    s.stop()
    # Someone between the server and its database, who can lose the answer to a commit.
    door, lose = socket.socket(), []; door.bind(("127.0.0.1", 0)); door.listen()
    def commits(data): return b"COMMIT" in data.replace(b"READ COMMITTED", b"")
    def pair(c, d):
        try:
            while True:
                for one in ready(60, c, d):
                    data = one.recv(65536)
                    if not data: return
                    if one is c and lose == ["commit"] and commits(data): time.sleep(40); return  # it never gets there, and nobody says so
                    (d if one is c else c).sendall(data)
                    if one is c and lose and commits(data):
                        d.recv(65536)  # the database has saved it and says so, but nobody hears that
                        if lose == ["pool"]:  # or a pool of connections in between only says that it has lost the database
                            said = b"SFATAL\0VFATAL\0C08P01\0Mserver conn crashed?\0\0"; c.sendall(b"E" + (len(said) + 4).to_bytes(4, "big") + said); return
                        if lose == ["crash"]: psql("postgres", "select pg_stat_reset_shared('bgwriter')")  # all that is left to see of one afterwards
                        if lose == ["everything"]: lose.append("since")
                        return
        except OSError: pass
        finally: c.close(); d.close()
    def between():
        kept = []
        while True:
            c = door.accept()[0]
            if "since" in lose: kept.append(c)
            else: threading.Thread(target=pair, args=(c, socket.create_connection(PG.split(":"))), daemon=True).start()
    threading.Thread(target=between, daemon=True).start()
    s = Server(FEATURES, OP_THREADS=1); s.stop()
    s.env["DATABASE_URL"] = f"postgres://postgres:test@127.0.0.1:{door.getsockname()[1]}/{s.db}"
    s.p = subprocess.Popen([FEATURES, "serve"], env=s.env, stdout=open(s.log, "w"), stderr=subprocess.STDOUT)
    until(lambda: "Listening" in s.said())
    def save(name, how=None):
        """The answer, how often it is saved, and what the log says about it."""
        lose[:] = [how] * bool(how); before = len(s.said()); r = s.ask("POST", "/items", js={"name": name}, headers={"Accept": "application/json"}); lose.clear()
        return r[0], r[1], s.sql(f"select count(*) from item where name = '{name}'"), s.said()[before:]
    r = save("kept", "answer")
    check("when the answer to a commit is lost, the database is asked again", r[0] == 200 and "kept" in r[1] and r[2] == "1" and "it says that this is saved" in r[3], r)
    r = save("pooled", "pool")
    check("also when a pool in between only knows that the database is gone", r[0] == 200 and r[2] == "1" and "it says that this is saved" in r[3], r)
    check("and the next one can save", save("next")[0] == 200, s.said())
    r = save("never", "commit")
    check("a commit that never gets there is not waited for forever, and nothing of it is saved", r[0] == 503 and r[2] == "0" and "no answer within 15 seconds" in r[3] and "nothing of this is saved" in r[3], r)
    check("and the database has given up on it too", s.sql("select count(*) from pg_stat_activity where datname = current_database() and state = 'idle in transaction'") == "0")
    for how, why in [("crash", "after a crash, the number of a commit can be of someone else"), ("everything", "a database that does not answer again")]:
        r = save(how, how)
        check(f"{why}: then nobody is told that it failed, or that it worked", r[0] == 500 and "does not know whether this was saved" in r[1] and r[2] == "1" and "it does not say whether this is saved" in r[3] and "nobody knows whether this is saved" in r[3], r)
    # Whoever only waits for an answer hears nothing when the computer of the database is gone. So the system has to ask.
    def leads(f):
        """What something open leads to. The server can have closed it just now."""
        try: return os.readlink(f"/proc/{s.p.pid}/fd/{f}")
        except FileNotFoundError: return ""
    def timers():
        ours = {leads(f) for f in os.listdir(f"/proc/{s.p.pid}/fd")}
        lines = [l.split() for l in open("/proc/net/tcp").read().splitlines()[1:]]
        return [(int(when, 16) / 100, kind) for l in lines if f"socket:[{l[9]}]" in ours and l[2].endswith(f":{door.getsockname()[1]:04X}") for kind, when in [l[5].split(":")]]
    # One that says something just now has another timer, so this looks until none does. One that nobody asks about has none, forever.
    idle = lambda: (seen := timers()) and all(kind == "02" and wait <= 30 for wait, kind in seen)
    check("a line to the database that has nothing to say is asked about soon", until(idle), timers())
    s.stop()

def nobody_there():
    s = Server(FEATURES, OP_THREADS=2, OP_READERS=2, OP_WRITERS=2)
    def open_now(): return int(psql("postgres", f"select count(*) from pg_stat_activity where datname = '{s.db}'"))
    def visit(n): return s.ask("POST", "/items", js={"name": f"visit{n}"})[0], s.ask("GET", "/items/all")[0]
    with concurrent.futures.ThreadPoolExecutor() as ex: seen = set(ex.map(visit, range(40)))
    # Its three jobs that run by themselves would need one too.
    later = until(lambda: s.sql("update op_job set due = now() + interval '50 minutes' returning 1") == "1\n1\n1")
    busy = open_now(); quiet = until(lambda: open_now() == 0, 100); again = visit(40)
    check("a site that nobody visits keeps no connections to the database", later and busy > 4 and quiet and seen == {(200, 200)} and again == (200, 200) and open_now() > 0, (later, busy, quiet, seen, again, open_now()))
    s.stop()

def few_database_connections():
    new_database("few"); psql("postgres", "drop role if exists few"); psql("postgres", "create role few login password 'few' connection limit 14"); psql("postgres", "alter database few owner to few")
    subprocess.run([FEATURES, "migrate"], env={**os.environ, "DATABASE_URL": f"postgres://few:few@{PG}/few"}, check=True, stdout=subprocess.DEVNULL)
    def rush(versions, **env):
        all = [Server(FEATURES, user="few:few", db="few", **env) for _ in range(versions)]
        def one(i): return all[i // 4 % versions].ask(*[("GET", "/items/all"), ("POST", "/bump/1", {}), ("GET", "/items/all"), ("POST", "/jobs/later", {"name": f"{versions} {i}", "days": 0})][i % 4])[0]
        with concurrent.futures.ThreadPoolExecutor(48) as ex: seen = list(ex.map(one, range(400)))
        done = until(lambda: psql("few", "select count(*) from op_job where schedule is null") == "0", 20)
        # Whatever did not work is tried again in a minute, and not given up.
        soon = psql("few", "select count(*) from op_job where schedule is null and (due > now() + interval '2 minutes' or tries > 2)") == "0"
        for s in all: s.stop()
        return {x: seen.count(x) for x in set(seen)}, (done, soon), "".join(s.said() for s in all)
    seen, done, said = rush(2)
    check("during an update, both versions have enough connections, also for jobs", set(seen) == {200} and done[0] and said.count("with 2 threads") == 2 and "[later]" not in said and "did not work" not in said, (seen, done, said))
    # One that was just closed still counts for a moment, and here others hold all of them.
    # Those of the servers from before count too, so they have to be gone first.
    gone = until(lambda: psql("postgres", "select count(*) from pg_stat_activity where usename = 'few'") == "0")
    held = [subprocess.Popen(["psql", "-qc", "select pg_sleep(60)", f"postgres://few:few@{PG}/few"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL) for _ in range(14)]
    full = until(lambda: psql("postgres", "select count(*) from pg_stat_activity where usename = 'few' and state = 'active'") == "14", 5)
    threading.Timer(1.5, psql, ("postgres", "select pg_terminate_backend(pid) from pg_stat_activity where usename = 'few' and query like '%pg_sleep(60)%'")).start()
    s = Server(FEATURES, user="few:few", db="few"); seen = s.ask("GET", "/items/all")[0]; s.stop(); [h.wait(9) for h in held]
    check("a program waits a moment for a connection that is not free yet", gone and full and seen == 200 and "53300" not in s.said(), (gone, full, seen, s.said()))
    seen, done, said = rush(1, OP_THREADS=9)
    check("too few connections is busy, not broken", 200 in seen and set(seen) <= {200, 503} and done[1] and "database allows 14" in said, (seen, done, said))

def silent_visitors():
    s = Server(FEATURES, run="ulimit -Sn 256; exec", OP_THREADS=2)
    crowd = [s.connect() for _ in range(1000)]
    start = time.time(); seen = [s.ask("GET", "/items/all", timeout=5)[0] for _ in range(5)]
    check("silent connections do not keep others out", seen == [200] * 5 and time.time() - start < 2, (seen, time.time() - start, s.said()))
    for c in crowd: c.close()
    s.stop()
    r = subprocess.run(["bash", "-c", f"ulimit -n 64; {FEATURES} serve"], env={**os.environ, "DATABASE_URL": f"postgres://postgres:test@{PG}/{s.db}", "OP_THREADS": "2"}, capture_output=True, text=True, timeout=10)
    check("too few files is said at the start", r.returncode == 1 and "ulimit" in r.stderr, r)

def proxies():
    s, unaware = Server(NOTES, OP_THREADS=1, OP_PROXIES=1), Server(NOTES, OP_THREADS=1)
    # True for a try that got as far as the password, and else the status: another page without that word is no refusal.
    def tries(server, *callers): return [status != 429 and "wrong" in text or status for status, text, _ in (server.ask("POST", "/login", {"email": "a@example.com", "password": "x"}, headers={"X-Forwarded-For": c}) for c in callers)]
    check("visitors behind a proxy count one by one", (seen := tries(s, *["198.51.100.1"] * 11, "198.51.100.2")) == [True] * 10 + [429, True], seen)
    check("what a visitor adds does not count", (seen := tries(s, "198.51.100.3, 198.51.100.1", "8.8.8.8,198.51.100.1:80")) == [429] * 2, seen)
    check("one network counts as one visitor", (seen := tries(s, *(f"2001:db8:0:1::{i}" for i in range(11)), "2001:db8:0:2::1")) == [True] * 10 + [429, True], seen)
    check("nobody can hide behind a made-up proxy", (seen := tries(unaware, *(f"198.51.100.{i}" for i in range(11)))) == [True] * 10 + [429], seen)
    check("a proxy we do not know of is mentioned once", unaware.said().count("OP_PROXIES") == 1, unaware.said())
    s.stop(); unaware.stop()

def limited_routes():
    s = Server(FEATURES, OP_THREADS=2, OP_PROXIES=1)
    def ask(path, ip, cookie=None): return s.ask("POST", path, {}, cookie, headers={"X-Forwarded-For": f"198.51.100.{ip}"})
    seen = [ask("/knock", 1)[0] for _ in range(5)] + [ask("/knock", 2)[0], ask("/knock/day", 1)[0]]
    check("a route with a limit answers each visitor so often, and counts for itself", seen == [200] * 3 + [429] * 2 + [200] * 2, seen)
    r = ask("/knock", 1); check("and says when to try again", "Try again in an hour." in r[1] and r[2].getheader("retry-after") == "3600", (r[1], r[2].getheaders()))
    ann, bob = (token(s.ask("POST", "/register", {"email": f"{n}@example.com", "password": "correct horse"})[2]) for n in ("ann", "bob"))
    seen = [ask("/knock/in", ip, ann)[0] for ip in (3, 4, 5)] + [ask("/knock/in", 3, bob)[0]] + [ask("/knock/in", 6)[0] for _ in range(3)]
    check("who is signed in counts as an account, wherever they are, and others do not count at all", seen == [200, 200, 429, 200, 401, 401, 401], seen)
    def seen_by(ip, cookie=None, **more): return s.ask("GET", "/knock/seen", cookie=cookie, headers={"X-Forwarded-For": f"198.51.100.{ip}", **{k.replace("_", "-"): v for k, v in more.items()}})
    seen = [seen_by(7)[0], seen_by(7, ann)[0], seen_by(7, bob)[0], seen_by(7, ann)[0], seen_by(8, ann)[0]]
    check("where nobody has to be signed in, more accounts do not get more", seen == [200, 200, 429, 429, 200], seen)
    image = {"Sec_Fetch_Site": "cross-site", "Sec_Fetch_Mode": "no-cors", "Sec_Fetch_Dest": "image"}
    seen = [seen_by(9, **image)[0] for _ in range(4)] + [seen_by(9)[0]] + [seen_by(9, Sec_Fetch_Site="cross-site", Sec_Fetch_Mode="navigate", Sec_Fetch_Dest="document")[0], seen_by(9)[0]]
    check("another site cannot use up what a visitor may, and a link from there counts", seen == [200, 200, 429, 429, 200, 200, 429], seen)
    s.stop()

def socket_from_systemd():
    # What systemd does: it opens a socket, and wants to hear when the program is ready.
    door, told = socket.socket(socket.AF_UNIX), socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
    door.bind("/tmp/door"); door.listen(); told.bind("/tmp/told"); told.settimeout(9)
    def visit(who, method="GET", form=None, wait=20):
        c = http.client.HTTPConnection("x"); c.sock = socket.socket(socket.AF_UNIX); c.sock.settimeout(wait); c.sock.connect("/tmp/door")
        c.request(method, "/login", form, {"X-Forwarded-For": who, "Content-Type": "application/x-www-form-urlencoded"}); return c.getresponse().read().decode()
    login = lambda who: "wrong" in visit(who, "POST", "email=a%40example.com&password=x")
    ours = dict(stdin=door, NOTIFY_SOCKET="/tmp/told", OP_PROXIES=1, OP_THREADS=2); s = Server(NOTES, **ours)
    check("a socket from systemd", told.recv(99) == b"READY=1" and "Listening on /tmp/door with 2 threads" in s.said(), s.said())
    check("its visitors count one by one too", [login(who) for who in ["198.51.100.1"] * 11 + ["198.51.100.2"]] == [True] * 10 + [False, True])
    try: s.connect(); check("there is no port then", False)
    except ConnectionRefusedError: check("there is no port then", True)
    s.p.kill(); s.p.wait()
    with concurrent.futures.ThreadPoolExecutor() as ex:
        crowd = [ex.submit(visit, "198.51.100.3") for _ in range(20)]; again = Server(NOTES, db=s.db, **ours)
        check("visitors wait while it starts again", all("<form" in c.result() for c in crowd), again.said())
    # To stop a program, systemd starts a command that gets the same socket. For that it changes the socket, also for
    # the program: whoever looks there for the next visitor now waits until one comes. A whole thread did.
    fcntl.fcntl(door, fcntl.F_SETFL, fcntl.fcntl(door, fcntl.F_GETFL) & ~os.O_NONBLOCK)
    try: seen = "<form" in visit("198.51.100.4", wait=5)
    except OSError as e: seen = repr(e)
    began = time.time(); again.p.terminate()
    try: end = again.p.wait(5)
    except subprocess.TimeoutExpired: end = "it does not end"; again.p.kill()
    check("while systemd stops it, everybody still gets an answer, and it ends in time", seen is True and end == 0 and time.time() - began < 3, (seen, end, time.time() - began))

def sign_up_flood():
    s = Server(NOTES, run=on(0, 1), OP_THREADS=2)
    me = token(s.ask("POST", "/register", JOIN)[2])
    # A busy computer can be slow once. A server that lets people wait is slow each time.
    for go in range(3):
        end, there = time.time() + 6, int(s.sql('select count(*) from "user"'))
        with concurrent.futures.ThreadPoolExecutor() as ex:
            crowd = ex.submit(asyncio.run, flood(s, 60, end, lambda i, n: post("/register", name="x", email=f"{go}.{i}.{n}@example.com", password="correct horse")))
            # Until the crowd is there: more have signed up than the server hashes at once.
            until(lambda: int(s.sql('select count(*) from "user"') or 0) > there + 9); seen = []
            while time.time() < end - 0.5: seen.append(s.ask("POST", "/notes", {"title": "t", "body": "b", "color": "Plain"}, me)[0])
            crowd = crowd.result()
        # On a busy computer, the time can also be over before the crowd is there, and then nothing was asked.
        if set(seen) - {303} or len(seen) > 8: break
    # In line behind everyone who signs up, 2 or 3 would fit in this time. Usually it is over a thousand.
    check("people can save while many sign up", set(seen) == {303} and len(seen) > 8, (len(seen), set(seen)))
    check("signing up works in a crowd", crowd.count("303") > 60 and set(crowd) == {"303"}, {x: crowd.count(x) for x in set(crowd)})
    s.stop()

def hashing_while_saving():
    # On a small server, without settings of its own.
    s = Server(FEATURES, run=on(0, 3), OP_PROXIES=1)
    def join(i): return s.ask("POST", "/register/vote", {"voter": i, "email": f"{i}@example.com", "password": "correct horse"}, headers={"X-Forwarded-For": f"198.51.100.{i}"})[0]
    with concurrent.futures.ThreadPoolExecutor(24) as ex: seen = list(ex.map(join, range(24)))
    check("many can hash a password in the middle of saving", seen == [200] * 24, seen)
    s.stop()

def sign_in_flood():
    s = Server(NOTES, run=on(2, 3), OP_THREADS=2)
    s.ask("POST", "/register", JOIN)
    mine = {k: JOIN[k] for k in ("email", "password")}
    end, others = time.time() + 6, []
    with concurrent.futures.ThreadPoolExecutor() as ex:
        crowd = ex.submit(asyncio.run, flood(s, 300, end, lambda i, n: post("/login", email=f"{i}.{n}@example.com", password="x"), others))
        # Until the crowd is there: the line is full, and the first ones are sent away.
        until(lambda: "[busy]" in s.said())
        for _ in range(20): s.connect(post("/login", **mine)).close()
        # How many others got their password looked at while one waited. How long that takes says more about this computer than about the line.
        seen, behind = [], []
        while time.time() < end - 0.5:
            before = len(others); seen.append(s.ask("POST", "/login", {**mine, "email": "other@example.com"})[0])
            behind.append(sum(x != "503" for x in others[before:]))
        crowd = crowd.result()
    check("a crowd at the sign-in is told at once", seen and max(behind) < 150 and set(seen) <= {400, 429, 503} and set(crowd) == {"400", "503"}, (seen, behind, {x: crowd.count(x) for x in set(crowd)}))
    check("tries that never ran do not count", s.ask("POST", "/login", mine)[0] == 303)
    s.stop()

def migrating():
    s = Server(FEATURES, OP_THREADS=1)
    def migrate():
        start = time.time(); r = subprocess.run([FEATURES, "migrate"], env=s.env, capture_output=True, text=True, timeout=20)
        return r.returncode, r.stdout + r.stderr, time.time() - start
    # Someone who reads in one long transaction, like a backup.
    # It would give up before they are done.
    other = Holding(s.db, "select from item"); code, said, took = migrate(); other.done()
    check("migrating waits for no table that is up to date", code == 0, (code, said, took))
    s.sql("alter table pair_x drop column y"); other = Holding(s.db, "select from pair_x"); code, said, took = migrate()
    check("migrating does not wait long for a table", code == 1 and "kept a table busy" in said and took < 7, (code, said, took))
    other.done(); code, said, took = migrate(); check("and can be repeated", code == 0, (code, said, took))
    # A rule that takes a while to check, because every row has a long list. The database's
    # own clean-up is off for the table: it would hold it for a moment, whenever it likes.
    s.sql('alter table "order" set (autovacuum_enabled = off)')
    s.sql("do $$ begin execute (select 'alter table \"order\" drop constraint ' || conname from pg_constraint where conname like 'op_ck%order_lines'); end $$")
    s.sql("""insert into "order" (code, lines) select 'c' || n, l from generate_series(1, 6000) n, (select jsonb_agg('{"sku": "a", "amount": 1, "price": 1.5, "gift": true, "colors": ["Red"]}'::jsonb) l from generate_series(1, 50)) x""")
    # How long someone stood behind it, as the database saw it. How long an answer took
    # says little: this computer is busy with the other checks, and then all of it is slow.
    behind = "select coalesce(max(extract(epoch from clock_timestamp() - waitstart)), 0) from pg_locks where not granted and database = (select oid from pg_database where datname = current_database())"
    line, seen = {"sku": "a", "amount": 1, "price": 1, "gift": True, "colors": []}, []
    with concurrent.futures.ThreadPoolExecutor() as ex:
        busy = ex.submit(migrate)
        def watch():
            waits = []
            while not busy.done(): waits += [float(w) for w in [s.sql(behind)] if w]
            return waits
        watching = ex.submit(watch)
        while not busy.done(): seen.append(s.ask("POST", "/orders", js={"code": f"n{len(seen)}", "lines": [line], "tags": []})[0])
        (code, said, took), waits = busy.result(), watching.result()
    check("everyone can go on while a new rule is compared with all rows", code == 0 and took > .2 and len(waits) > 0 and max(waits) < took / 3 and set(seen) == {200}, (code, said, took, len(waits), max(waits, default=None), len(seen)))
    s.sql("update \"order\" set code = 'long' where code = 'c1'; alter table \"order\" drop constraint " + s.sql("select conname from pg_constraint where conname like 'op_ck%order_code'") + "; update \"order\" set code = repeat('x', 21) where code = 'long'")
    LONG = "select id from \"order\" where char_length(code) > 20"
    before = s.sql("select string_agg(oid::text, ',' order by oid) from pg_constraint"); code, said, took = migrate()
    check("a row that breaks a new rule stops all of it", code == 1 and f"order.code is violated by some row, like the one with the id {s.sql(LONG)}. Nothing was changed" in said and s.sql("select string_agg(oid::text, ',' order by oid) from pg_constraint") == before, (code, said))
    s.stop()

def odd_texts():
    s = Server(FEATURES, OP_THREADS=8, OP_MEMORY_MB=200)
    def search(text):
        with concurrent.futures.ThreadPoolExecutor(32) as ex: seen = set(ex.map(lambda n: s.ask("POST", "/found", {"text": text(n)})[0], range(128)))
        return seen, s.peak()
    plain, before = search(lambda n: "hello world " * 4800)
    odd, after = search(lambda n: "".join(random.Random(n).choices("01ab ", k=57_600)))
    check("what patterns remember of odd texts does not fill the memory", plain == odd == {200} and after - before < 10, (plain, odd, before, after))
    s.stop()

def own_address():
    s = Server(FEATURES, OP_THREADS=1)
    feed = lambda **h: s.ask("GET", "/feed.xml?text=a", headers=h)[1]
    check("without OP_URL, the server says so", "OP_URL is not set" in s.said() and f"<link>http://127.0.0.1:{s.port}/files/a/x</link>" in feed(), (s.said(), feed()))
    status, text, _ = s.ask("GET", "/feed.xml?text=a", headers={"Host": "evil.example", "X-Forwarded-Host": "evil.example", "Forwarded": "host=evil.example"})
    check("a request cannot choose the address of the site", status == 200 and text == feed() and "evil" not in text, (status, text))
    s.stop()
    starts = {u: subprocess.run([FEATURES, "serve"], env={**s.env, "OP_URL": u}, capture_output=True, text=True, timeout=10) for u in ("example.com", "https://example.com/blog", "https://a.b\"><script>", "")}
    check("an OP_URL that is no address is refused", all(r.returncode == 1 and "OP_URL must be" in r.stderr for r in starts.values()), starts)

def many_visits():
    s = Server(FEATURES, OP_THREADS=2)
    for n in range(501):
        for agent in ("Mozilla/5.0 (iPhone) Mobile/15E148", "Mozilla/5.0 (iPad; tablet)", "Mozilla/5.0 (X11; Linux x86_64) Chrome/159.0"):
            s.ask("GET", "/cages/1", headers={"User-Agent": agent, "Referer": f"https://s{n}.example/"})
    s.stop(); seen = s.sql("select count(*), sum(count), count(*) filter (where site = 'others') from opened")
    check("more numbers than go to the database at once are all saved", seen == "1503|1503|3", seen)

def visits():
    s = Server(FEATURES, OP_THREADS=2)
    phone, desk = "Mozilla/5.0 (iPhone; CPU iPhone OS 20_0 like Mac OS X) Mobile/15E148", "Mozilla/5.0 (X11; Linux x86_64) Chrome/159.0"
    for agent, path, more in [(phone, "/cages/1", {"Referer": "https://www.search.example/?q=ann@example.com"}), (phone, "/cages/2?x=1", {"Referer": "https://search.example/"}), (desk, "/cages/2", {}),
                              (desk, "/cages/99", {}), (desk, "/who", {}), ("curl/8", "/cages/1", {}), (desk, "/cages/1", {"Sec-Purpose": "prefetch;prerender"}), (desk + " Somebot", "/cages/1", {})]:
        s.ask("GET", path, headers={"User-Agent": agent, **more})
    s.ask("POST", "/cages", {"paid": "x"}, headers={"User-Agent": desk})
    code = s.stop(); seen = s.sql("select page, site, device, count, day = (now() at time zone 'UTC')::date from opened order by device")
    check("visits are saved when the server stops, without anything about the visitor", code == 0 and seen == "/cages/{id}||computer|1|t\n/cages/{id}|search.example|phone|2|t", (code, seen))
    again = Server(FEATURES, db=s.db, OP_THREADS=1); again.ask("GET", "/cages/3", headers={"User-Agent": desk}); again.stop()
    check("and the next one goes on counting", again.sql("select sum(count) from opened") == "4", again.sql("select * from opened"))
    # A page that the server keeps, and that a browser has already.
    kept = Server(FEATURES, db=s.db, OP_THREADS=1); kim = token(kept.ask("POST", "/register", {"email": "kim@example.com", "password": "correct horse"})[2])
    path = "/stories/" + kept.ask("POST", "/stories", {"title": "first"}, kim)[1]; kept.ask("POST", path, {"title": "open", "open": "on"}, kim)
    tag = until(lambda: kept.ask("GET", path)[2].getheader("etag"))
    same = [kept.ask("GET", path, headers={"User-Agent": desk, **({"If-None-Match": tag} if n else {})})[0] for n in range(4)]; kept.stop()
    check("whoever has a kept page already is counted too", same == [200] + [304] * 3 and kept.sql("select count from opened where page = '/stories/{id}'") == "4", (tag, same, kept.sql("select * from opened")))

def guests():
    s = Server(FEATURES, OP_THREADS=1)
    def start(command="check", **env): return subprocess.run([FEATURES, command], env={**s.env, "OP_URL": "https://shop.example", **env}, capture_output=True, text=True, timeout=10)
    seen = {g: start(OP_GUESTS=g) for g in ("", "https://shop.example", "http://cages.example", "guests.example", "https://a.example/x", "https://a.example; script-src *")}
    check("scripts of others that need one get an address of their own, or the site does not start", all(r.returncode == 1 and "OP_GUESTS" in r.stderr for r in seen.values()) and start().returncode == 0, seen)
    s.stop()

def server_settings():
    given = {"APP_MOTTO": "Caf\u00e9 <b>", "APP_OWNER": " Bo@X.nl ", "APP_HELPER": "h@x.nl", "APP_BANNER": "hi", "APP_ROWS": "9", "APP_RATE": "2", "APP_FEE": "9.9", "APP_OPEN": "no", "APP_SINCE": "2024-02-29", "APP_NOON": "13:30", "APP_HOME": "Asia/Calcutta", "APP_SPEAKS": "pt-BR", "APP_MOOD": "Quiet"}
    key = f"/tmp/link-key-{os.getpid()}"
    with open(key, "w") as f: f.write(os.environ["APP_LINK_KEY"] + "\n")
    s = Server(FEATURES, OP_THREADS=1, **given, APP_LINK_KEY="", APP_LINK_KEY_FILE=key, APP_MOTO="x")
    seen = s.ask("GET", "/settings")[1]
    check("the server decides about settings", seen == '{"motto":"Caf\u00e9 \\u003cb\\u003e","owner":"bo@x.nl","helper":"h@x.nl","banner":"hi","rows":9,"rate":2,"fee":"9.90","open":false,"since":"2024-02-29","noon":"13:30","home":"Asia/Kolkata","speaks":"pt","mood":"Quiet"}', seen)
    ticket = s.ask("GET", "/tickets/a/2026-05-01")[1]
    other = Server(FEATURES, db=s.db, OP_THREADS=1, APP_LINK_KEY="another key of this length")
    enter = lambda on: on.ask("GET", f"/enter/a/2026-05-01?sig={ticket}")[0]
    check("a signature belongs to its key, which can be in a file", (enter(s), enter(other)) == (200, 403), (enter(s), enter(other)))
    check("a setting that does not exist is mentioned", "APP_MOTO is set, but" in s.said() and s.said().count("is set, but") == 1, s.said())
    s.stop(); other.stop()
    def start(**env): return subprocess.run([FEATURES, "serve"], env={**s.env, **env}, capture_output=True, text=True, timeout=10)
    bad = {"APP_MOTTO": "\u00e9", "APP_OWNER": "bo.x.nl", "APP_HELPER": "a@b@c.nl", "APP_BANNER": "b" * 41, "APP_ROWS": "10", "APP_RATE": "inf", "APP_FEE": "1.005", "APP_OPEN": "perhaps", "APP_SINCE": "2026-02-30", "APP_NOON": "noon", "APP_HOME": "Moon", "APP_SPEAKS": "elvish", "APP_MOOD": "quiet", "APP_LINK_KEY_FILE": "/nowhere", "APP_JOB_KEY": "hunter2 " * 11}
    r = start(**bad)
    check("everything that is wrong is said at once", r.returncode == 1 and [l.split()[0] for l in r.stderr.splitlines()[-15:]] == list(bad), r.stderr)
    check("but never what the values are", not any(v in r.stdout + r.stderr for v in ("bo.x", "a@b", "bbb", "perhaps", "02-30", "Moon", "elvish", "hunter2")), r.stderr)
    # One thing at a time, because a key that is too long can also have spaces around it.
    def wrong(key): return [l.strip() for l in start(APP_JOB_KEY=key, APP_ROWS="10").stderr.split("missing or wrong:\n")[-1].splitlines()]
    rows, spaces = "APP_ROWS must be at most 9.", "APP_JOB_KEY must be one line of plain letters, digits and signs, without spaces around it."
    want = [("k" * 19, [rows, "APP_JOB_KEY must be at least 20 characters."]), ("k" * 20, [rows]), ("k" * 80, [rows]), ("k" * 81, [rows, "APP_JOB_KEY must be at most 80 characters."]), ("k" * 30 + " ", [rows, spaces]), (" " + "k" * 30, [rows, spaces]), ("k" * 30 + "\u00e9", [rows, spaces])]
    seen = [(k, wrong(k)) for k, _ in want]
    check("a key has the length that it needs, and nothing around it", seen == want, seen)
    r = start(APP_LINK_KEY="a key of enough letters")
    check("a key is in one place", r.returncode == 1 and "APP_LINK_KEY and APP_LINK_KEY_FILE cannot both be set." in r.stderr, r.stderr)
    # What the server itself can be told. Too much of it used to crash, and nothing of it went unnoticed.
    odd = {"PORT": "0", "OP_THREADS": "9223372036854775807", "OP_READERS": "18446744073709551615", "OP_WRITERS": "0", "OP_EXTRA_READERS": "-1", "OP_EXTRA_WRITERS": "1025", "OP_MEMORY_MB": "0", "OP_PROXIES": "17", "OP_STALL_SECONDS": "0", "OP_JOBS": "65", "OP_JOBS_LATER": "2"}
    seen = {k: start(**{k: v}).stderr for k, v in odd.items()}
    check("a setting of the server that makes no sense is refused, with what it can be", all(f"error: {k} has an invalid value. It is a whole number from " in said and "panicked" not in said for k, said in seen.items()), seen)
    # A deploy asks `check` before it changes the database, so that has to say the same.
    def asked(**env): return subprocess.run([FEATURES, "check"], env={**s.env, **env}, capture_output=True, text=True, timeout=10)
    seen = {k: asked(**{k: v}) for k, v in {**odd, "HOST": "nowhere", "OP_URL": "https://example.com/shop"}.items()}
    seen = {k: (r.returncode, r.stdout + r.stderr) for k, r in seen.items()}
    right = asked()
    check("and `check` says so too, before anything is changed", right.returncode == 0 and "The settings are right." in right.stdout and all(code == 1 and f"error: {k} " in said and "settings are right" not in said for k, (code, said) in seen.items()), (right.stdout, right.stderr, seen))
    os.remove(key)

def open_pages():
    """Pages that change by themselves, each with a connection that stays."""
    s = Server(FEATURES, run="ulimit -n 256; exec", OP_THREADS=2); other = Server(FEATURES, db=s.db)
    lines = []
    while len(lines) < 250:
        line = Line(s.port, "/wall")
        if not line.open: break
        lines.append(line)
    check("someone who opens many of those pages does not get all connections", 0 < len(lines) < 100 and " 503 " in line.head[:15], (len(lines), line.head))
    check("and everyone can still ask for something", s.ask("GET", "/who", timeout=5)[0] == 200)
    lines.pop().close()
    def again():
        l = Line(s.port, "/wall"); lines.extend([l] if l.open else []); return l.open
    check("who leaves makes room", until(again))
    for l in lines: l.until(b"data: "); l.got = b""
    # What came before they were open can still be on its way.
    time.sleep(.5); [l.news(.01) for l in lines]
    check("a change through another server", other.ask("POST", "/wall", {"text": "a"})[0] == 303 and all(l.news() for l in lines))
    # The database lets go of everyone, and later there is a change again.
    s.sql("select pg_terminate_backend(pid) from pg_stat_activity where datname = current_database() and pid <> pg_backend_pid()")
    check("the others are heard again after the database was gone", until(lambda: other.ask("POST", "/wall", {"text": "b"})[0] == 303 and lines[0].news(.3), 15))
    start = time.time(); s.stop()
    check("nobody who only looks holds up a stop", time.time() - start < 2 and all(l.ended() for l in lines), time.time() - start)
    other.stop()

def rooms():
    """A page only hears of what it shows, and so does an answer that is kept: of the rows of its own room, and of the columns that are in it. With a second server, and one that keeps nothing to compare with."""
    s = Server(FEATURES, OP_KEEP_SECONDS=60); other = Server(FEATURES, db=s.db, OP_KEEP_SECONDS=60); fresh = Server(FEATURES, db=s.db, OP_KEEP_SECONDS=0)
    def do(path, server=s, **form): return int(server.ask("POST", path, form)[1])
    one, two = do("/rooms", name="one"), do("/rooms", name="two"); word = do(f"/rooms/{one}", text="first")
    paths = [f"/rooms/{one}", f"/rooms/{two}", "/sayings"]
    lines = [Line(x.port, p) for x in (s, other) for p in paths]
    # Until each server listens to the others, there can be news of what it may have missed.
    until(lambda: do(f"/rooms/{one}", text="x") and all([l.news(.3) for l in lines[3:4]])); do(f"/rooms/{one}/clear"); do(f"/rooms/{two}/clear"); word = do(f"/rooms/{one}", text="first")
    def hears(does):
        """Who hears of this, on both servers: the page of the first room, of the second one, and the one of all."""
        # What came before this has to be over.
        until(lambda: not any([l.news(.4 if n == 0 else .05) for n, l in enumerate(lines)]))
        does(); heard = [l.news(.6 if n == 0 else .15) for n, l in enumerate(lines)]
        return heard[:3] if heard[:3] == heard[3:] else heard
    seen = {what: hears(does) for what, does in {
        "a new word": lambda: do(f"/rooms/{one}", text="hello"),
        "one through the other server": lambda: do(f"/rooms/{two}", other, text="hello"),
        "a column that no page shows": lambda: do(f"/sayings/{word}/like"),
        "one of the room that no page shows": lambda: do(f"/rooms/{one}/topic", topic="cats"),
        "the name of the room": lambda: do(f"/rooms/{one}/name", name="uno"),
        "a new room": lambda: do("/rooms", name="three"),
        "a new account": lambda: s.ask("POST", "/register", {"email": "kim@example.com", "password": "correct horse"}),
        # Nobody knows which room it is in.
        "a word that is found by its number": lambda: do(f"/sayings/{word}/text", text="other"),
        "all words of a room": lambda: do(f"/rooms/{two}/clear"),
        "nothing": lambda: do(f"/rooms/{two}/clear"),
    }.items()}
    want = {"a new word": [True, False, True], "one through the other server": [False, True, True], "a column that no page shows": [False] * 3, "one of the room that no page shows": [False] * 3,
        "the name of the room": [True, False, False], "a new room": [False] * 3, "a new account": [False] * 3, "a word that is found by its number": [True] * 3, "all words of a room": [False, True, True], "nothing": [False] * 3}
    check("an open page only hears of what it shows", all(l.open for l in lines) and seen == want, {k: v for k, v in seen.items() if v != want[k]})
    # The database is changed without a word to anyone, so what is kept still says the old thing.
    do(f"/rooms/{two}", text="kept"); s.ask("GET", paths[1]); s.sql(f"update saying set text = 'secretly' where room = {two}")
    still = lambda: "kept" in s.ask("GET", paths[1])[1]
    seen = [still()]
    for does in (lambda: do(f"/rooms/{one}", text="more"), lambda: do("/rooms", name="four"), lambda: s.ask("POST", "/register", {"email": "lou@example.com", "password": "correct horse"}), lambda: do(f"/rooms/{one}/topic", topic="dogs")): does(); seen.append(still())
    do(f"/rooms/{two}", text="new"); seen.append(still())
    check("an answer is kept until something changes that is in it", seen == [True] * 5 + [False], seen)
    # A browser that has the page only asks whether it is still the same.
    r = s.ask("GET", paths[1])[2]; tag = r.getheader("etag"); asks = lambda tag, path=paths[1], method="GET", server=s, **more: server.ask(method, path, headers={"If-None-Match": tag}, **more)
    code, text, r = asks(tag)
    check("who has the page already only hears that it is the same", (code, text) == (304, "") and r.getheader("etag") == tag and r.getheader("cache-control") == "private, no-cache" and "cookie" in r.getheader("vary").lower() and "default-src 'none'" in r.getheader("content-security-policy"), (code, tag, r.getheaders()))
    seen = [asks(t)[0] for t in (f"W/{tag}", f'"x", {tag}', '"x"', tag[:-1])] + [asks(tag, method="HEAD")[0], asks(tag, server=other)[0], asks(tag, path=paths[0])[0]]
    check("also when something on the way has pressed it, or another server gives it", seen == [304, 304, 200, 200, 304, 304, 200], seen)
    kim = token(s.ask("POST", "/login", {"email": "kim@example.com", "password": "correct horse"})[2])
    do(f"/rooms/{two}", text="newer"); after = asks(tag)
    check("after a change it gets the new one", after[0] == 200 and "newer" in after[1] and after[2].getheader("etag") not in (None, tag), after[:1])
    mine = [x.ask("GET", "/wall/mine", cookie=kim)[2] for x in (s, fresh)]
    check("what is only for one person stays nowhere", all(r.getheader("etag") is None and r.getheader("cache-control") == "private, no-store" for r in mine), [(r.getheader("etag"), r.getheader("cache-control")) for r in mine])
    # All who have the same page open hear of a change at once, and the answer is made for one of them.
    line = Line(s.port, paths[1]); line.until(b"data: "); me = re.search(rb"id: ([0-9a-f]+)", line.got)[1].decode()
    ask_again = lambda server, me: server.ask("GET", paths[1], headers={"Op-Live": me})[1]
    do(f"/rooms/{two}", text="shared"); first = ask_again(s, me); s.sql(f"update saying set text = 'quietly' where room = {two}")
    seen = ["shared" in first, "quietly" in ask_again(s, me), "quietly" in ask_again(s, "1"), "quietly" in ask_again(other, me)]
    check("an open page can share its new answer with others, but only from the server that told it", seen == [True, False, True, True], seen); line.close()
    # Whatever happens, no page may go on showing what is gone. What is made again each time says what is right.
    chance = random.Random(7); words, rooms, wrong, told = [do(f"/rooms/{two}", text="a")], [one, two], [], 0
    [l.news(.3) for l in lines[-1:]]
    for n in range(120):
        before = [fresh.ask("GET", p)[1] for p in paths]; [x.ask("GET", p) for x in (s, other) for p in paths]; [l.news(.01) for l in lines]
        server, room, id = chance.choice((s, other)), chance.choice(rooms), chance.choice(words)
        what = chance.choice(["add", "add", "like", "text", "move", "topic", "name", "clear"])
        if what == "add": words.append(do(f"/rooms/{room}", server, text=f"t{n}"))
        elif what in ("topic", "name"): do(f"/rooms/{room}/{what}", server, **{what: f"n{chance.randrange(3)}"})
        elif what == "clear": do(f"/rooms/{room}/clear", server)
        elif what == "move": do(f"/sayings/{id}/room", server, room=room)
        else: do(f"/sayings/{id}/{what}", server, **({"text": f"e{chance.randrange(9)}"} if what == "text" else {}))
        after = [fresh.ask("GET", p)[1] for p in paths]
        for i, line in enumerate(lines):
            x, k = (s, other)[i // 3], i % 3
            if after[k] != before[k]:
                told += 1
                if not line.news(3): wrong.append((n, what, i, "no news"))
            if not until(lambda: x.ask("GET", paths[k])[1] == after[k], 2): wrong.append((n, what, i, "an old answer"))
            if x is server and x.ask("GET", paths[k])[1] != after[k]: wrong.append((n, what, i, "old where it was saved"))
    check("no page misses a change, whatever happens", told > 100 and not wrong, (told, len(wrong), wrong[:5]))
    do(f"/rooms/{two}/delete"); check("a page that is gone is gone", [until(lambda: x.ask("GET", paths[1])[0] == 404, 3) for x in (s, other)] == [True, True])
    [l.close() for l in lines]; [x.stop() for x in (s, other, fresh)]

def kept_answers():
    """Answers that the server gives again to others: with a second server, without room, and when it cannot know what is saved."""
    s = Server(FEATURES, OP_KEEP_SECONDS=60, OP_MEMORY_MB=300); other = Server(FEATURES, db=s.db, OP_KEEP_SECONDS=60)
    kim = token(s.ask("POST", "/register", {"email": "kim@example.com", "password": "correct horse"})[2])
    story = int(s.ask("POST", "/stories", {"title": "first"}, kim)[1]); path = f"/stories/{story}"
    save = lambda server, title: server.ask("POST", path, {"title": title, "open": "on"}, kim)[0]
    by_hand = lambda title: s.sql(f"update story set title = '{title}'")
    has = lambda server, title: title in server.ask("GET", path)[1]
    def kept(server, n=itertools.count()):
        word = f"by hand {next(n)}"; server.ask("GET", path); by_hand(word); return not has(server, word)
    check("both servers keep an answer", until(lambda: kept(s)) and until(lambda: kept(other)))
    check("a change through another server ends that", save(other, "from there") == 200 and has(other, "from there") and until(lambda: has(s, "from there"), 2))
    # An open page asks again as soon as it hears of a change. That can reach a server which has not heard of it yet.
    until(lambda: kept(s)); s.ask("GET", path); by_hand("news")
    check("our script gets what is there now", not has(s, "news") and "news" in s.ask("GET", path, headers={"Op-Live": "1"})[1] and not has(s, "news"))
    # Nobody tells it of a change while it has no connection for that. So then it does not go by what it has.
    until(lambda: kept(s)); listens = "select {} from pg_stat_activity where datname = current_database() and pid <> pg_backend_pid() and (query ilike '%listen%op_live%' or query like '%pg_notify%')"
    s.sql(listens.format("pg_terminate_backend(pid)")); save(other, "meanwhile")
    check("nor does it miss one while it cannot hear of any", until(lambda: has(s, "meanwhile"), 2) and until(lambda: kept(s)))
    # Someone leaves while the database is still saving. It is saved all the same.
    s.sql("create function slowly() returns trigger language plpgsql as $$ begin perform pg_sleep(1.5); return null; end $$; create constraint trigger slowly after update on story deferrable initially deferred for each row when (new.title = 'left early') execute function slowly()")
    save(s, "before"); has(s, "before")
    c = s.connect(post(path, title="left early", open="on").replace(b"Host: x", f"Host: x\r\nCookie: __Host-session={kim}".encode()))
    saving = until(lambda: int(s.sql("select count(*) from pg_stat_activity where datname = current_database() and wait_event = 'PgSleep'")) > 0); c.close()
    old = has(s, "before")
    check("a change shows up when whoever made it has left", saving and old and until(lambda: has(s, "left early"), 5), (saving, old))
    # One asks the database, and the others wait for that.
    held = Holding(s.db, "lock table story in access exclusive mode")
    with concurrent.futures.ThreadPoolExecutor(40) as ex:
        all = [ex.submit(s.ask, "GET", "/stories?q=left") for _ in range(40)]
        until(lambda: held.waiting() > 0); time.sleep(.5); n = held.waiting(); held.done()
        codes = [a.result()[0] for a in all]
    check("many who ask for the same at once are one for the database", n == 1 and codes == [200] * 40, (n, codes))
    # Of what is not there, nobody waits for the answer of another one.
    s.ask("GET", "/stories/999999"); held = Holding(s.db, "lock table story in access exclusive mode")
    with concurrent.futures.ThreadPoolExecutor(6) as ex:
        all = [ex.submit(s.ask, "GET", "/stories/999999") for _ in range(6)]
        n = until(lambda: held.waiting() > 1, 1.5); held.done(); codes = [a.result()[0] for a in all]
    check("many who ask for what is not there do not wait for each other", n and codes == [404] * 6, (n, codes))
    # About 100 kB each, and no two are the same.
    until(lambda: kept(s))
    with concurrent.futures.ThreadPoolExecutor(4) as ex: codes = list(ex.map(lambda n: (has(s, "x"), s.ask("GET", f"/stories/long?n=3000&from={n}")[0])[1], range(2000)))
    check("thousands of other addresses do not fill the memory", codes == [200] * 2000 and s.peak() < 200, f"{s.peak()} MB, {codes.count(200)}")
    by_hand("after all that"); check("nor do they push out what everyone wants", not has(s, "after all that"))
    s.stop(); other.stop()
    off = Server(FEATURES, db=s.db, OP_KEEP_SECONDS=0); soon = Server(FEATURES, db=s.db, OP_KEEP_SECONDS=1)
    check("it can be switched off", not any(kept(off) or time.sleep(.05) for _ in range(10)))
    until(lambda: kept(soon)); by_hand("for a second"); check("and no answer gets older than it is told", until(lambda: has(soon, "for a second"), 3))
    off.stop(); soon.stop()

def the_same_as_fresh():
    """Two servers with the same rows: one keeps its answers, and one makes each of them again. Nobody may see a difference, whoever they are."""
    few = {"OP_THREADS": 2, "OP_READERS": 2, "OP_WRITERS": 2}; s = Server(FEATURES, OP_KEEP_SECONDS=60, **few); fresh = Server(FEATURES, db=s.db, OP_KEEP_SECONDS=0, **few)
    chance = random.Random(9); names = ("kim", "lou")
    kim, lou = (token(s.ask("POST", "/register", {"email": f"{n}@example.com", "password": "correct horse"})[2]) for n in names)
    stories = [(int(s.ask("POST", "/stories", {"title": f"of {n} {i}"}, c)[1]), c) for i in range(3) for n, c in zip(names, (kim, lou))]
    visitors = {"nobody": None, "kim": kim, "lou": lou, "an old session": "f" * 64}
    ways = [{}, {}, {}, {"Accept": "application/json"}, {"Op-Live": "1"}, {"X-Word": "one"}, {"Accept-Language": "nl"}]
    paths = [f"/stories/{i}{more}" for i, _ in stories for more in ("", "/turn")] + ["/stories", "/stories?q=of", "/stories?q=kim&page=2", "/stories?q=&utm_source=a", "/stories?page=99", "/stories/999999", "/stories/language", "/stories/long?n=3&from=1"]
    def answer(server, path, who, way, method):
        status, text, r = server.ask(method, path, cookie=visitors[who], headers=way)
        # Only one that is kept can be asked for again with these.
        return status, text, sorted((k.lower(), v) for k, v in r.getheaders() if k.lower() not in ("date", "etag", "vary", "cache-control"))
    def by_hand(word): s.sql(f"update story set title = '{word}' where id = {stories[0][0]}")
    def keeps(n=itertools.count()):
        # It is told of nothing here, so the old answer says that it is one it has kept.
        word = f"by hand {next(n)}"; s.ask("POST", f"/stories/{stories[0][0]}", {"title": "seen", "open": "on"}, stories[0][1]); s.ask("GET", "/stories"); by_hand(word)
        return word not in s.ask("GET", "/stories")[1]
    kept, wrong, asked = until(keeps), [], 0
    for _ in range(120):
        # Told through the one that keeps them, so it knows at once.
        (story, owner), other = chance.choice(stories), chance.random() < .2
        what = chance.choice(["", "", "/turn"])
        s.ask("POST", f"/stories/{story}{what}", {"title": f"title {chance.randrange(9)}", **({"open": "on"} if chance.random() < .6 else {})}, (lou if owner == kim else kim) if other else owner)
        for path in chance.sample(paths, 5):
            asks = [(path, who, chance.choice(ways), chance.choice(["GET"] * 5 + ["HEAD"])) for who in chance.sample(list(visitors), 3)] * 2
            for each in asks:
                asked += 1; got, want = answer(s, *each), answer(fresh, *each)
                if got != want: wrong.append((each, got, want))
    check("what is kept is the same as what is made again, for every visitor", kept and until(keeps) and asked == 3600 and not wrong, (kept, asked, len(wrong), [(e, set(map(str, g[2])) ^ set(map(str, w[2])), g[:2] == w[:2]) for e, g, w in wrong[:4]]))
    s.stop(); fresh.stop()

all_of_them = [kept_answers, rooms, the_same_as_fresh, limited_routes, open_pages, visits, many_visits, guests, server_settings, own_address, queued_requests, slow_readers, slow_senders, long_loop, clean_stop, jobs, turns, broken_thread, waiting_at_the_stop, database_trouble, silent_database, nobody_there, few_database_connections, silent_visitors, proxies, socket_from_systemd, sign_up_flood, hashing_while_saving, sign_in_flood, migrating, odd_texts]
only = [a for a in sys.argv[3:] if a != "-v"]
all_of_them = [f for f in all_of_them if not only or f.__name__ in only]
def run(f):
    start = time.time()
    try: f()
    except Exception as e: check(f.__name__, False, f"{type(e).__name__}: {e}")
    if "-v" in sys.argv: print(f"{f.__name__}: {time.time() - start:.1f} s")
# Each has a server of its own, and many of them measure how long something takes.
with concurrent.futures.ThreadPoolExecutor(len(PROCESSORS)) as ex: list(ex.map(run, all_of_them))
finish("checks of the limits")
