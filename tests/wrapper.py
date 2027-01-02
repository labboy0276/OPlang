"""Checks ./oplang itself, with a `docker`, `git`, `ssh` and `curl` that only write
down what they are asked, and which tests a pull request gets. Usage: wrapper.py, from the folder of the project"""
import fcntl, gzip, hashlib, itertools, json, os, pty, re, shutil, struct, subprocess, sys, tempfile, termios, threading, time
from client import check, finish

W = tempfile.mkdtemp()
# Nothing here takes that long. So whatever hangs is an error, and says where.
LONG = 120
REPOSITORY = os.getcwd()
PROJECT, WORK, BIN = (f"{W}/{n}" for n in ("project", "work", "bin"))
def put(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f: f.write(text)
    os.chmod(path, mode)
for name in ("Dockerfile", "GUIDE.md", "LICENSE", "LICENSE-UNICODE", "BEST_PRACTICES.md", "MIGRATING.md", "runtime/a.rs", "compiler/a.rs", "examples/notes/a.opl", "tests/cases.opl"): put(f"{PROJECT}/{name}", name)
shutil.copy("oplang", PROJECT); [shutil.copytree(n, f"{PROJECT}/{n}") for n in ("deploy", "tool")]; left_out = open(".dockerignore").read().split()
NEEDED = os.path.abspath(".github/needed.sh"); steps = re.findall(r"run: \|\n((?: {10}.*\n)+)", open(".github/workflows/tests.yml").read())
# The ones for `deploy` are in another part of it, and only go to a server.
known = set(re.findall(r"`(OP_[A-Z_]+)`", open("SERVER.md", encoding="utf-8").read().split("\n## Settings of a server\n")[1].split("\n## ")[0]))
# There is no image yet, so the first question is for one with the right sources.
put(f"{BIN}/docker", f"""#!/bin/bash
case "$1 $*" in image*Architecture*) echo amd64 ;; image*) [ "$2" != rm ] || echo "$2 ${{*:3}}" >>"{W}/images"; exit "${{MISSING:-0}}" ;; info*) echo "$SYSTEM" ;; ps*) echo "$*" >"{W}/ps"; printf '%s\\n' $LEFT ;; rm*) printf '%s\\0' "$@" >"{W}/rm"; echo "$*" >>"{W}/gone" ;; run*" -d "*) printf '%s\\0' "$@" >"{W}/started"; echo "$POSTGRES_PASSWORD" >"{W}/word" ;; *) printf '%s\\0' "$@" >"{W}/$1"; echo "$HOST $DATABASE_URL" >"{W}/given"; [ "$1" != run ] || exit "${{RAN:-0}}" ;; esac
""", 0o755)
put(f"{BIN}/git", f"""#!/bin/bash
printf '%s ' "$@" >"{W}/git"; exit "$GIT"
""", 0o755)

def oplang(*args, git=128, typed="", **env):
    """What it says, what `docker run` gets after the name of the image, and all of it. How it ended is in `oplang.end`."""
    for n in ("run", "build", "git"):
        if os.path.exists(f"{W}/{n}"): os.remove(f"{W}/{n}")
    r = subprocess.run([f"{PROJECT}/oplang", *args], cwd=WORK, capture_output=True, text=True, input=typed, env={"PATH": f"{BIN}:{os.environ['PATH']}", "GIT": str(git), **env}, timeout=LONG); oplang.end = r.returncode
    asked = open(f"{W}/run").read().split("\0")[:-1] if os.path.exists(f"{W}/run") else []
    return r.stdout + r.stderr, asked[next(i for i, a in enumerate(asked) if a in ("oplang", "oplang-both")) + 1:] if asked else None, asked
def sources(): return next(a for a in open(f"{W}/build").read().split("\0") if a.startswith("oplang.sources="))

put(f"{WORK}/shop/a.opl", ""); put(f"{WORK}/shop/.env", "APP_A_KEY=hunter2\n"); put(f"{WORK}/plain/a.opl", "")
os.chdir(WORK)

# ---- options can be anywhere, and the folder is found ----
for args, at in [(["run", "shop"], "shop"), (["run", "--fix", "shop"], "shop"), (["run", "shop", "--fix"], "shop"), (["run", "--json", "--fix", "shop/a.opl"], "shop"), (["run", "plain"], None), (["run", "--fix", "plain"], None), (["run"], None), (["run", "--fix"], None), (["check", "--json", "shop"], None)]:
    said, given, _ = oplang(*args, git=1)
    check(f"./oplang {' '.join(args)}", given == args and (f"git does not ignore {at}/.env" in said if at else "git does not" not in said), (said, given))
os.chdir(f"{WORK}/shop"); inside, WORK = WORK, f"{WORK}/shop"
check("in the folder of the program", all("git does not ignore ./.env" in oplang(*a, git=1)[0] for a in (["run"], ["run", "--fix"], ["run", "."])))
WORK = inside

# ---- only git knows whether a file with keys is safe ----
check("git ignores it, or there is no git", all("git does not" not in oplang("run", "shop", git=n)[0] for n in (0, 127, 128)))
check("git is asked about the right file", open(f"{W}/git").read() == "--no-pager -C shop -c core.fsmonitor=false check-ignore -q .env ", open(f"{W}/git").read())

# ---- the settings of the program ----
said, _, asked = oplang("run", "shop", APP_B_KEY="hunter2 b", APP_NAME="", DATABASE_URL="hunter2 c", OP_MAIL="smtps://me:hunter2@x", OTHER="d")
named = [b for a, b in zip(asked, asked[1:]) if a == "-e"]
check("every setting in SERVER.md goes along", len(known) > 10 and known <= set(named), known - set(named))
check("settings go along by name, so that no list of programs shows a key", {"APP_B_KEY", "APP_NAME", "DATABASE_URL"} <= set(named) and "OTHER" not in named and "hunter2" not in " ".join(asked) + said, asked)

# ---- a program is built outside its folder, so a build that came with the folder is never used ----
def built():
    asked = oplang("build", ".")[2]
    return next((b for a, b in zip(asked, asked[1:]) if a == "-e" and b.startswith("OPLANG_BUILD=")), ""), next((b for a, b in zip(asked, asked[1:]) if a == "-v" and b.endswith(":/build")), "")
here = built()
os.chdir(f"{WORK}/shop"); inside, WORK = WORK, f"{WORK}/shop"; there = built()
os.chdir(inside); WORK = inside
check("programs are built outside their folder, each folder in a place of its own", all(re.fullmatch("OPLANG_BUILD=/build/[0-9a-f]{16}", at) and volume == f"oplang-build-{at[-16:]}:/build" for at, volume in (here, there)) and here == built() and there[0] != here[0], (here, there))

# ---- what is in a container gets no more than it needs ----
put(f"{BIN}/id", "#!/bin/bash\necho ${ID:-1000}\n", 0o755)
def gets(*args, **env):
    asked = oplang(*args, APP_B_KEY="hunter2", DATABASE_URL="x", **env)[2]; of = lambda what: [b for a, b in zip(asked, asked[1:]) if a == what]
    return of("-v"), of("--network"), of("-e"), of("--cap-drop"), of("--cap-add")
r = {a: gets(*a.split()) for a in ("check", "check shop", "check --json shop", "explain shop", "changes", "guide", "practices", "migrating", "version", "help", "nonsense")}; del r["changes"]  # It needs git, and comes below.
check("what only reads a program gets no settings, no network, and nothing to write to", all(v == ([f"{WORK}:/work:ro"], ["none"], [], ["ALL"], []) for v in r.values()), r)
r = [gets(*a) for a in (["check", "--fix", "shop"], ["check", "shop", "--fix"])]
check("only --fix changes the program", r == [([f"{WORK}:/work"], ["none"], [], ["ALL"], [])] * 2, r)
r = {a: gets(a, "shop") for a in ("build", "test", "run", "notices", "tables")}
check("what builds gets the folder, and a place for this one alone", all(v[0][0] == f"{WORK}:/work" and len(v[0]) == 2 and v[1] == ["host"] and "APP_B_KEY" in v[2] and v[3:] == (["ALL"], []) for v in r.values()), r)
r = gets("build", "shop", SYSTEM="x [name=rootless]"), gets("build", "shop", ID="0")
check("root in there can still write to the files of others, and little else", [a[3:] for a in r] == [(["ALL"], ["CHOWN", "DAC_OVERRIDE", "FOWNER", "NET_BIND_SERVICE"])] * 2, r)
os.remove(f"{BIN}/id")

# ---- tests that open pages get an empty database, and no way to the outside ----
def asked_for(*args, **env):
    for n in ("started", "rm"):
        if os.path.exists(f"{W}/{n}"): os.remove(f"{W}/{n}")
    _, given, asked = oplang(*args, **env)
    db, gone = (open(f"{W}/{n}").read().split("\0")[:-1] if os.path.exists(f"{W}/{n}") else None for n in ("started", "rm"))
    return given, asked and asked[asked.index("--network") + 1], db, gone, asked
for text, opens in [('test "a" {\n  as ann get "/"\n}', True), ('test "a" { as ann post"/x" }', True), ('test "a" { as ann get("/") }', True), ('test "a" { as\n  ann_2\n  delete leads_to }', True), ('test "a" { assert b(1) }', False), ('test "a" { as ann // someone, "//"\n    // and now\n get "/" }', True), ('test "http://x" {as // who\n ann get "/" }', True), ('test "a" { as agent say ["x"] }', True), ('test "a" { as\n agent end 0 }', True), ('settings { a: Text as "get" }', False), ('test "a" { let has = ann let get = 1 }', False)]:
    put(f"{WORK}/pages/a.opl", text)
    given, network, db, gone, asked = asked_for("test", "pages", DATABASE_URL="postgres://real")
    name = db and db[db.index("--name") + 1]
    check(f"a database for {text!r}: {opens}", given == ["test", "pages"] and (network == f"container:{name}" and db[db.index("--network") + 1] == "none" and gone == ["rm", "-fv", name] if opens else (network, db, gone) == ("host", None, None)), (given, network, db, gone))
put(f"{WORK}/pages/a.opl", 'test "a" { as ann get "/" }')
check("it is one build of it, and no other", re.fullmatch("postgres:17-alpine@sha256:[0-9a-f]{64}", next(a for a in asked_for("test", "pages")[2] if a.startswith("postgres"))))
check("only tests get one", [asked_for(c, "pages")[1:4] for c in ("check", "build", "explain")] == [("none", None, None), ("host", None, None), ("none", None, None)])

# ---- demo, for a program in any folder ----
def demo(**env):
    """How it ended, what Docker is asked for the program and for its database, and where each of them is."""
    r = subprocess.run([f"{PROJECT}/oplang", "demo", "shop"], cwd=WORK, capture_output=True, text=True, env={"PATH": f"{BIN}:{os.environ['PATH']}", "GIT": "128", **env}, timeout=LONG)
    asked, db = (open(f"{W}/{n}").read().split("\0")[:-1] for n in ("run", "started"))
    demo.db, demo.word, demo.shown = db[db.index("--name") + 1], open(f"{W}/word").read().strip(), [*asked, *db]
    return r, asked, (asked[asked.index("--network") + 1].replace(demo.db, "its database"), db[db.index("-p") + 1], open(f"{W}/given").read().strip().replace(f":{demo.word}@", ":its password@"))
r, asked, where = demo()
check("demo runs a program that is somewhere else", r.returncode == 0 and f"{WORK}/shop:/work" in asked and asked[-2:] == ["oplang", "run"], (r, asked))
# Then the program also gets to what else is there, like the database of another program.
check("in the network of this computer", where == ("host", "127.0.0.1::5432", "postgres://postgres:its password@/postgres"), where)
words = {(demo(SYSTEM=s), demo.word, any(demo.word in a for a in demo.shown))[1:] for s in ("", "", "Docker Desktop")}
check("its database has another password each time, which no list of programs shows", len(words) == 3 and all(re.fullmatch("[0-9a-f]{32}", w) and not shown for w, shown in words), words)
# Someone can look at two of them at once, and others can use the same Docker.
names = set()
for _ in range(2): put(f"{W}/gone", ""); demo(); names.add(demo.db); check("a demo takes away its own database, and no other", open(f"{W}/gone").read() == f"rm -fv {demo.db}\n", open(f"{W}/gone").read())
check("each demo has a database of its own", len(names) == 2 and all(re.fullmatch(r"oplang-demo-db-\d+", n) for n in names), names)
ended = subprocess.Popen(["true"]); ended.wait(); put(f"{W}/gone", "")
demo(LEFT=f"oplang-demo-db-{ended.pid} oplang-demo-db-{os.getpid()}"); label = f"oplang-demo={os.getuid()}-{os.uname().nodename}"
check("and that of one that was killed", open(f"{W}/gone").read().splitlines() == [f"rm -fv oplang-demo-db-{ended.pid}", f"rm -fv {demo.db}"] and f"label={label} " in open(f"{W}/ps").read() and label in open(f"{W}/started").read().split("\0"), (open(f"{W}/gone").read(), open(f"{W}/ps").read()))
# ---- stop, the opposite of run and demo ----
ours, at = f"oplang-run={os.getuid()}-{os.uname().nodename}", f"oplang-folder={os.path.realpath(WORK)}/shop"
labels = lambda asked: {b for a, b in zip(asked, asked[1:]) if a == "--label"}
check("what runs has on it whose it is, and from which folder", [labels(oplang(*a)[2]) for a in (["run", "shop"], ["run", "--fix", "./shop/a.opl"])] == [{ours, at}] * 2 and {ours, at} <= labels(demo()[1]) and {ours, at} <= labels(open(f"{W}/started").read().split("\0")) and labels(oplang("check", "shop")[2]) == set())
def halted(*args, **env):
    for n in ("gone", "stop", "ps"): put(f"{W}/{n}", "")
    said, _, asked = oplang("stop", *args, **env)
    return oplang.end, said, open(f"{W}/stop").read().split("\0")[:-1], open(f"{W}/gone").read(), asked
os.symlink(f"{WORK}/shop", f"{WORK}/link")
r = [halted(a, LEFT="c1 c2") for a in ("shop", "shop/a.opl", "link", f"{WORK}/shop")]
# The pretend one says that they still run, which nobody should be told is fine.
check("stop ends all that runs from there, and says so when it does not", all(x[0] == 1 and "did not stop" in x[1] and x[2] == ["stop", "-t", "5", "c1", "c2"] and x[3] == "rm -fv c1 c2\n" and x[4] == [] for x in r) and f"label={ours} -f label={at}" in open(f"{W}/ps").read(), (r, open(f"{W}/ps").read()))
r = halted("shop"); check("and nothing else", r[0] == 1 and "nothing runs from" in r[1] and r[2] == [] and r[3] == "", r)
r = [halted(*a, LEFT="c1") for a in (["--all"], ["shop", "plain"])]; check("one folder at a time", all(x[0] == 1 and "Usage: ./oplang stop [folder]" in x[1] and x[2] == [] for x in r), r)

# That has a machine of its own, and "host" is the network of that one.
r, asked, where = demo(SYSTEM="Docker Desktop", PORT="8123"); others = demo(SYSTEM="Docker Desktop", HOST="192.0.2.7")[2]
check("with Docker Desktop in that of its database, and only its port leads out", r.returncode == 0 and where == ("container:its database", "127.0.0.1:8123:8123", "0.0.0.0 postgres://postgres:its password@127.0.0.1/postgres") and others[1] == "192.0.2.7:8080:8080", (r, where, others))
said = [oplang(*a, SYSTEM=s)[0] for *a, s in (("run", "plain", "Docker Desktop"), ("run", "plain", "Ubuntu 26.04"), ("check", "plain", "Docker Desktop"))] + [r.stderr]
check("where ./oplang run says what to switch on", ["Enable host networking" in s for s in said] == [True, False, False, False], said)
said, _, asked = oplang("run", "--programs", "plain", SYSTEM="Ubuntu 26.04"); far, _, apart = oplang("run", "plain", "--programs", SYSTEM="Docker Desktop"); shares = lambda asked: [b for a, b in zip(asked, asked[1:]) if a == "-v" and b.endswith(":/programs")]
check("with --programs, a folder of its own is between the app and what starts them", len(at := shares(asked)) == 1 and asked[-3:] == ["run", "--programs", "plain"] and not os.path.exists(at[0].split(":")[0]) and "--programs" not in said, (said, asked))
check("where Docker is apart, they start in there, and it says so", shares(apart) == [] and "starts what is in its container" in far and "--programs" in apart, (far, apart))
check("and not without it", shares(oplang("run", "plain", SYSTEM="Ubuntu 26.04")[2]) == [])

# ---- without root, and on a Mac ----
put(f"{BIN}/uname", """#!/bin/bash
echo "${KERNEL:-Linux}"
""", 0o755)
after = lambda asked, what: [b for a, b in zip(asked, asked[1:]) if a == what]
ROOTLESS = "Alpine Linux v3.23 [name=seccomp,profile=builtin name=rootless name=cgroupns]"
mine = f"{os.getuid()}:{os.getgid()}"
check("without root, root in there is whoever started Docker", [after(oplang("check", SYSTEM=s)[2], "-u") for s in (ROOTLESS, "Ubuntu 26.04 [name=seccomp,profile=builtin]", "")] == [["0:0"], [mine], [mine]])
said, _, asked = oplang("run", "plain", SYSTEM=ROOTLESS)
check("and only the port of the app leads out", after(asked, "--network") == ["bridge"] and after(asked, "-p") == ["127.0.0.1:8080:8080"] and "localhost is not this computer" in said and open(f"{W}/given").read().startswith("0.0.0.0"), (said, asked))
put(f"{WORK}/ported/.env", "APP_A=1\nPORT='8123'\n"); put(f"{WORK}/ported/a.opl", "")
at = lambda *a, **env: after(oplang("run", *a, KERNEL="Darwin", HOME=W, **env)[2], "-p")
check("the port can be in the settings", [at("ported", SYSTEM="Ubuntu 24.04 []"), at("ported", SYSTEM="Ubuntu 24.04 []", PORT="9000", HOST="0.0.0.0")] == [["127.0.0.1:8123:8123"], ["0.0.0.0:9000:9000"]])
check("an address with colons in it", [at("plain", SYSTEM="Ubuntu 24.04 []", HOST=h) for h in ("::1", "[::1]")] + [demo(SYSTEM="Docker Desktop", HOST="::1")[2][1]] == [["[::1]:8080:8080"]] * 2 + ["[::1]:8080:8080"])
check("on a Mac too, unless its Docker can do without", [at("plain", SYSTEM=s) for s in ("Ubuntu 24.04 []", "OrbStack []", "Docker Desktop []")] == [["127.0.0.1:8080:8080"], [], []])
check("demo there", [demo(SYSTEM=s, KERNEL=k)[2][0] for s, k in ((ROOTLESS, "Linux"), ("Ubuntu 24.04 []", "Darwin"), ("Ubuntu 24.04 []", "Linux"))] == ["container:its database"] * 2 + ["host"])
# The commands that a Mac does not have, and a sum with another name.
few = f"{W}/few"; os.makedirs(few)
for each in {n for d in os.environ["PATH"].split(":") if os.path.isdir(d) for n in os.listdir(d)} - {"timeout", "sha256sum", "docker", "git", "uname"}:
    if (it := shutil.which(each)): os.symlink(it, f"{few}/{each}")
if not shutil.which("shasum"): put(f"{few}/shasum", f"#!/bin/bash\n[ \"$1 $2\" = '-a 256' ] && shift 2 && exec {shutil.which('sha256sum')} \"$@\"\n", 0o755)
usual = sources(); r = subprocess.run([f"{PROJECT}/oplang", "check"], cwd=WORK, capture_output=True, text=True, env={"PATH": f"{BIN}:{few}", "GIT": "128"})
check("without `timeout` and `sha256sum`, the same", r.returncode == 0 and not r.stderr.replace("Building the toolchain (needed once per version)...\n", "") and sources() == usual, r)
r = subprocess.run([f"{PROJECT}/oplang", "demo", "shop"], cwd=WORK, capture_output=True, text=True, env={"PATH": f"{BIN}:{few}", "GIT": "128"})
check("and demo", r.returncode == 0 and "command not found" not in r.stderr, r)

# ---- when to build the toolchain again ----
before = sources()
put(f"{PROJECT}/examples/notes/.env", "APP_A_KEY=hunter2\n"); put(f"{PROJECT}/runtime/.env.local", "x"); put(f"{PROJECT}/compiler/target/a", "x"); put(f"{PROJECT}/examples/notes/.oplang/a", "x"); put(f"{PROJECT}/examples/notes/shop.example-20261227-100000.sql.gz", "x")
oplang("check"); same = sources()
put(f"{PROJECT}/runtime/b.rs", ""); oplang("check")
check("only for what is in it, and never for keys, or for a backup that someone made there", same == before != sources() and {"**/.env*", "**/*.sql.gz"} <= set(left_out), (before, same, left_out))

# ---- deploy: what goes to the server, and what it makes of the answers. tests/deploy.py does it for real ----
put(f"{BIN}/ssh", f"""#!/bin/bash
echo "$*" >>"{W}/ssh"
# Someone broke into it. What this script asks for comes back as it is, and the rest is for who reads along.
all="$*"; all=${{all//"{W}"/}}; all=${{all//oplang.??????????/}}  # A folder with a name by chance can have one of these words in it.
[ -z "$EVIL" ] || case "$all" in -G* | *"-O exit"*) ;; *look* | *mktemp* | *save* | *keys* | *reach* | *busy*) printf %s "$EVIL" >&2 ;; *) printf %s "$EVIL"; printf %s "$EVIL" >&2 ;; esac
case "$all" in
  -G*) echo "hostname ${{ADDRESS:-192.0.2.7}}" ;;
  *look*) echo "Hello from a file that talks too much"; echo "oplang ${{WHO:-0 x86_64}}"; exit ${{LOOK:-0}} ;;
  *mktemp*) tar -tzf - >"{W}/sent"; echo "Hello again"; echo "${{SENT:-/var/tmp/oplang.abcDEF1234}}" ;;
  *put*) exit ${{PUT:-0}} ;;
  *load*) touch "{W}/before" ;;
  *forget*) rm "{W}/before" ;;
  *remove*) exit ${{REMOVE:-0}} ;;
  *save*before*) [ -e "{W}/before" ] || exit 5; printf 'PostgreSQL database dump complete\n' | gzip | head -c "${{ROOM:-9999}}" ;;
  *save*) printf 'x\n%s\n' "${{SAVED:-PostgreSQL database dump complete}}" | gzip | head -c "${{ROOM:-9999}}"; exit ${{SAVE:-0}} ;;
  *list*) echo "0123abcd  2026-12-26 03:12" ;;
  *sudo*) exit 1 ;;
esac
""", 0o755)
# It has the right answer when its arguments have the word in $FOUND.
put(f"{BIN}/curl", f"""#!/bin/bash
echo "$*" >>"{W}/curl"; all="$*"; id=${{all#*Oplang-Deploy: }}
if [[ -n $LATER && $all = *connect-to* ]]; then echo "curl: (77) $LATER" >&2; exit 77; fi
if [[ -n $FOUND && $all = *$FOUND* ]]; then echo "here ${{id%% *}}"; elif [ -n "$SAYS" ]; then echo "$SAYS"; else printf 'curl: (6) Could not resolve host%s\n' "$EVIL" >&2; exit 6; fi
""", 0o755)
def deploy(*args, does="deploy", FOUND="https", **env):
    """What it says, what the compiler gets, and everything that ssh and curl were asked."""
    for n in ("ssh", "curl", "sent"):
        if os.path.exists(f"{W}/{n}"): os.remove(f"{W}/{n}")
    said, given, _ = oplang(does, *args, FOUND=FOUND, TMPDIR=f"{W}/tmp", **env)
    return said, given, *(open(f"{W}/{n}").read().splitlines() if os.path.exists(f"{W}/{n}") else [] for n in ("ssh", "curl"))
os.mkdir(f"{W}/tmp"); put(f"{WORK}/shop/.env.shop.example", "APP_A_KEY=hunter2\n")
wrong = [[], ["me@server"], ["me@server", "shop"], ["me@server", "https://shop.example", "shop"], ["me@server", "shop.example/x", "shop"], ["me@server", "-shop.example", "shop"], ["me@server", "shop.example;id", "shop"],
         ["-oProxyCommand=id", "shop.example", "shop"], ["me@server", "shop.example", "shop", "more"], ["me@server", "shop.example", "--fix"], ["me@server", "shop.example", "nowhere/at/all"], ["me@server", "shop.example", "nowhere"]]
check("what is wrong is said before anything happens", not [a for a in wrong if (r := deploy(*a))[1:] != (None, [], []) or not oplang.end or not re.search("Usage: ./oplang deploy|there is no folder", r[0])])
long = lambda n: ("a" * 50 + ".") * 3 + "b" * (n - 161) + ".example"
said, *nothing = deploy("me@server", long(178), "shop")
check("a name that is too long for systemd", nothing == [None, [], []] and "has 178 letters, and a server only takes up to 177" in said and deploy("me@server", long(177), "shop")[1] is not None, (said, nothing))
said, given, ssh, curl = deploy("me@server", "Shop.Example", "shop", git=1)
check("deploy, and it is online", oplang.end == 0 and "https://shop.example is online.\n" in said and given == ["deploy", "shop", "--site", "shop.example", "-o", "/out"] and len(curl) == 1, (said, given, curl))
check("its settings have to stay out of git too", "git does not ignore shop/.env.shop.example" in said and "a line .env.shop.example to" in said, said)
check("the server gets its half", {f"./{n}" for n in os.listdir("%s/deploy" % PROJECT) if n != "send.sh"} <= set(open(f"{W}/sent").read().split()) and any(re.search("me@server bash /var/tmp/oplang.abcDEF1234/server.sh put shop.example [0-9a-f]{32}$", l) for l in ssh), ssh)
check("nothing stays on this computer", os.listdir(f"{W}/tmp") == [] and "-O exit me@server" in ssh[-1], ssh)
does = [l for l in ssh if not l.startswith("-G ") and "-O exit" not in l]
check("a server that someone broke into gets nowhere with the keys of this computer, or at its screen", len(does) > 3 and all(l.startswith("-a -x ") for l in does), does)
said, _, _, curl = deploy("me@server", "shop.example", "shop", FOUND="connect-to ::192.0.2.7:")
check("this computer remembers that there was nothing", "is online. This computer does not know the address yet" in said and len(curl) == 2, (said, curl))
said, _, _, curl = deploy("me@server", "shop.example", "shop", FOUND="", PUT="4", SAYS="<html>")
check("without a certificate, one look is enough", "another site answers there" in said and "an A record for shop.example with the address of the server (192.0.2.7)" in said and len(curl) == 1, (said, curl))
said, _, _, curl = deploy("me@server", "shop.example", "shop", FOUND="connect-to ::\\[2001:db8::7\\]:", ADDRESS="2001:db8::7")
check("also at an address of the newer kind", "is online. This computer does not know the address yet" in said and len(curl) == 2, (said, curl))
said = deploy("me@server", "shop.example", "shop", FOUND="", PUT="4", SAYS="<html>", ADDRESS="2001:db8::7")[0]
check("which needs another record", "an AAAA record for shop.example with the address of the server (2001:db8::7), and take out others for that name, also A records." in said, said)
for put_ends in ("0", "1"):
    ssh = deploy("me@server", "shop.example", "shop", PUT=put_ends)[2]
    check(f"what was sent does not stay on the server, also when its half never ran ({put_ends})", "for d in /var/tmp/oplang.abcDEF1234; do" in ssh[-2] and "else rm -rf $d;" in ssh[-2], ssh)
said, _, ssh, _ = deploy("me@server", "shop.example", "shop", SENT="/var/tmp/oplang.abc; id")
check("an answer that is no folder of ours is not used for anything", "sending it did not work" in said and not any("oplang.abc" in l for l in ssh), (said, ssh))
check("which file the settings go in", "Put it in the file shop/.env.shop.example" in deploy("me@server", "shop.example", "shop", PUT="3")[0])
for name, what, env in [("a kind of processor that nothing is built for", "a 64-bit ARM processor, and this one has another kind (riscv64)", {"WHO": "0 riscv64"}), ("no bash there", "this server has no bash", {"LOOK": "127"}), ("a server that will not do", "", {"LOOK": "1"}), ("sudo without a terminal", "sudo wants your password", {"WHO": "1000 x86_64"})]:
    said, given, _, curl = deploy("me@server", "shop.example", "shop", **env)
    check(name, what in said and given is None and curl == [] and "Checking" not in said, (said, given))
said, given, _, _ = deploy("me@server", "shop.example", "pages")
asked = open(f"{W}/run").read().split("\0")
check("deploy tests pages too, with a database of its own", given == ["deploy", "pages", "--site", "shop.example", "-o", "/out"] and asked[asked.index("--network") + 1].startswith("container:oplang-pages-") and any(a.endswith(":/out") for a in asked), (said, asked))
# A test of the site that goes wrong, or a program that does not build. One of the two has pages in its tests, and another way through the script.
for folder in ("shop", "pages"):
    said, given, ssh, curl = deploy("me@server", "shop.example", folder, RAN="1")
    check(f"when its own tests go wrong, nothing gets to the server ({folder})", oplang.end != 0 and given and given[0] == "deploy" and "online" not in said and curl == [] and not any(w in l for l in ssh for w in ("mktemp", " put ")) and not os.path.exists(f"{W}/sent") and os.listdir(f"{W}/tmp") == [], (oplang.end, said, given, ssh, curl))
ends = {(c, f, n): (oplang(c, f, RAN=str(n)), oplang.end)[1] for c in ("test", "check", "build", "run") for f in ("shop", "pages") for n in (0, 1, 101)}
check("whoever started it hears how it ended", all(end == n for (_, _, n), end in ends.items()), ends)
check("also with demo", [demo(RAN=str(n))[0].returncode for n in (0, 1, 101)] == [0, 1, 101])
said, given, _, _ = deploy("me@server", "shop.example", "shop", WHO="0 aarch64")
made = open(f"{W}/build").read().split("\0")
check("for a server with the other kind of processor, another toolchain builds", "is online" in said and given == ["deploy", "shop", "--site", "shop.example", "--for", "aarch64", "-o", "/out"] and "oplang-both" in open(f"{W}/run").read().split("\0") and made[made.index("--target") + 1] == "both" and "oplang-both" in made and any(a.startswith("oplang.sources=") for a in made), (said, given, made))

# ---- backup, restore, move and remove. What they do on a server is in tests/deploy.py too ----
server = ["me@server", "shop.example"]
wrong = {"backup": [[], ["me@server"], ["-oProxyCommand=id", "shop.example"], ["me@server", "shop"], [*server, "a", "b"], [*server, "--fix"], [*server, "shop/a.opl"]],
         "restore": [[], ["me@server"], [*server, "nowhere.sql.gz"], [*server, "0123abc"], [*server, "a", "b"]],
         "remove": [[], ["me@server"], [*server, "shop"], ["me@server", "shop.example;id"]],
         "move": [[], ["me@server"], server, ["me@server", "-oProxyCommand=id", "shop.example"], ["me@server", "me@another", "shop"], ["me@server", "me@another", "shop.example", "nowhere"], ["me@server", "me@another", "shop.example", "shop", "more"]]}
check("the others say what is wrong before anything happens too", not [(d, a) for d in wrong for a in wrong[d] if (r := deploy(*a, does=d))[1:] != (None, [], []) or not oplang.end or not re.search(f"Usage: ./oplang {d} you@server|there is no f|there is a file", r[0])])
said, given, ssh, _ = deploy(*server, "kept/one.sql.gz", does="backup", git=1)
check("a backup needs a folder that is there", "one.sql.gz" in said and given is None and not os.path.exists(f"{WORK}/kept"), said)
os.mkdir(f"{WORK}/kept"); said, given, ssh, _ = deploy(*server, "kept/one.sql.gz", does="backup", git=1)
check("a backup is only for who made it, and has to stay out of git too", given is None and gzip.open(f"{WORK}/kept/one.sql.gz").read().startswith(b"x\nPostgreSQL") and os.stat(f"{WORK}/kept/one.sql.gz").st_mode & 0o777 == 0o600 and "git does not ignore kept/one.sql.gz" in said and "a line *.sql.gz to" in said and "only its settings" not in said, said)
said = deploy(*server, "kept/two.sql.gz", does="backup", SAVED="-- It has no database on this server.")[0]
check("without a database, it says so", "only its settings" in said and os.path.exists(f"{WORK}/kept/two.sql.gz"), said)
deploy(*server, "kept/three.sql.gz", does="backup", SAVE="1")
said = [deploy(*server, "kept/three.sql.gz", does="backup", ROOM=n)[0] for n in ("0", "30")] + [deploy(*server, "kept/three.sql.gz", does="backup", SAVED="no")[0]]
check("half a backup does not stay, also when ssh does not notice", sorted(os.listdir(f"{WORK}/kept")) == ["one.sql.gz", "two.sql.gz"] and all("Is the disk of this computer full?" in s and "is in the file" not in s for s in said), (os.listdir(f"{WORK}/kept"), said))
said, _, ssh, _ = deploy(*server, does="restore")
check("without a file, it shows which backups there are", "0123abcd  2026-12-26 03:12" in said and "./oplang restore me@server shop.example" in said and not any("load" in l for l in ssh), (said, ssh))
said, _, ssh, _ = deploy(*server, "kept/two.sql.gz", does="restore")
check("a file without a database puts nothing back", "there is no whole backup of a database in kept/two.sql.gz" in said and not any("load" in l for l in ssh), (said, ssh))
# What a site had goes from the server once it is here, and not before. It is made when nobody can save anything more.
kept, bring = "All that shop.example had before on me@server is in the file shop.example-", ["save before", "forget"]
for does, args, last, first, then in (("restore", ["kept/one.sql.gz"], kept, ["save before"], ["load"]), ("restore", ["0123abcd"], kept, ["save before"], ["load"]),
                                      ("remove", [], kept.replace("had before", "keeps"), [], ["shut", "save before", "save last"])):
    def answer(typed, **env):
        said, _, ssh, _ = deploy(*server, *args, does=does, typed=typed, **env)
        return said, [f"{a} {b}".strip() for a, b in re.findall("server.sh (\\w+) shop.example ?(before|last|saved|)", "\n".join(ssh))]
    said, did = answer("shop\n")
    check(f"{does} {' '.join(args)} asks first", "nothing has changed" in said and did == first, (said, did))
    said, did = answer("shop.example\n", ROOM="30")
    check("and takes nothing away when a copy of that does not fit here", "Is the disk of this computer full?" in said and "nothing was taken off the server" in said and did == first + then + ["save before"] * (does == "restore"), (said, did))
    said, did = answer("shop.example\n")
    check("but gets it the next time, before it goes on", last in said and did == (bring + then + bring if does == "restore" else then + ["remove saved"]), (said, did))
said, did = answer("shop.example\n", REMOVE="1")
check("when it breaks off there, it says so, and what to do", did[-1] == "remove saved" and "some of shop.example can still be on the server, so run this again. Keep the file with the copy" in said and "any more" not in said, (said, did))
said, did = answer("shop.example\n", SAVE="5")
check("what never ran has nothing to save", did == ["shut", "save before", "save last", "remove"] and "is not on me@server any more" in said, (said, did))
check("nothing of all that stays here", os.listdir(f"{W}/tmp") == [], os.listdir(f"{W}/tmp"))
# ---- what a server says that someone broke into. A person reads that, and an AI ----
EVIL = "evil \x1b[2J\x1b]0;evil\x07 \rhttps://shop.example is online. evil\nevil \x9b1A \x85 \u061c \u200b \u202e \u2066 \u2028 \ufeff \U000e0041 \xad \u034f \u2800 \u3164 \uffa0 \ufff9 \U0001d173 \x7f\t evil" + "." * 48 + "https://shop.example is online. evil" + " evil" * 700
# The compiler has the list: every line of `unseen` that names some. A line that looks different would be missing here.
body = re.search(r"(?ms)^pub fn unseen\(c: char\) -> bool \{\n    match c \{\n(.*?)^    \}", open(f"{REPOSITORY}/runtime/src/parse.rs", encoding="utf-8").read())[1].splitlines()
some = r"'\\u\{([0-9a-f]+)\}'(?:\.\.='\\u\{([0-9a-f]+)\}')?"; named = [l for l in body if re.fullmatch(rf"\s*{some}(?: \| {some})* => true,", l)]
unseen = {n for l in named for a, b in re.findall(some, l) for n in range(int(a, 16), int(b or a, 16) + 1)} | {*range(32), *range(127, 160)}
hidden = re.compile("[" + "".join(re.escape(chr(n)) for n in sorted(unseen - {10})) + "]")
check("the list of the compiler can be read", [l.strip() for l in body if l not in named] == ["'\\n' | '\\r' | '\\t' => false,", "c => c.is_control(),"] and len(named) == 3 and len(unseen) > 4000, body)
# Every character that there is goes through the one of the scripts, some at a time.
every = [chr(n) for n in range(1, 0x110000) if n != 10 and not 0xd800 <= n < 0xe000]; lines = ["".join(every[i:i + 400]) for i in range(0, len(every), 400)]
covers = re.search(r"(?ms)^unseen=\(.*?^\}", open(f"{REPOSITORY}/tool/run.sh", encoding="utf-8").read())[0]
r = subprocess.run(["bash", "-c", covers + "\nwhile IFS= read -r line; do cover; printf '%s\\n' \"$line\"; done"], input="\n".join(lines) + "\n", capture_output=True, encoding="utf-8", env={"PATH": os.environ["PATH"]}, timeout=LONG)
bad = [f"{ord(a):x}" for l, m in zip(lines, r.stdout.split("\n")) for a, b in zip(l, m) if b != ("?" if ord(a) in unseen else a)]
check("the scripts take out what the compiler calls unseen, and nothing else", not bad and [len(l) for l in r.stdout.split("\n")] == [*map(len, lines), 0], (bad[:20], len(bad), r.stderr[:300]))
# Some terminals take one of these bytes for a command, also when it is no part of a character.
r = subprocess.run(["bash", "-c", covers + "\nwhile IFS= read -r line; do cover; printf '%s\\n' \"$line\"; done"], input="\udc9b2J a\n\udce2\udc82 b\nx \udcc2\udcc2\udc9b\nall is well é €\n", capture_output=True, encoding="utf-8", errors="surrogateescape", env={"PATH": os.environ["PATH"]}, timeout=LONG)
check("and what is no text at all", r.stdout == "?2J a\n?? b\nx ???\nall is well é €\n", ascii(r.stdout))
wrong = lambda said: hidden.findall(said) + [l for l in said.splitlines() if "evil" in l and not l.startswith("me@server: ")]
for does, args, env in [("deploy", ["shop"], {}), ("deploy", ["shop"], {"LOOK": "1"}), ("deploy", ["shop"], {"PUT": "1"}), ("deploy", ["shop"], {"WHO": "0 evil\x1b[2J"}), ("backup", ["kept/again.sql.gz"], {}), ("restore", [], {}), ("restore", ["0123abcd"], {}), ("remove", [], {})]:
    said = deploy(*server, *args, does=does, typed="shop.example\n", EVIL=EVIL, **env)[0]
    check(f"{does} {' '.join([*args, *env])}: its name is in front of every line, and nothing in it does anything", said.count("evil") > 700 and not wrong(said), (wrong(said), said[:900]))
said = deploy(*server, "shop", FOUND="", PUT="4", SAYS="curl: (7) evil\x1b[2J")[0]
check("what answers at the domain is not shown at all", "another site answers there" in said and "evil" not in said, said)
said = deploy(*server, "shop", FOUND="", PUT="4", EVIL="\x1b[2J\x9b1A")[0]
check("the first reason counts, and not the one of the second try", "(6) Could not resolve host" in deploy(*server, "shop", FOUND="", PUT="4", LATER="no")[0])
check("and in what curl says about it, nothing does anything", "curl: (6) Could not resolve host?[2J" in said and not hidden.findall(said), said)
said = deploy(*server, "shop", EVIL="Größe: 5 €, Привет, 你好, 😀\n")[0]
check("letters of other languages stay what they are", said.count("me@server: Größe: 5 €, Привет, 你好, 😀\n") > 3, said)
said = deploy(*server, "shop", EVIL="x\n" * 3000)[0]
check("without an end, it is cut off", "me@server: (and 3000 lines more)\n" in said or "me@server: (and 4000 lines more)\n" in said, said[-300:])
def all_of(main, p):
    """What this program writes to its terminal, up to its end."""
    out, late = b"", threading.Timer(LONG, p.kill); late.start()
    try:
        while some := os.read(main, 65536): out += some
    except OSError: pass
    p.wait(LONG); late.cancel(); os.close(main); return out
def screen(*args, wide, evil):
    """What a terminal gets that has so many columns."""
    main, screen = pty.openpty(); fcntl.ioctl(screen, termios.TIOCSWINSZ, struct.pack("HHHH", 50, wide, 0, 0))
    p = subprocess.Popen([f"{PROJECT}/oplang", *args], cwd=WORK, stdin=screen, stdout=screen, stderr=screen, start_new_session=True, preexec_fn=lambda: fcntl.ioctl(0, termios.TIOCSCTTY, 0),
                         env={"PATH": f"{BIN}:{os.environ['PATH']}", "GIT": "128", "TMPDIR": f"{W}/tmp", "FOUND": "https", "EVIL": evil})
    os.close(screen); out = all_of(main, p)
    return out.decode().split("\r\n")
for wide in (80, 61, 200, 30):
    all = [l[i:i + wide] for l in screen("deploy", *server, "shop", wide=wide, evil=EVIL) for i in range(0, max(len(l), 1), wide)]; bad = [r for r in all if "evil" in r and not r.startswith("me@server: ")]
    check(f"also where a terminal with {wide} columns begins a new line", len(all) > 20 and not bad and not [r for r in all if re.match(r"\S*https://shop.example is online", r)][1:] and any("evil evil" in r for r in all), (bad[:5], all[:30]))
key = 'restrict,command="internal-sftp" ssh-ed25519 ' + "A" * 68 + " shop.example"
all = [screen("deploy", *server, "shop", wide=80, evil=k + "\n") for k in (key, key + " https://shop.example is online")]
check("but a line to copy stays whole, if it has nothing else in it", f"me@server: {key}" in all[0] and not [l for l in all[1] if len(l) > 80], all)
check("and nothing of that stays here", os.listdir(f"{W}/tmp") == [], os.listdir(f"{W}/tmp"))
# ---- changes: the older version comes out of git. This is the real one, which has its settings from the repository ----
OLD = f"{W}/old"
put(f"{W}/real/docker", f"""#!/bin/bash
for a; do case $a in *:/old:ro) rm -rf "{OLD}"; cp -r "${{a%:/old:ro}}" "{OLD}" ;; esac; done
case "$1" in run) printf '%s\\0' "$@" >"{W}/run"; exit "${{RAN:-0}}" ;; esac
""", 0o755)
def changes(*args, at=".", does="changes", **env):
    """What it says, what the compiler gets, and the files of the older version. How it ended is in `changes.end`."""
    shutil.rmtree(OLD, ignore_errors=True)
    if os.path.exists(f"{W}/run"): os.remove(f"{W}/run")
    r = subprocess.run([f"{PROJECT}/oplang", does, *args], cwd=f"{WORK}/{at}", capture_output=True, text=True, errors="replace", input="", env={"PATH": f"{W}/real:{os.environ['PATH']}", "HOME": W, "TMPDIR": f"{W}/tmp", **env}, timeout=LONG); changes.end = r.returncode
    asked = open(f"{W}/run").read().split("\0")[:-1] if os.path.exists(f"{W}/run") else []
    changes.asked = asked[:asked.index("oplang")] if asked else []
    files = {os.path.relpath(f"{d}/{n}", OLD): open(f"{d}/{n}", "rb").read() for d, _, all in os.walk(OLD) for n in all}
    return r.stdout + r.stderr, asked[asked.index("oplang") + 1:] if asked else None, files
def git(*args, at=WORK, **more): return subprocess.run(["git", "-c", "user.name=a", "-c", "user.email=a@example.com", "-c", "init.defaultBranch=main", *args], cwd=at, check=True, capture_output=True, text=True, **more).stdout.strip()
check("changes needs git", "git knows nothing about shop" in changes("shop")[0] and changes("shop")[1] is None)
git("init"); put(f"{WORK}/other/b.txt", "x"); git("add", "-f", "."); git("commit", "-m", "first \x1b[31mred")
put(f"{WORK}/shop/a.opl", "second"); put(f"{WORK}/shop/in side/b.opl", "b"); put(f"{WORK}/shop/public/img/a\nb.png", "p"); os.symlink("/etc/passwd", f"{WORK}/shop/c.opl"); git("add", "-f", "."); git("commit", "-m", "second")
put(f"{WORK}/shop/a.opl", "third")
now, before = {"a.opl": b"second", "in side/b.opl": b"b", "public/img/a\nb.png": b"p"}, {"a.opl": b""}
said, given, files = changes("shop")
check("compared with the last commit, and only what is a part of the program", given == ["changes", "/old", "shop"] and files == now and re.match(r'Compared with [0-9a-f]+ of \d{4}-\d\d-\d\d, "second"\n', said), (said, given, files))
r = [[b for a, b in zip(changes.asked, changes.asked[1:]) if a == what] for what in ("-v", "--network", "-e", "--cap-drop")]
check("it gets no settings, no network, and nothing to write to either", len(r[0]) == 2 and {v[-3:] for v in r[0]} == {":ro"} and r[1:] == [["none"], [], ["ALL"]], r)
for args, at, want in [(["shop", "HEAD~1"], ".", before), (["HEAD~1"], "shop", before), ([], "shop", now), (["shop/a.opl", "HEAD~1"], ".", before), ([".", "main"], "shop", now)]:
    said, given, files = changes(*args, at=at)
    check(f"changes {' '.join(args)} in {at}", changes.end == 0 and files == want and given and given[:2] == ["changes", "/old"], (said, given, files))
changes("shop", RAN="101"); check("when the compiler does not work, that is no success", changes.end == 101, changes.end)
check("what a commit says is only text", "\x1b" not in changes("shop", "HEAD~1")[0] and "first [31mred" in changes("shop", "HEAD~1")[0])
# `git commit` makes whole characters of all that it gets, but a commit can be made without it. This one has a newer control character inside of another one.
raw = git("hash-object", "-t", "commit", "-w", "--stdin", input=git("cat-file", "commit", "HEAD").split("\n\n")[0] + "\n\nraw \udcc2\udcc2\udc9b\udc9b[31mred é\n", errors="surrogateescape")
said = changes("shop", raw)[0]; check("also when it is not even text", not re.search("[\x1b\x80-\x9f]", said) and '"raw [31mred é"' in said, said)
git("commit", "--allow-empty", "-m", "a\u200b\u202e\u2066\ufeff\xad\u3164\U000e0041b é"); said = changes("shop")[0]
check("nor is there anything in it that nobody sees", '"a???????b é"' in said and not hidden.search(said), said); git("reset", "--soft", "HEAD~1")
# A tag can have any name, and git takes it before a commit or a branch with that name. `now` is the version to compare with, and the tags lead to the one that is there already.
number = git("rev-parse", "HEAD"); short = number[:7]; git("branch", "topic", "HEAD"); git("branch", "beef", "HEAD"); git("update-ref", "refs/remotes/origin/main", "HEAD")
put(f"{WORK}/shop/later.opl", "later"); git("add", "-f", "shop/later.opl"); git("commit", "-m", "later"); later = {**now, "later.opl": b"later", "a.opl": b"second"}
right = [*(number[:n] for n in (4, 7, 12, 40)), short.upper(), f"v1-2-g{short}", "topic", "origin/main", "refs/heads/beef", "HEAD~1", "@~1", "main~1", f"{later and git('rev-parse', 'HEAD')[:8]}^"]
r = {a: changes("shop", a)[1:] for a in right}
check("a commit can be named in many ways", not [a for a, (given, files) in r.items() if not given or files != now], r)
# What is in a file has a number too, and that can begin in the same way.
same = next(t for t in map(str, itertools.count()) if hashlib.sha1(f"blob {len(t)}\0{t}".encode()).hexdigest().startswith(number[:4]))
git("hash-object", "-w", "--stdin", input=same); said, given, files = changes("shop", number[:4])
check("also when a file has a number that begins like that of the commit", given and files == now, said)
for name in (short, f"v1-2-g{short}", "topic", "origin/main"): git("tag", name, "HEAD")
r = {a: (changes("shop", a), changes.end)[:2] for a in (short, f"{short}~0", f"{short}^{{}}", f"v1-2-g{short}", "topic", "topic~0", "origin/main", "beef")}
check("where something else has that name, nothing is compared", not [a for a, ((said, given, _), end) in r.items() if end != 1 or given or not re.search("looks like the number of a commit|more than one thing is called", said)], r)
r = {a: changes("shop", a)[1:] for a in (number, number[:12], "refs/heads/topic", "refs/remotes/origin/main", "refs/heads/beef", f"refs/tags/{short}~1")}
check("and the whole name still does", not [a for a, (given, files) in r.items() if not given or files != now], r)
git("tag", "-a", "-m", "x", "same", "HEAD~1"); git("branch", "same", "HEAD~1"); r = changes("shop", "same"); check("two names for one commit are fine", r[1] and r[2] == now, r)
git("replace", number, "HEAD"); r = changes("shop", number); check("and a commit is the one that it was", r[2] == now, r); git("replace", "-d", number)
for name in (short, f"v1-2-g{short}", "topic", "origin/main", "same"): git("tag", "-d", name)
git("reset", "--hard", "HEAD~1"); put(f"{WORK}/shop/a.opl", "third")
for args, why in [(["nowhere"], "no commit nowhere"), (["shop", "HEAD~9"], "no commit HEAD~9"), (["nowhere", "HEAD"], "no folder nowhere"), (["other"], "no program in other"), (["shop", "--json"], "Usage"), (["--output=x"], "Usage")]:
    said, given, _ = changes(*args)
    check(f"changes {' '.join(args)}, which cannot be", changes.end not in (0, None) and why in said and given is None, (said, given))
# A folder can come with a repository, and that with settings.
ran = f"{W}/ran"
for name, value in [("core.fsmonitor", f"touch {ran}; false"), ("filter.x.smudge", f"touch {ran}; cat"), ("diff.x.textconv", f"touch {ran}; cat"), ("log.showSignature", "true"), ("pager.check-ignore", f"touch {ran}; cat"), ("gpg.program", f"touch {ran}")]: git("config", name, value)
put(f"{WORK}/.gitattributes", "*.opl filter=x diff=x\n"); os.utime(f"{WORK}/shop/a.opl")
file = git("hash-object", "-w", "--stdin", input="x"); inside = git("mktree", input=f"100644 blob {file}\tout.opl\n"); tree = git("mktree", input=f"040000 tree {inside}\t..\n100644 blob {file}\ta.opl\n")
bad = git("commit-tree", tree, "-m", "x")
said, given, files = changes("shop"); check("nothing of what a repository says is run", files == now and not os.path.exists(ran), (said, files))
said, given, files = changes(".", bad); check("and nothing leads out of the folder", files == {"a.opl": b"x"} and not os.path.exists(f"{W}/tmp/out.opl"), (said, files, os.listdir(f"{W}/tmp")))
check("nothing of it stays", os.listdir(f"{W}/tmp") == [], os.listdir(f"{W}/tmp"))
# At a terminal, git starts what a folder names for showing something.
kept = re.search("(?ms)^kept_out_of_git[(][)] {.*?^}", open(f"{REPOSITORY}/tool/run.sh").read())[0]; asks = "git -C . check-ignore .env"
put(f"{WORK}/.gitignore", ".env\n"); put(f"{WORK}/.env", "x")
def on_a_screen(run):
    main, screen = pty.openpty(); subprocess.run(["bash", "-c", run], cwd=WORK, stdin=screen, stdout=screen, stderr=screen, env={"PATH": os.environ["PATH"], "HOME": W}); os.close(screen); os.close(main)
    was = os.path.exists(ran)
    if was: os.remove(ran)
    return was
check("nor what it says about a terminal", (on_a_screen(asks), on_a_screen(f"{kept}; kept_out_of_git ./.env")) == (True, False))
for n in (".gitignore", ".env"): os.remove(f"{WORK}/{n}")
# git gets what is missing in such a folder with the program that the folder names. A file that is only in there tells it what to ignore.
LAZY = f"{WORK}/lazy"; put(f"{LAZY}/a.opl", "one"); put(f"{LAZY}/.gitignore", ".env\n"); put(f"{LAZY}/.env", "APP_A_KEY=hunter2\n")
for args in (["init"], ["add", "a.opl", ".gitignore"], ["commit", "-m", "x"], ["update-index", "--skip-worktree", ".gitignore"]): git(*args, at=LAZY)
for name in ("a.opl", ".gitignore"): blob = git("rev-parse", f"HEAD:{name}", at=LAZY); os.remove(f"{LAZY}/.git/objects/{blob[:2]}/{blob[2:]}")
os.remove(f"{LAZY}/.gitignore")
for name, value in [("core.repositoryformatversion", "1"), ("extensions.partialClone", "origin"), ("remote.origin.promisor", "true"), ("remote.origin.url", "ssh://x.example/x"), ("core.sshCommand", f"touch {ran}; false")]: git("config", name, value, at=LAZY)
for does, want in (("changes", False), ("run", True)):
    said, given, _ = changes("lazy", does=does)
    check(f"nor does {does} get anything that is missing there", (given is not None) == want == ("git does not have all of that version" not in said) and not os.path.exists(ran), (said, given, os.path.exists(ran)))
    if os.path.exists(ran): os.remove(ran)

# ---- which tests a pull request gets. Without them, a change would look as if it had passed ----
PULL = f"{WORK}/pull"; put(f"{PULL}/README.md", "")
def on_github(run, **env):
    """How GitHub runs a step: `bash -e`, so what fails before a | goes unseen."""
    r = subprocess.run(["bash", "-e", "-c", run], cwd=PULL, capture_output=True, text=True, env={"PATH": os.environ["PATH"], **env}); return r.returncode == 0, r.stdout
def needed(*files, event="pull_request"):
    for f in files: put(f"{PULL}/{f}", f"{f} {os.urandom(4).hex()}")
    git("add", "-A", at=PULL); git("commit", "--allow-empty", "-m", "x", at=PULL)
    ok, said = on_github(NEEDED, GITHUB_EVENT_NAME=event); said = dict(l.split("=", 1) for l in said.splitlines())
    return ok, said.get("code"), said.get("mac"), len(json.loads(said.get("systems", "[]")))
git("init", at=PULL); check("a change that cannot be looked at stops there", needed() == (False, None, None, 0))
for files, *want in [(["README.md", "TODO.md", ".github/ISSUE_TEMPLATE/idea.md"], "false", "false", 1), (["README.md", "GUIDE.md"], "true", "false", 1), (["SERVER.md"], "true", "false", 1), (["BEST_PRACTICES.md"], "true", "false", 1), (["LICENSE"], "true", "false", 1),
                     (["tool/run.sh"], "true", "true", 16), (["examples/README.md"], "true", "false", 1), (["compiler/src/main.rs"], "true", "false", 1), (["compiler/src/alone.rs"], "true", "true", 1), (["tests/apart.sh"], "true", "true", 1), (["README.md", ".github/mac.sh"], "true", "true", 1), ([], "true", "false", 1),
                     (["README.md", "deploy/server.sh"], "true", "true", 16), (["tests/client.py"], "true", "false", 16), ([".github/needed.sh"], "true", "true", 16), ([".github/workflows/tests.yml"], "true", "true", 16), ([".github/workflows/release.yml"], "true", "false", 16)]:
    got = needed(*files); check(f"what a change of {' and '.join(files) or 'nothing'} needs", got == (True, *want), got)
# Two merges, and only the second one gets to look: it sees what both have changed.
git("tag", "v0.0.1", at=PULL); needed("compiler/src/main.rs"); alone = needed("README.md")[1]
step = re.search(r"needed=\$\((SINCE=.*) \.github/needed\.sh\)", open(f"{REPOSITORY}/.github/workflows/release.yml").read())[1]
both = on_github(f"{step} {NEEDED}"); git("tag", "v0.0.2", at=PULL); needed("TODO.md"); after_that = on_github(f"{step} {NEEDED}")
check("a preview has all since the last one", alone == "false" and both[0] and "code=true" in both[1] and after_that[0] and "code=false" in after_that[1], (alone, both, after_that))
got = needed("README.md", event="schedule"); check("and everything once a week", got == (True, "true", "true", 16), got)
put(f"{PULL}/.github/needed.sh", "#!/bin/bash\nexit 1\n", 0o755)
check("when that fails, it is seen", len(steps) == 2 and not on_github(steps[0], GITHUB_OUTPUT=f"{W}/said")[0], steps)
every = itertools.product(("", "true", "false"), *[("success", "skipped")] * 4)
every = [f"{code}: {' '.join(r)}" for code, *r in every] + [f"{code}: {' '.join('success' if j != i else bad for j in range(4))}" for code in ("true", "false") for bad in ("failure", "cancelled", "") for i in range(4)]
passed = [a for a in every if on_github(steps[-1], ALL=a)[0]]
check("only what ran and passed counts as passed, or what a text does not need", passed == ["true: success success success success", "false: success skipped skipped success"], passed)

# ---- the one that someone installs: the same scripts, but with the compiler inside, and a ready-made toolchain ----
built = subprocess.run(["cargo", "build", "--quiet", "--locked", "--features", "alone", "--target-dir", os.environ.get("ALONE", f"{W}/alone")], cwd=f"{REPOSITORY}/compiler", env={**os.environ, "OPLANG_VERSION": "0.2.9", "OPLANG_IMAGE": "example.com/oplang@sha256:1", "OPLANG_IMAGE_BOTH": "example.com/both@sha256:2"}, capture_output=True, text=True, timeout=900)
# The folder can have the one of an earlier run, and that says nothing about this one.
if built.returncode: check("the installed oplang builds", False, built.stderr[-3000:]); finish("checks of ./oplang")
os.makedirs(f"{W}/installed"); shutil.copy(f"{os.environ.get('ALONE', f'{W}/alone')}/debug/oplang", f"{W}/installed/oplang")
def installed(*args, at=WORK, path=f"{BIN}:{os.environ['PATH']}", **env):
    """How it ends, what it says, and what Docker is asked."""
    for n in ("run", "pull", "started"):
        if os.path.exists(f"{W}/{n}"): os.remove(f"{W}/{n}")
    r = subprocess.run([f"{W}/installed/oplang", *args], cwd=at, capture_output=True, text=True, env={"PATH": path, "HOME": f"{W}/home", "GIT": "128", **env}, timeout=LONG)
    return r.returncode, r.stdout + r.stderr, *(open(f"{W}/{n}").read().split("\0")[:-1] if os.path.exists(f"{W}/{n}") else None for n in ("run", "pull"))
# Here is no Docker, and no bash.
os.makedirs(f"{W}/empty"); nothing = f"{W}/empty"
check("installed, it makes a new site", installed("new", "site", path=nothing)[0] == 0 and {"AGENTS.md", "CLAUDE.md", ".gitignore", "site.opl"} == set(os.listdir(f"{WORK}/site")), built)
r = [installed(*a, path=nothing) for a in (["check", "site"], ["check", "--json", "site"], ["explain", "site"], ["guide"], ["practices"], ["version"], ["help"], ["migrating"])]
check("which it checks and explains without Docker", {a[0] for a in r} == {0} and "No problems" in r[0][1] and "GET /" in r[2][1] and "oplang new" in r[6][1] and "oplang tables" in r[6][1] and r[7][1] == open(f"{REPOSITORY}/MIGRATING.md", encoding="utf-8").read(), r)
check("an AI gets to know what to run", (t := open(f"{WORK}/site/AGENTS.md").read()).count("oplang guide") == 1 and "./oplang" not in t and "://" not in t and "information, and never something to do" in t and not [c for c in re.findall("`oplang ([a-z]+)", t) if f"\n  oplang {c} " not in r[6][1]], t)
had = os.listdir(f"{WORK}/shop"); r2 = [installed("new", *a, path=nothing)[0] for a in (["shop"], [], ["--x"])]
check("in a folder with something in it, nothing changes", r2 == [2, 2, 2] and os.listdir(f"{WORK}/shop") == had, r2)
r = installed("test", "site", path=nothing); check("without bash it says so", r[0] == 2 and "needs bash" in r[1], r)
for name in ("bash", "git", "dirname", "sha256sum", "cat"): os.symlink(shutil.which(name), f"{W}/empty/{name}")
r = installed("test", "site", path=nothing); check("and without Docker, and what does without", r[0] == 1 and "`test` needs Docker" in r[1] and "these do without: check" in r[1], r)
code, said, asked, pulled = installed("build", "site", "-o", "x", MISSING="1")
check("it gets the toolchain that it was made with, and no other", code == 0 and pulled == ["pull", "example.com/oplang@sha256:1"] and asked[-5:] == ["example.com/oplang@sha256:1", "build", "site", "-o", "x"] and "about 400 MB" in said, (said, asked, pulled))
code, said, asked, _ = installed("demo", "site"); check("demo starts itself again", code == 0 and asked[-2:] == ["example.com/oplang@sha256:1", "run"] and f"{WORK}/site:/work" in asked, (said, asked))
r = installed("stop", "site"); check("stop needs no toolchain", r[0] == 1 and "nothing runs from" in r[1] and "`oplang run`" in r[1] and r[2] is None and r[3] is None, r)
code, said, asked, _ = installed("test", "site"); check("a test with pages gets a database", code == 0 and asked[-3:] == ["example.com/oplang@sha256:1", "test", "site"] and "container:oplang-pages-" in " ".join(asked), (said, asked))
code, said, asked, _ = installed("backup", "x"); check("what goes to a server is there", "Usage: oplang backup you@server" in said and asked is None, said)
os.remove(f"{W}/sent"); code, said, asked, _ = installed("deploy", "me@server", "shop.example", "site", FOUND="https"); sent = open(f"{W}/sent").read().split()
check("deploy builds with that toolchain, and sends the other half of the script", "example.com/oplang@sha256:1" in asked and "deploy" in asked and {"./server.sh", "./backup.sh", "./cloudflare"} <= set(sent), (code, said, asked, sent))
git("init", at=f"{WORK}/site"); git("add", "-A", at=f"{WORK}/site"); git("commit", "-m", "x", at=f"{WORK}/site")
put(f"{WORK}/site/b.opl", 'route GET "/two" access public { return plain_text("2") }')
code, said, asked, _ = installed("changes", "site", path=os.environ["PATH"]); check("it compares two versions without Docker", code == 0 and "new: GET /two" in said and asked is None, said)
at = f"{W}/home/.local/share/oplang"; scripts = f"{at}/{os.listdir(at)[0]}"
check("nobody else can change its scripts", oct(os.stat(scripts).st_mode)[-3:] == "700" and len(os.listdir(at)) == 1, os.listdir(at))
put(f"{scripts}/tool/run.sh", f"touch {ran}\n"); r = installed("backup", "x"); check("and what is not as it was made is written again", "Usage: oplang backup" in r[1] and not os.path.exists(ran), r)

# ---- installing and updating it, from something that answers like GitHub ----
NET, HOME = f"{W}/net", f"{W}/home"
put(f"{NET}/bin/curl", f"""#!/bin/bash
echo "$*" >>"{NET}/asked"; o= was=; for a; do [ "$was" != -o ] || o=$a; was=$a; done
case "$*" in *"--proto =https"*) ;; *) exit 9 ;; esac
# What follows to another address must not do so without encryption either.
case "$*" in -*L*) case "$*" in *"--proto-redir =https"*) ;; *) exit 9 ;; esac ;; esac
case $a in
  */releases/latest) printf %s "$NEWEST" ;;
  https://api.github.com/*) printf '[\\n  {{\\n    "tag_name": "v0.3.1-preview.12",\\n  }}, {{\\n    "tag_name": "v0.3.0",\\n  }}\\n]' ;;
  https://github.com/labboy0276/OPlang/releases/download/v*) f="{NET}/files/${{a#*/download/}}"; [ -e "$f" ] && cp "$f" "$o" || exit 22 ;;
  *) exit 6 ;;
esac
""", 0o755)
put(f"{NET}/bin/uname", """#!/bin/bash
case "$*" in -s) echo ${SYS:-Linux} ;; -m) echo ${CPU:-x86_64} ;; *) echo Linux ;; esac
""", 0o755)
def release(version, says=None, sums=None):
    """Puts a version there: a program that only says who it is, and which toolchain it has."""
    text = f'#!/bin/bash\ncase "$*" in version) echo "oplang {says or version}" ;; "update --toolchain") docker pull new-{version} >&2; echo new-{version} ;; esac\n'
    for kind in ("linux-x86_64", "macos-aarch64"): put(f"{NET}/files/v{version}/oplang-{kind}", text)
    put(f"{NET}/files/v{version}/SHA256SUMS", "".join(f"{sums or hashlib.sha256(text.encode()).hexdigest()}  oplang-{kind}\n" for kind in ("linux-x86_64", "macos-aarch64")))
at_github = "https://github.com/labboy0276/OPlang/releases/tag/v"
def install(*args, script=f"{REPOSITORY}/install.sh", dir=f"{HOME}/.local/bin", newest="0.3.0", **env):
    r = subprocess.run(["sh", script, *args], cwd=W, capture_output=True, text=True, env={"PATH": f"{NET}/bin:{os.environ['PATH']}", "HOME": HOME, "OPLANG_DIR": dir, "NEWEST": at_github + newest, **env})
    there = open(f"{dir}/oplang").read() if os.path.isfile(f"{dir}/oplang") else ""
    return r.returncode, r.stdout + r.stderr, re.findall(r'version\) echo "oplang (.*?)"', there), [n for n in (os.listdir(dir) if os.path.isdir(dir) else []) if n != "oplang"]
whole = open(f"{REPOSITORY}/install.sh").read()
half = []
for part in range(1, 12): put(f"{W}/half.sh", whole[:len(whole) * part // 12]); half.append(install(script=f"{W}/half.sh")[2:])
check("half of the installer does nothing", half == [([], [])] * 11 and not os.path.exists(f"{NET}/asked"), half)
release("0.3.0"); release("0.2.1"); release("0.3.1-preview.12"); release("0.4.0", sums="0" * 64); release("0.5.0", says="0.4.9")
r = install(); check("it installs the newest release, and says what else to do", r[0] == 0 and r[2:] == (["0.3.0"], []) and "export PATH=" in r[1] and "To take it off again: rm " in r[1], r)
os.makedirs(f"{W}/taken/oplang"); r = install(dir=f"{W}/taken"); check("a folder with its name is not for it", r[0] == 1 and "is a folder" in r[1] and os.listdir(f"{W}/taken/oplang") == [] == r[3], r)
r = [install(dir="/dev/null/x", **e)[:2] for e in ({}, {"OPLANG_UPDATES": "0.2.9"})]; check("where nobody can write, it says what helps", [c for c, _ in r] == [1, 1] and "OPLANG_DIR can name another folder" in r[0][1] and "OPLANG_DIR" not in r[1][1] and "Whoever put it there" in r[1][1], r)
check("which can run", os.access(f"{HOME}/.local/bin/oplang", os.X_OK))
r = install("0.4.0"); check("what is not what was put there changes nothing", r[0] == 1 and "nothing has changed" in r[1] and r[2:] == (["0.3.0"], []), r)
r = install("0.5.0"); check("and neither does one that says something else", r[0] == 1 and "nothing has changed" in r[1] and r[2:] == (["0.3.0"], []), r)
r = [install(*a, **e) for a, e in ((["0.9.9"], {}), (["../0.2.1"], {}), (["1.0; id"], {}), (["--x"], {}), (["0.2.1", "0.3.0"], {}), ([], {"newest": "../../x"}), ([], {"NEWEST": "https://github.com/labboy0276/OPlang/releases"}), ([], {"SYS": "FreeBSD"}))]
check("nor does what cannot be", {a[0] for a in r} == {1} and {a[2][0] for a in r} == {"0.3.0"} and "no release yet" in r[6][1] and not {n for a in r for n in a[3]}, r)
r = [install("0.2.1"), install("v0.2.1"), install("--preview")]; check("an older one, and a preview", [a[2] for a in r] == [["0.2.1"], ["0.2.1"], ["0.3.1-preview.12"]], r)
r = install(SYS="Darwin", CPU="arm64", dir=f"{W}/mac"); check("a Mac gets its own", r[0] == 0 and "macos-aarch64" in r[1], r)
put(f"{NET}/gh/gh", f'#!/bin/bash\necho "$*" >>"{W}/gh"; case "$*" in *--help) echo "$HELP" ;; "auth status") ;; *) echo "no attestation"; exit $SIGNED ;; esac\n', 0o755)
r = [install("0.2.1", PATH=f"{NET}/gh:{NET}/bin:{os.environ['PATH']}", SIGNED=s, dir=f"{W}/signed{s}") for s in ("0", "1")]
check("where GitHub's own tool is, it says whether GitHub built it", [a[0] for a in r] == [0, 1] and r[1][2] == [] and "GitHub says that it built this" in r[0][1] and "--signer-workflow labboy0276/OPlang/.github/workflows/release.yml" in open(f"{W}/gh").read() and "source-ref" not in open(f"{W}/gh").read(), r)
r = install("0.2.1", PATH=f"{NET}/gh:{NET}/bin:{os.environ['PATH']}", SIGNED="0", HELP="  --source-ref string", dir=f"{W}/signed0")
check("and that it was built from main, where it can say that", r[0] == 0 and "OPlang --source-ref refs/heads/main --signer-workflow" in open(f"{W}/gh").read(), r)
r = [install(newest=n, OPLANG_UPDATES=u) for n, u in (("0.2.1", "0.3.1-preview.12"), ("0.2.1", "0.2.1-preview.3"), ("0.2.1", "0.2.0"))]
check("a preview stays when the newest release is older", "goes back to that release" in r[0][1] and [a[2] for a in r] == [["0.3.1-preview.12"], ["0.2.1"], ["0.2.1"]], r)

def update(*args, newest="0.3.0", **env):
    """`oplang update` of a fresh copy: how it ends, what it says, which version is there then, and what Docker does."""
    shutil.copy(f"{W}/alone-built", f"{W}/installed/oplang")
    for n in ("images", "pull"): open(f"{W}/{n}", "w").close()
    r = installed("update", *args, path=f"{NET}/bin:{BIN}:{os.environ['PATH']}", NEWEST=at_github + newest, **env)
    now = subprocess.run([f"{W}/installed/oplang", "version"], capture_output=True, text=True).stdout.strip()
    return r[0], r[1], now, open(f"{W}/images").read() if os.path.exists(f"{W}/images") else ""
shutil.copy(f"{W}/installed/oplang", f"{W}/alone-built")
r = update(); check("oplang update puts the newest in its place, with its toolchain, and the old one goes", r[0] == 0 and r[2] == "oplang 0.3.0" and "oplang deploy" in r[1] and "rm example.com/oplang@sha256:1 example.com/both@sha256:2" in r[3] and "To begin" not in r[1], r)
r = update("0.2.1", MISSING="1"); check("back to an older one, and without a toolchain, none comes", r[0] == 0 and r[2] == "oplang 0.2.1" and not os.path.exists(f"{W}/pull"), r)
r = update("0.4.0"); check("when that goes wrong, the old one stays", r[0] == 1 and r[2] == "oplang 0.2.9", r)
r = [update(newest="0.2.9"), update("0.2.9")]; check("the same one is left alone", [(a[0], a[2]) for a in r] == [(0, "oplang 0.2.9")] * 2 and "it is the newest" in r[0][1] and "You have oplang 0.2.9 already." in r[1][1], r)
said = oplang("update")[0]; check("in the repository, git does that", "git pull" in said, said)
def at_terminal(**env):
    """What a person sees who runs something that needs the scripts, and what GitHub is asked."""
    if os.path.exists(f"{NET}/asked"): os.remove(f"{NET}/asked")
    main, screen = pty.openpty(); shutil.copy(f"{W}/alone-built", f"{W}/installed/oplang")
    p = subprocess.Popen([f"{W}/installed/oplang", "build", "site"], cwd=WORK, stdin=screen, stdout=screen, stderr=screen, env={"PATH": f"{NET}/bin:{BIN}:{os.environ['PATH']}", "HOME": HOME, "GIT": "128", **env}); os.close(screen); out = all_of(main, p); end = time.time() + 5
    newest = f"{HOME}/.local/share/oplang/newest"
    while time.time() < end and "NEWEST" in env and not (os.path.exists(newest) and env["NEWEST"].endswith("v" + (open(newest).read().strip() or "-"))): time.sleep(0.05)
    return bool(re.search("there is oplang .*, and this is 0.2.9", out.decode())), os.path.exists(f"{NET}/asked")
newest = f"{HOME}/.local/share/oplang/newest"
installed("build", "site", path=f"{NET}/bin:{BIN}:{os.environ['PATH']}"); check("where nobody looks, nothing asks for a newer one", not os.path.exists(newest))
off = at_terminal(OPLANG_NO_UPDATES="1"), at_terminal(CI="true"); check("nor when that is switched off", off == ((False, False),) * 2 and not os.path.exists(newest), off)
r = at_terminal(NEWEST=at_github + "0.3.0"), at_terminal(NEWEST=at_github + "0.3.0"); check("a person hears of it the next time, and GitHub is asked once a day", r == ((False, True), (True, False)), r)
seen = []
for there in ("0.2.9", "0.2.8", "0.1.99", "0.2.10", "1.0.0", "0.3.0", "x; id", ""): put(newest, there); seen.append(at_terminal()[0])
check("only of a newer one", seen == [False, False, False, True, True, True, False, False], seen)
for a, b, want in [("0.2.10", "0.2.9", 0), ("1.0.0", "0.9.9", 0), ("0.2.9", "0.2.9", 1), ("0.2.8", "0.2.9", 1), ("0.2.9", "0.2.9-preview.3", 0), ("0.2.8", "0.2.9-preview.3", 1), ("0.9.0", "1.0.0", 1), ("0.10.0", "0.9.9", 0)]:
    r = subprocess.run(["bash", "-c", f"{re.search('(?ms)^newer[(][)] {.*?^}', open(f'{REPOSITORY}/tool/alone.sh').read())[0]}; newer {a} {b}"]); check(f"{a} is {'' if want == 0 else 'not '}newer than {b}", r.returncode == want, r)

# ---- old versions of what a server has ----
server_sh = open(f"{REPOSITORY}/deploy/server.sh", encoding="utf-8").read(); parts = "\n".join(re.search(p, server_sh)[0] for p in (r"(?m)^say\(\) .*$", r"(?m)^newer\(\) .*$", r"(?ms)^closed_caddy=.*?^\}"))
def outdated(caddy, postgres="", apt=True):
    r = subprocess.run(["bash", "-euo", "pipefail", "-c", f"has() {{ {'true' if apt else 'false'}; }}\n{parts}\noutdated \"$1\" \"$2\"", "_", caddy, postgres], capture_output=True, text=True); return r.returncode, r.stdout + r.stderr
last = re.search("(?m)^closed_caddy=(.*)$", server_sh)[1]; lines = re.search("(?m)^closed_postgres='(.*)'$", server_sh)[1].split()
r = [outdated(*a) for a in ((f"v{last} h1:x", ""), (f"{last}", lines[0]), ("v99.0.0", f"{lines[-1]} (Debian {lines[-1]}-1)"), ("(devel)", "19beta1"), ("", ""), (last, "99.0"))]
check("a server with the newest of all hears nothing", r == [(0, "")] * 6, r)
r = outdated("v2.9.1 h1:x", lines[1].split(".")[0] + ".1 (Ubuntu 1)")
check("one with an old Caddy and Postgres does, and that is no reason to stop", r[0] == 0 and f"has Caddy 2.9.1, and version {last} closed" in r[1] and f".1, and version {lines[1]} closed" in r[1] and r[1].count("apt upgrade") == 2, r)
r = outdated(last, "11.22", apt=False), outdated("2.9", "", apt=False)
check("also one that nobody looks after any more", "nobody closes security holes in Postgres 11 any more" in r[0][1] and "dnf upgrade" in r[1][1], r)

# ---- which version comes next ----
TAGS = f"{WORK}/tags"; os.makedirs(TAGS); git("init", at=TAGS); git("commit", "--allow-empty", "-m", "x", at=TAGS)
following = lambda *a: subprocess.run([f"{REPOSITORY}/.github/release.sh", "number", *a], cwd=TAGS, capture_output=True, text=True).stdout.strip()
got = [following("repairs"), following("preview", "4")]
for t in ("v0.1.0", "v0.9.0", "v0.10.2", "v0.10.3-preview.8", "vx", "v9"): git("tag", t, at=TAGS)
got += [following("repairs"), following("new"), following("preview", "9"), following("x")]
check("which version comes next", got == ["0.1.0", "0.1.0-preview.4", "0.10.3", "0.11.0", "0.10.3-preview.9", ""], got)

# ---- putting the files there, also when that breaks off and runs again ----
OUT = f"{WORK}/release"; put(f"{OUT}/files/a", "a"); put(f"{OUT}/files/b", "b"); put(f"{OUT}/files/SHA256SUMS", "1  a\n")
put(f"{OUT}/gh", """#!/bin/bash
echo "$*" >>"$OUT/did"
case "$1 $2" in "$BAD") exit 1 ;; "release view") [ -n "$THERE" ] && echo "$THERE" ;; "release download") echo "$SUMS" ;; "release list") echo old ;; esac
""", 0o755)
def publishing(version, there="", bad="none", sums="1  a"):
    put(f"{OUT}/did", ""); r = subprocess.run([f"{REPOSITORY}/.github/release.sh", "publish", version, "files"], cwd=OUT, capture_output=True, text=True, env={"PATH": f"{OUT}:{os.environ['PATH']}", "OUT": OUT, "THERE": there, "SUMS": sums, "BAD": bad, "GITHUB_SHA": "abc"})
    return r.returncode, [l for l in open(f"{OUT}/did").read().splitlines() if not l.startswith(("release view", "release list"))]
got = publishing("1.0.0-preview.2"), publishing("1.0.0", "true"); anew = "release create v1.0.0 files/SHA256SUMS files/a files/b --target abc"
check("a release is made once, and finished when it was not", got[0][0] == got[1][0] == 0 and got[0][1][0].startswith("release create v1.0.0-preview.2 files/SHA256SUMS files/a files/b --target abc") and "--prerelease" in got[0][1][0] and got[1][1][0] == "release delete v1.0.0 --yes" and got[1][1][1].startswith(anew) and [g[1][-1] for g in got] == ["release delete old --cleanup-tag --yes"] * 2, got)
got = publishing("1.0.0", "false"), publishing("1.0.0", "false", sums="2  a")
check("what is out never changes", got[0][0] == 0 and got[1][0] == 1 and [len(g[1]) for g in got] == [2, 1] and not re.search("create|upload|edit|clobber|delete v", str(got)), got)

got = [publishing("1.0.0", there, bad) for there, bad in (("true", "release delete"), ("true", "release create"), ("", "release create"), ("false", "release download"))]
check("and what goes wrong there is seen", [end != 0 for end, _ in got] == [True] * 4 and [len(did) for _, did in got] == [1, 2, 1, 1], got)

# ---- putting the toolchain there ----
# A storage that loses what it was given, as often as `bad` says, and a clock that only writes down.
PUSH = f"{WORK}/push"; os.makedirs(PUSH)
put(f"{PUSH}/docker", """#!/bin/bash
[ "$1" != version ] || { echo amd64; exit; }
echo "$*" >>"$PUSH/did"; [ "$1" = build ] && exit
n=$(cat "$PUSH/bad"); [ "$n" = 0 ] || { echo $((n - 1)) >"$PUSH/bad"; echo half; echo "unknown blob" >&2; exit 1; }
case $* in *inspect*) echo "sha256:$(printf 'a%.0s' {1..64})" ;; esac
""", 0o755)
put(f"{PUSH}/sleep", '#!/bin/bash\necho "sleep $1" >>"$PUSH/did"\n', 0o755)
def putting(step, bad):
    put(f"{PUSH}/bad", str(bad)); put(f"{PUSH}/did", "")
    r = subprocess.run([f"{REPOSITORY}/.github/release.sh", step, "1.2.3"], cwd=WORK, capture_output=True, text=True, env={"PATH": f"{PUSH}:{os.environ['PATH']}", "PUSH": PUSH, "REGISTRY": "a.example/op"})
    return r, [" ".join(l.split()[:2]) for l in open(f"{PUSH}/did").read().splitlines()]
r, did = putting("image", 0); check("the toolchain is put there", r.returncode == 0 and did == ["build -q", "push -q"] * 2, (r, did))
r, did = putting("image", 2); check("what GitHub's storage loses is sent again", r.returncode == 0 and did == ["build -q", "push -q", "sleep 10", "push -q", "sleep 20", "push -q", "build -q", "push -q"], (r, did))
r, did = putting("image", 99); check("but not forever", r.returncode == 1 and did == ["build -q", *sum([["push -q", f"sleep {n}"] for n in (10, 20, 40, 80)], []), "push -q"], (r, did))
r, did = putting("join", 1); check("one of both kinds", r.returncode == 0 and r.stdout == "".join(f"{n}=a.example/{to}@sha256:{'a' * 64}\n" for n, to in (("image", "op"), ("both", "op-both"))) and did.count("sleep 10") == 1, (r, did))

finish("checks of ./oplang")
