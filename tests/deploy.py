"""Puts a site on a throwaway server with the real ./oplang deploy, and looks at
what became of it. Usage: deploy.py new|used|backups|move|programs, from tests/deploy.sh. The new
server has nothing on it. The others have Postgres and Caddy. For `move` and `programs` there are two."""
import glob, gzip, http.client, json, os, pty, re, select, signal, socket, ssl, subprocess, sys, threading, time, urllib.parse as U
from concurrent.futures import ThreadPoolExecutor
from client import check, finish, until

SERVER, SECOND, BUILT, W = os.environ["SERVER"], os.environ["SECOND"], os.environ["CARGO_TARGET_DIR"], "/tmp/deploy"
SHOP, OTHER = "shop.internal", "a-shop-with-quite-a-long-name.other.internal"
MOTTO, KEY = "It\"s \\ $HOME `id` #1 100% é", "a-key-that-signs-links"
def put(path, text, mode=0o644):
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w") as f: f.write(text)
    os.chmod(path, mode)
# This is in the container of the toolchain already, so `docker run` only has to
# run the compiler. What it builds stays for the next time, and for the other half.
put(f"{W}/bin/docker", f"""#!/bin/bash
case "$1 $*" in
  image*Architecture*) dpkg --print-architecture ;;
  run*) until [[ $1 = oplang || $1 = oplang-both ]]; do case $1 in *:/out) ln -sfn "${{1%:/out}}" /out ;; esac; shift; done; shift; exec flock {BUILT}/lock oplang "$@" ;;
esac
""", 0o755)
# A computer whose clock is wrong sends files with that date.
put(f"{W}/bin/tar", """#!/bin/bash
[[ -z "${CLOCK:-}" || $* = *-x* ]] || set -- --mtime="$CLOCK" "$@"
exec /usr/bin/tar "$@"
""", 0o755)
put(f"{W}/key", open("/k/key").read(), 0o600)
put("/root/.ssh/config", f"Host *\n  IdentityFile {W}/key\n  StrictHostKeyChecking accept-new\n  LogLevel ERROR\n", 0o600)
put(f"{W}/site/site.opl", open("tests/server/site.opl", encoding="utf-8").read())
os.makedirs(f"{BUILT}/site", exist_ok=True); os.symlink(f"{BUILT}/site", f"{W}/site/.oplang")
# ssh passes the language of a computer on, and these two the server does not know. The second one is what a Mac says.
COMMAND, ENV = ["/w/oplang", "deploy"], {**os.environ, "PATH": f"{W}/bin:{os.environ['PATH']}", "CURL_CA_BUNDLE": f"{W}/root.crt", "LANG": "nl_NL.UTF-8", "LC_CTYPE": "UTF-8"}
# Whether the server has the packages of Debian. Otherwise it has those of Red Hat.
APT = True
# One line for all questions. It stays open: when it closes just as the next one comes, ssh adds a message of its own to the answer.
LINE = ["-o", "ControlMaster=auto", "-o", f"ControlPath={W}/line-%r-%h", "-o", "ControlPersist=yes"]

# Nothing here takes that long. So whatever hangs is an error, and says where.
LONG = 1200
def deploy(site=SHOP, settings=None, who="root", **more):
    """What it says, and how it ends."""
    if settings is not None: put(f"{W}/site/.env.{site}", settings)
    r = subprocess.run([*COMMAND, f"{who}@{SERVER}", site, "site"], cwd=W, capture_output=True, text=True, stdin=subprocess.DEVNULL, env={**ENV, **more}, timeout=LONG)
    return r.stdout + r.stderr, r.returncode
def oplang(*args, typed="", at=W, **more):
    """Another command of ./oplang, and what someone types: what it says, and how it ends."""
    r = subprocess.run(["/w/oplang", *args], cwd=at, capture_output=True, text=True, input=typed, env={**ENV, **more}, timeout=LONG)
    return r.stdout + r.stderr, r.returncode
def begin(line, *args, typed=""):
    """One that goes on while something else happens, and what it says up to this line."""
    p = subprocess.Popen(["/w/oplang", *args], cwd=W, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, env=ENV, start_new_session=True)
    late = threading.Timer(LONG, p.kill); late.daemon = True; late.start()
    p.stdin.write(typed); p.stdin.close(); said = ""
    while line not in (told := p.stdout.readline()) and told: said += told
    return p, said + told
def rest(p):
    """What it says after that, and how it ends."""
    said = p.stdout.read(); return said, p.wait()
def there(command, away=False, at=SERVER, **k):
    """What a command says on the server. `away`: the server may be gone just now."""
    r = subprocess.run(["ssh", *LINE, f"root@{at}", command], capture_output=True, text=True, **{"timeout": LONG, **k}); said = (r.stdout + r.stderr).strip()
    # 255 is ssh itself. What it says then is not what the command said, so nothing after this would mean anything.
    if r.returncode == 255 and not away: print("FAIL the server cannot be reached:", said[:300], flush=True); sys.exit(1)
    return said
def copied(said):
    """The lines of the server as someone copies them, without its name in front."""
    return re.sub(r"^root@\S+: ", "", said, flags=re.M)
def names(all):
    """From now on, these lead to the server."""
    with open("/etc/hosts", "a") as f: f.write(f"{SERVER} {all}\n")
    there(f"echo '127.0.0.1 {all}' >>/etc/hosts")
def wait_at(name, what):
    """This command on the server now waits for `go` when it is about that."""
    there(f"rm -f /root/go-{name}; cat >/usr/local/bin/{name}; chmod 755 /usr/local/bin/{name}", input=f"#!/bin/sh\ncase $* in *'{what}'*) for n in $(seq 200); do [ ! -e /root/go-{name} ] || break; sleep 0.1; done ;; esac\nexec /usr/bin/{name} \"$@\"\n")
# What stands in for the command stays, and lets everything through from now on. If it went, it could be gone just when something has started it.
def go(name): there(f"touch /root/go-{name}")
def cut(name, what):
    """This command on the server fails when it is about that, and what it was for breaks off there."""
    there(f"cat >/usr/local/bin/{name}; chmod 755 /usr/local/bin/{name}", input=f"#!/bin/sh\ncase $* in *'{what}'*) echo cut off >&2; exit 1 ;; esac\nPATH=/usr/sbin:/usr/bin; exec {name} \"$@\"\n")
def half(*args, files={}, more=[], at=SERVER, deaf=False):
    """The server's half, with these files next to it. What it says, and its code. With `deaf`, nobody listens, as when the line broke."""
    d = there("mktemp -d /var/tmp/oplang.XXXXXXXXXX", at=at)
    subprocess.run(["scp", "-q", *glob.glob("deploy/*"), *more, f"root@{at}:{d}"], check=True)
    for name, text in files.items(): there(f"cat >{d}/{name}", input=text, at=at)
    return there(f"bash {d}/server.sh {' '.join(args)} 2>&1{' | true' if deaf else ''}; echo code $?; rm -rf {d}", at=at)
def reboot():
    # In a container, the first process is another one. In a virtual machine, it can have begun after just as long, but Linux is another one.
    born = there(which := "cut -d' ' -f22 /proc/1/stat; cat /proc/sys/kernel/random/boot_id"); there("systemctl reboot", away=True); LINE.clear()
    if not until(lambda: re.fullmatch(r"\d+\n[0-9a-f-]{36}", now := there(which, away=True)) and now != born, 60): raise RuntimeError("The server did not start again.")
    there("systemctl is-system-running --wait")
def theirs():
    """What a site says that is not from `deploy`."""
    c = http.client.HTTPConnection(SERVER, timeout=9); c.request("GET", "/", headers={"Host": "near"}); return c.getresponse().read()
THEIRS = 'near.internal, http://near {\n\trespond "near"\n}\n'
# A program that is not one of ours. It says what it was asked to do.
SERVES = """#!/usr/bin/perl
use Socket; print STDERR "asked: @ARGV.\\n"; exit if $ARGV[0] ne "serve"; open my $s, "+<&=0" or die; socket my $n, PF_UNIX, SOCK_DGRAM, 0;
sub wants { send $n, $_[0], 0, sockaddr_un($ENV{NOTIFY_SOCKET}) } ALSO; wants("READY=1");
while (1) { accept my $c, $s or next; while (<$c>) { last if /^\\r?$/ } print $c "HTTP/1.1 200 x\\r\\nContent-Length: 0\\r\\nConnection: close\\r\\n\\r\\n"; close $c }
"""
def trust(): put(f"{W}/root.crt", there("cat /var/lib/caddy/.local/share/caddy/pki/authorities/local/root.crt") + "\n")
def ask(path, method="GET", form=None, cookie="", site=SHOP, keep=None, headers={}, at=None):
    """A visitor, who only trusts the certificate if it is right."""
    c = keep or line(site, at)
    c.request(method, path, form and U.urlencode(form), {"Cookie": cookie, "Accept-Encoding": "gzip", **headers, **({"Content-Type": "application/x-www-form-urlencoded"} if form else {})})
    r = c.getresponse(); body = r.read()
    if not keep: c.close()
    return r.status, body, r
def line(site=SHOP, at=None):
    c = http.client.HTTPSConnection(site, timeout=30, context=ssl.create_default_context(cafile=f"{W}/root.crt"))
    # Otherwise the name says which server it is.
    if at: c._create_connection = lambda to, *more: socket.create_connection((at, to[1]), *more)
    return c
def motto(site=SHOP, at=None):
    try: return json.loads(ask("/motto", site=site, at=at)[1])["motto"]
    except (OSError, ValueError, http.client.HTTPException) as e: return repr(e)
def gone(site=SHOP): return until(lambda: "SSL" in motto(site))
def ann():
    """Signs her up, and gives her cookie."""
    return ask("/register", "POST", ANN)[2].getheader("set-cookie", "").split(";")[0]
def back(): return ask("/login", "POST", ANN)[2].getheader("set-cookie", "").split(";")[0]
ANN = {"email": "ann@example.com", "password": "correct horse"}
def guess(whose, headers={}, **k):
    """Someone who tries a password. Each visitor can do that 10 times for the same account."""
    return ask("/login", "POST", {"email": f"{whose}@example.com", "password": "wrong horse"}, headers=headers, **k)[0]
def current(site=SHOP): return there(f"readlink /opt/oplang/{site}/current")
def remains(site):
    """All that is there of a site, and of others whose names begin like that."""
    name = site.replace(".", "_")
    return there(f"getent passwd | grep -E '^op[abw]?_{name}'; ls -d /opt/oplang/{site} /etc/caddy/oplang/{site} /etc/systemd/system/*oplang-{site}* /etc/systemd/system/*/oplang-{site}* /etc/systemd/system/oplang-{{backup,open}}* /var/cache/oplang/{site} /var/lib/caddy/.local/share/caddy/certificates/*/{site} /var/tmp/oplang.* 2>/dev/null; systemctl list-units --all --plain --no-legend 'oplang-{site}*' 'oplang-backup-{site}*'; cd /; runuser -u postgres -- psql -tAc \"select datname from pg_database where datname ~ '^op_{name}' union all select rolname from pg_roles where rolname ~ '^op_{name}'\"; for each in ident_file hba_file; do grep -h op_{name} $(runuser -u postgres -- psql -tAc \"show $each\"); done")
def saved(site, when="last"):
    """What the copies have in them that `remove` or `restore` made here."""
    return [gzip.open(f"{W}/{n}", "rt", encoding="utf-8").read() for n in sorted(os.listdir(W)) if n.startswith(f"{site}-") and n.endswith(f"-{when}.sql.gz")]
def advice(about):
    """Does what SERVER.md says there, with the names of this site."""
    row = next(l for l in open("SERVER.md", encoding="utf-8") if l.startswith(f"| {about}"))
    return "\n".join(there(c.replace("example.com", SHOP).replace("example_com", SHOP.replace(".", "_"))) for c in re.findall("`([^`]{9,})`", row.split(" | ")[1])).strip()
def closed(name): return there(f"for how in http://127.0.0.1:2019 '--unix-socket /var/lib/caddy/admin.sock http://localhost'; do runuser -u {name} -- curl -s -m 5 $how/config/; echo $?; done; runuser -u {name} -- flock -n /run/oplang-deploy.lock true 2>/dev/null; echo $?") == "7\n7\n66"
def sql(query, at=SERVER, db="op_shop_internal", who="postgres"): return there(f"cd /; runuser -u {who} -- psql -d {db} -tA -c \"{query}\"", at=at)
def connections(): return sql("select current_setting('max_connections'), rolconnlimit from pg_roles where rolname = 'op_shop_internal'")
def answers(port):
    try: socket.create_connection((SERVER, port), 3).close(); return True
    except OSError: return False

def new():
    # ---- a server that will not do, and settings that are missing ----
    ports = lambda: {int(l.split()[1].split(":")[1], 16) for l in there("cat /proc/net/tcp /proc/net/tcp6").splitlines() if l.split()[3] == "0A"}
    # ssh is there before the server has started everything else, such as the name service of Ubuntu.
    check("the server has started", until(lambda: there("systemctl is-system-running", away=True).endswith(("running", "degraded")), 60), there("systemctl list-jobs"))
    first = ports()
    there("systemd-run -q --unit other perl -MIO::Socket::INET -e 'IO::Socket::INET->new(Listen => 5, LocalPort => 80) and sleep 1000'"); until(lambda: 80 in ports())
    said, code = deploy()
    check("another web server stays alone", code == 1 and "already answers on port 80" in said and "Checking" not in said, said)
    there("systemctl stop other")
    said, code = deploy()
    check("says what is missing, and where to put it", code == 1 and "APP_MOTTO is required" in said and "APP_LINK_KEY is required" in said and f"site/.env.{SHOP}" in said, said)
    check("and changes nothing until it is there", "none" in there("command -v caddy psql || echo none"))

    # ---- a first time that breaks off while Postgres gets its settings ----
    cut("systemctl", "restart postgresql"); first_settings = f"APP_MOTTO='{MOTTO}'\nAPP_LINK_KEY={KEY}\n"; said, code = deploy(settings=first_settings)
    check("a first time can break off while Postgres gets ready", code == 1 and "this did not work: systemctl restart postgresql" in said and there("ls /opt/oplang/.postgres") == "/opt/oplang/.postgres", said)
    # As if it had broken off earlier still, with half a place for databases. Only the relatives of Red Hat do that part here.
    if not APT: there("systemctl stop postgresql; rm -rf /var/lib/pgsql/data/global; : >/opt/oplang/.postgres")
    there("rm /usr/local/bin/systemctl")

    # ---- the first time ----
    there("mkdir /var/tmp/oplang.aaaaaaaaaa /var/tmp/oplang.bbbbbbbbbb && touch -d '2 days ago' /var/tmp/oplang.aaaaaaaaaa")
    said, code = deploy(settings=f"# mine\nAPP_MOTTO='{MOTTO}'\nAPP_LINK_KEY={KEY}\nPORT=1\nLD_PRELOAD=/x.so\nOP_JOBS_LATER=1\n")
    check("what a broken line left behind goes, and what someone is just sending stays", there("ls -d /var/tmp/oplang.*; rmdir /var/tmp/oplang.bbbbbbbbbb") == "/var/tmp/oplang.bbbbbbbbbb")
    check("the next one finishes that", there("ls /opt/oplang/.postgres").endswith("No such file or directory") and there("ls -d /var/lib/pgsql/data.unfinished.* 2>/dev/null | wc -l") == str(int(not APT)), (said, there("ls -a /opt/oplang /var/lib/pgsql")))
    check("runs, and says what is left to do", code == 1 and "Could not resolve host" in said and f"an A record for {SHOP}" in said and SERVER in said, said)
    check("some things are not for the file", all(f"{n} in .env.shop.internal is left out" in said for n in ("PORT", "OP_JOBS_LATER")) and "line 5: this is left out" in said, said)
    # This time from a computer with the wrong date: what it sends looks older than a day at once.
    trust(); os.remove(f"{W}/site/.env.{SHOP}"); said, code = deploy(CLOCK="2 days ago")
    check("online, but not known everywhere yet", code == 0 and "is online. This computer does not know the address yet" in said and "Installing" not in said, said)
    numbers = lambda v: [int(n) for n in v.split(".")]; caddy = there("caddy version").split()[0].lstrip("v"); last = re.search("(?m)^closed_caddy=(.*)$", open("/w/deploy/server.sh", encoding="utf-8").read())[1]
    check("it says when Caddy is older than the last one that closed a hole", (f"this server has Caddy {caddy}, and version {last}" in said) == (numbers(caddy) < numbers(last)), (caddy, last, said))
    check("also from a computer whose clock is behind", "No such file" not in said and there("ls -d /var/tmp/oplang.* 2>/dev/null | wc -l") == "0", said)
    names(f"{SHOP} www.{SHOP}")
    check("every character arrives, and stays without a file", motto() == MOTTO, motto())
    said, code = deploy(settings="APP_MOTTO=One\n", CLOCK="2 hours")
    check("the next time it is an update, and a clock that is ahead does not matter either", code == 0 and f"https://{SHOP} is online.\n" in said and "in the future" not in said, said)
    check("what is not in the file stays", there(f"cat /opt/oplang/{SHOP}/current/settings") == f'APP_LINK_KEY="{KEY}"\nAPP_MOTTO="One"' and motto() == "One")

    # ---- what visitors get ----
    status, page, r = ask("/")
    check("a page, made smaller", status == 200 and r.getheader("content-encoding") == "gzip" and page[:2] == b"\x1f\x8b", r.getheaders())
    check("always with HTTPS", r.getheader("strict-transport-security") == "max-age=2592000", r.getheaders())
    c = http.client.HTTPConnection(SHOP, timeout=9); c.request("GET", "/a?b=1"); r = c.getresponse()
    check("also for who types http", (r.status, r.getheader("location")) == (308, f"https://{SHOP}/a?b=1"), (r.status, r.getheaders()))
    status, _, r = ask("/a?b=1", site=f"www.{SHOP}")
    check("and for who types www", (status, r.getheader("location")) == (301, f"https://{SHOP}/a?b=1"), (status, r.getheaders()))
    # A name server that does not answer just now is no reason to take that away.
    there(f"cp /etc/hosts /root/hosts.was; sed 's/ www.{SHOP}//' /root/hosts.was >/etc/hosts"); said, code = deploy(); there("cat /root/hosts.was >/etc/hosts")
    check("nor does that go away while the server cannot look the name up", code == 0 and f"cannot find out right now where www.{SHOP} leads" in said and ask("/a", site=f"www.{SHOP}")[0] == 301, said)
    cookie = ann()
    check("people can sign up and save something", ask("/notes", "POST", {"body": "x"}, cookie)[:2] == (200, b"1") and ask("/notes", cookie=cookie)[1] == b"1")
    check("Caddy says who the visitors are", "OP_PROXIES" not in there(f"journalctl -u 'oplang-{SHOP}@*' -o cat"))

    # ---- how safe it is ----
    name, place = "op_shop_internal", current(); user, spare, unit = f"op{place}_shop_internal", f"op{'ab'[place == 'a']}_shop_internal", f"oplang-{SHOP}@{place}"
    check("the program and others cannot read the settings", all(there(f"runuser -u {who} -- cat /opt/oplang/{SHOP}/current/settings /opt/oplang/{SHOP}/current/own").count("Permission denied") == 2 for who in (user, spare, "caddy", "nobody")))
    check("only the site itself can run its program, and it cannot change it", there(f"stat -L -c '%a %U %G' /opt/oplang/{SHOP}/current/app") == f"750 root {user}")
    check("nor can they be found elsewhere", there(f"grep -rl {KEY} /etc /var/log /run /tmp /var/tmp; journalctl -o cat | grep -c {KEY}; systemctl show 'oplang-{SHOP}@*' | grep -c {KEY}") == "0\n0")
    check("nothing is left of what was sent", there("ls -d /var/tmp/oplang.*").endswith("No such file or directory"))
    knock = lambda who: there(f"runuser -u {who} -- curl -s -m 5 --unix-socket /run/oplang/{name}.{current()} http://x/motto; echo ' '$?; runuser -u {who} -- rm -f /run/oplang/{name}.{current()} 2>&1 | grep -c denied")
    check("only Caddy gets to the program, and nobody can take its place", knock("caddy") == '{"motto":"One"} 0\n1' and knock(user) == knock("nobody") == "7\n1", (knock("caddy"), knock(user), knock("nobody")))
    check("nothing else can be reached", ports() - first == {80, 443, 5432} and not answers(5432), (first, ports()))
    pid = there(f"systemctl show -p MainPID --value {unit}")
    check("it is a user of its own, without rights", there(f"stat -c %U /proc/{pid}; grep -E 'CapEff|NoNewPrivs|Seccomp:' /proc/{pid}/status | cut -f2 | tr '\\n' ' '") == f"{user}\n0000000000000000 1 2")
    check("which is another one than the version before, so that one cannot look into this one", "Permission denied" in there(f"runuser -u {spare} -- cat /proc/{pid}/environ") and "Permission denied" in there(f"runuser -u {spare} -- {f'/opt/oplang/{SHOP}/{place}/app'} check"))
    score = there(f"systemd-analyze security {unit} --no-pager | tail -1")
    check("systemd finds little to complain about", float((re.search(r"([\d.]+) OK", score) or [0, "10"])[1]) < 2.5, score)
    check("nor does any program get at the settings of Caddy, or keep others from updating", closed(user))
    mb = int(there("cat /proc/meminfo").split()[1]) // 1024; most = sorted((100, mb // 20, 1000))[1]
    check("Postgres takes as many connections as fit, and not all of them from one site", connections() == f"{most}|{most * 3 // 4}", connections())
    memory = sql("select string_agg(pg_size_bytes(current_setting(name)) / 1048576 || ' ' || name, ', ' order by name) from pg_settings where name in ('shared_buffers', 'effective_cache_size', 'work_mem', 'maintenance_work_mem')")
    fits = lambda least, n, top: sorted((least, n, top))[1]
    check("and uses the memory that the server has", memory == f"{mb // 2} effective_cache_size, {fits(64, mb // 16, 1024)} maintenance_work_mem, {fits(128, mb // 8, 8192)} shared_buffers, {max(4, mb // most // 4)} work_mem", memory)
    gets_in = lambda who: sql("select 1", who=who, db=f"'user={name} dbname={name}'") == "1"
    check("nobody else gets into its database", sql("select has_database_privilege('public', 'op_shop_internal', 'connect')") == "f" and [gets_in(w) for w in (name, user, spare, "nobody", "caddy")] == [True] * 3 + [False] * 2)

    # ---- a second site, with a database that was there already, by someone who is not root ----
    names(OTHER)
    there("cd /; runuser -u postgres -- psql -qc \"create role mine login password 'a b'\" -c 'create database mine owner mine'")
    # The Postgres of Red Hat takes no passwords, unless someone says so.
    if not APT: there("sed -i '1i host mine mine 127.0.0.1/32 scram-sha-256' /var/lib/pgsql/data/pg_hba.conf; systemctl reload postgresql")
    there(f"useradd -m -s /bin/bash -G {'sudo' if APT else 'wheel'} ann && echo ann:hunter2 | chpasswd && cp -r /root/.ssh /home/ann/ && chown -R ann /home/ann/.ssh")
    said, code = deploy(OTHER, f"APP_MOTTO=Other\nAPP_LINK_KEY={KEY}\nDATABASE_URL=postgres://mine:a%20b@127.0.0.1/mine\nOP_BACKUP=s3:http://127.0.0.1:9/x\nOP_BACKUP_KEY={'k' * 64}\n", "ann")
    check("sudo wants a password that nobody can type", code == 1 and "sudo wants your password" in said and "Checking" not in said, said)
    # In a terminal, on a computer that was never there and has no key for it.
    put("/root/.ssh/config", f"Match user ann\n  PubkeyAuthentication no\n  StrictHostKeyChecking ask\n  UserKnownHostsFile {W}/known\nMatch all\n" + open("/root/.ssh/config").read(), 0o600)
    pid, tty = pty.fork()
    if pid == 0: os.chdir(W); os.execvpe(COMMAND[0], [*COMMAND, f"ann@{SERVER}", OTHER, "site"], ENV)
    said, last, asked = "", "", []
    # Building the program says nothing, and takes minutes when nothing of it is there yet.
    while select.select([tty], [], [], 900)[0]:
        try: part = os.read(tty, 9999).decode(errors="replace")
        except OSError: break
        said += part; last += part
        for question, answer in ((r"\(yes/no.*\? $", "yes"), ("password.*: $", "hunter2")):
            if re.search(question, last, re.I): os.write(tty, f"{answer}\n".encode()); last = ""; asked.append(answer)
    os.close(tty); code = os.waitstatus_to_exitcode(os.waitpid(pid, 0)[1])
    check("in a terminal someone can, once to get in and once for sudo", code == 0 and asked == ["yes", "hunter2", "hunter2"] and f"https://{OTHER} is online." in said, said)
    check("backups of a database that is somewhere else are not its job, and it says so", "OP_BACKUP does nothing here" in said and "Installing" not in said, said)
    check("two sites side by side", (motto(), motto(OTHER)) == ("One", "Other"))
    users = there("getent passwd | grep -o '^op[ab]\\?_[^:]*'").split()
    check("each with users of its own", len(users) == 6 and max(map(len, users)) <= 32 and [gets_in(w) for w in users].count(True) == 3 and there(f"id -nu $(stat -c %u /proc/$(systemctl show -p MainPID --value oplang-{OTHER}@a))") in users, users)
    check("and its own database", there("cd /; runuser -u postgres -- psql -tAc \"select string_agg(datname, ' ' order by datname) from pg_database where datname ~ '^(op_|mine)'\"; runuser -u postgres -- psql -d mine -tAc 'select count(*) from note'") == "mine op_shop_internal\n0")

    check("the log", f"Listening on /run/oplang/{name}." in advice("Read the log"))
    # This app has no admins.
    check("a look into the database", advice("Look into the database") == "" and 'column "admin" of relation "user" does not exist' in advice("Make someone the first admin"))

    # ---- the server starts again ----
    reboot()
    check("a restart of the server brings everything back", until(lambda: (motto(), motto(OTHER)) == ("One", "Other"), 40) and ask("/notes", cookie=cookie)[1] == b"1", (motto(), motto(OTHER)))
    check("only one of each", sorted(re.findall(r"oplang-\S+@[ab]\.(\w+)", there("systemctl list-units --no-legend 'oplang-*@*'"))) == ["service"] * 2 + ["socket"] * 2, there("systemctl list-units --no-legend 'oplang-*'"))
    said = advice("Take the site offline")
    check("one site can go offline, and the other stays", gone() and motto(OTHER) == "Other", (said, motto(), motto(OTHER)))
    said, code = deploy()
    check("and comes back with all it had", code == 0 and motto() == "One" and ask("/notes", cookie=cookie)[1] == b"1", said)
    there("echo nonsense >/etc/caddy/oplang/other"); said, code = deploy(f"www.{SHOP}", f"APP_MOTTO=Three\nAPP_LINK_KEY={KEY}\n")
    there("rm /etc/caddy/oplang/other; systemctl reload caddy")
    check("www. still leads to the site when Caddy refuses", code == 1 and "does not take the new site" in said and ask("/a", site=f"www.{SHOP}")[0] == 301, said)
    said, code = deploy(f"www.{SHOP}")
    check("www. can become a site of its own", code == 0 and (motto(), motto(f"www.{SHOP}")) == ("One", "Three"), said)

    # ---- taking sites off ----
    root = f"root@{SERVER}"
    said, code = oplang("remove", root, OTHER, typed="yes\n")
    check("nothing goes without its name", code == 1 and "nothing has changed" in said and motto(OTHER) == "Other", said)
    said, code = oplang("remove", root, OTHER, typed=f"{OTHER}\n")
    check("a database that is not from `deploy` stays", code == 0 and "Those are only its settings" in said and gone(OTHER) and sql("select count(*) from note", db="mine") == "0", said)
    said, code = oplang("remove", root, SHOP, typed=f"{SHOP}\n")
    check("and the one with www. goes on", motto(f"www.{SHOP}") == "Three" and code == 0 and gone() and "there is no" in oplang("backup", root, SHOP)[0], said)

    # ---- which breaks off, again and again ----
    off = lambda site: oplang("remove", root, site, typed=f"{site}\n")
    def small(site, id="1", settings=""): half("put", site, id, files={"app": SERVES.replace("ALSO", ""), "settings": settings, "stores": ""})
    # Their owner makes the rows, or could not save them.
    fill = lambda name: sql(f"set role {name}; create table kept as select generate_series(1, 500) n", db=name)
    whole = lambda site: [t.count("\n499\n500\n\\.\n") for t in saved(site)]
    small("part.internal"); fill("op_part_internal"); ends = []
    # Someone is looking into its database, and that does not end with the database.
    there("systemd-run -q --uid op_part_internal sh -c 'sleep 999 | psql'")
    for command, what in (("runuser", "drop database"), ("runuser", "drop role"), ("mv", "pg_ident.conf"), ("rm", "part.internal/current"), ("rm", "-rf /var/cache"), ("userdel", "opa_part")):
        cut(command, what); said, code = off("part.internal"); there(f"rm /usr/local/bin/{command}")
        if code != 1 or "cut off" not in said or "some of part.internal can still be on the server, so run this again." not in said or "any more" in said: ends.append((command, what, said))
    said, code = off("part.internal")
    check("taking a site off can break off anywhere, and gets to its end the next time", ends == [] and code == 0 and remains("part.internal") == "", (ends[:1], said, remains("part.internal")))
    check("with a copy of all that it had, from before the first time", whole("part.internal")[:1] == [1], whole("part.internal"))
    # Older versions left this when a site had got a DATABASE_URL, and took the program off.
    sql("create role op_kept_internal login", db="postgres"); sql("create database op_kept_internal owner op_kept_internal", db="postgres"); fill("op_kept_internal")
    there("systemctl stop postgresql"); told = half("save", "kept.internal", "before"); said, code = off("kept.internal"); there("systemctl start postgresql")
    check("a Postgres that does not answer is not one that has nothing", told.endswith("code 1") and code == 1 and "does not say whether there is a database op_kept_internal" in said and "any more" not in said and sql("select count(*) from kept", db="op_kept_internal") == "500", (told, said))
    said, code = off("kept.internal")
    check("a database that no program uses only goes with a copy, and not in silence", code == 0 and "no program uses the database op_kept_internal any more" in said and whole("kept.internal") == [1] and remains("kept.internal") == "", (said, remains("kept.internal")))
    small("far.internal"); fill("op_far_internal"); small("far.internal", "2", 'DATABASE_URL="postgres://x@192.0.2.1/x"\n'); said, code = off("far.internal")
    check("nor does one from before a site had another", code == 0 and "in a DATABASE_URL, that one stays" in said and whole("far.internal") == [1] and remains("far.internal") == "", (said, remains("far.internal")))

def used():
    # ---- what is there already stays ----
    # A firewall that speaks Dutch to who does, as with the language packs of Ubuntu.
    if APT: there("ufw allow 22/tcp; ufw --force enable; mkdir -p /usr/share/locale/nl/LC_MESSAGES; ln -s /usr/share/ufw/messages/nl.mo /usr/share/locale/nl/LC_MESSAGES/ufw.mo")
    mine = "# mine\n" + THEIRS; there("cat >/etc/caddy/Caddyfile; systemctl reload caddy", input=mine)
    said, code = deploy(settings=f"APP_MOTTO=One\nAPP_LINK_KEY={KEY}\n")
    check("not while every program can change what Caddy does", code == 1 and "every program on this server" in said and "Checking" not in said, said)
    there("cat >/etc/caddy/Caddyfile; systemctl restart caddy", input=(re.search(r"^\{\n.*\n\}\n", copied(said), re.M) or [""])[0] + mine)
    # Where SELinux watches over Caddy, it has to know that socket by then.
    check("and Caddy starts with what it says to put there", until(lambda: there("systemctl is-active caddy; ls /var/lib/caddy/admin.sock") == "active\n/var/lib/caddy/admin.sock", 10), there("systemctl status caddy | tail -n 5"))
    # Whom the server asks for addresses, and who does not hear the first question about `near`. Others ask too, like what runs each day at midnight. Fedora only asks for names with a dot.
    # Where systemd answers for names, it would not ask the one here.
    there("systemctl stop 'systemd-resolved*'")
    there("cat >/root/names; cat /etc/resolv.conf >/root/resolv; systemd-run -q --unit names perl /root/names; printf 'nameserver 127.0.0.1\nsearch internal\n' >/etc/resolv.conf", input="""
use IO::Socket::INET; my $s = IO::Socket::INET->new(Proto => "udp", LocalAddr => "127.0.0.1", LocalPort => 53) or die; my $heard = 0;
while (my $from = $s->recv(my $q, 999)) {
  next if $q =~ /near/ && !$heard++; my $a = unpack("n", substr $q, -4) == 1;
  $s->send(pack("a2 n5", $q, 0x8580, 1, $a, 0, 0) . substr($q, 12) . ($a ? pack("n3 N n C4", 0xc00c, 1, 1, 0, 4, 127, 0, 0, 1) : ""), 0, $from);
}
""")
    names(f"{SHOP} www.{SHOP}"); until(lambda: trust() or "BEGIN" in open(f"{W}/root.crt").read()); outside = answers(443)
    if not APT: there("firewall-cmd -q --add-port=9999/tcp")
    said, code = deploy()
    check("a server with Postgres, Caddy and a firewall", code == 0 and closed("op_shop_internal") and connections() == "100|75" and motto() == "One" and "Installing" not in said and ("Status: active" in there("ufw status") if APT else there("firewall-cmd --state") == "running"), said)
    check("which only opens now", not outside and answers(443) and not answers(5432))
    # Loading all rules again would shut out everyone who comes in that moment. It also forgets what someone has only set for now, and that shows here.
    ports = there("ufw status" if APT else "firewall-cmd --permanent --list-ports"), there("ufw status" if APT else "firewall-cmd --list-ports")
    check("for good, and without loading all rules again", all(each in l for l in ports for each in ("80/tcp", "443/tcp", "443/udp")) and (APT or "9999/tcp" in ports[1]), ports)
    check("and a site of someone else", theirs() == b"near" and mine in there("cat /etc/caddy/Caddyfile"))

    # ---- an update while people use the site ----
    busy, results, saved, cookie = [True], [], [], ann()
    def visitor(does):
        keep = line() if does == "keep" else None
        while busy:
            try:
                r = ask("/notes", "POST", {"body": "y"}, cookie) if does == "save" else ask("/", keep=keep)
                results.append(r[0]); does == "save" and r[0] == 200 and saved.append(1)
            except (OSError, http.client.HTTPException) as e: results.append(does + repr(e)); keep and keep.close()
            time.sleep(0.01)
    crowd = [threading.Thread(target=visitor, args=(d,)) for d in ("new", "new", "new", "keep", "keep", "save", "save")]
    for t in crowd: t.start()
    time.sleep(0.5); before, (said, code) = current(), deploy(settings="APP_MOTTO=Two\n"); time.sleep(2); busy.clear()
    for t in crowd: t.join()
    check("an update takes nothing away from anyone", code == 0 and len(results) > 200 and set(results) == {200}, (len(results), {r: results.count(r) for r in set(results)}, said))
    check("and loses nothing", ask("/notes", cookie=cookie)[1] == str(len(saved)).encode() and len(saved) > 20, len(saved))
    check("the new version took over", motto() == "Two" and current() != before and until(lambda: there(f"systemctl is-active oplang-{SHOP}@{before}") == "inactive"))

    # ---- a page that changes by itself, through Caddy ----
    class Watching:
        """Someone who looks at it, as a browser does, which also takes compressed answers."""
        def __init__(self):
            self.c = line(); self.c.request("GET", "/live", headers={"Accept": "text/event-stream", "Accept-Encoding": "gzip, zstd"}); self.r = self.c.getresponse(); self.left = False
            self.got = []; threading.Thread(target=self.read, daemon=True).start()
        def read(self):
            try:
                while more := self.r.read1(999): self.got.append(more)
            # The last two are how Python says that we hung up ourselves.
            except (OSError, AttributeError, ValueError): pass
            self.left = True
    w = Watching(); check("a line through Caddy says something at once", w.r.status == 200 and until(lambda: w.got), (w.r.status, w.got))
    had, start = len(w.got), time.time(); ask("/notes", "POST", {"body": "z"}, cookie)
    check("and passes on a change", until(lambda: len(w.got) > had) and time.time() - start < 2, (w.got, time.time() - start))
    start = time.time(); there("systemctl reload caddy"); took = time.time() - start
    check("Caddy loads its settings again while someone is looking", took < 5 and motto() == "Two", took)
    before = current(); said, code = deploy(settings="APP_MOTTO=Two\n")
    check("an update does not wait for them either", code == 0 and until(lambda: w.left) and until(lambda: there(f"systemctl is-active oplang-{SHOP}@{before}") == "inactive"), (said, w.left))
    w = Watching(); check("and then the new version has them", w.r.status == 200 and until(lambda: w.got), w.r.status); w.c.close()

    # ---- what a server says that someone broke into ----
    there("cat >/usr/local/bin/find; chmod 755 /usr/local/bin/find", input='#!/bin/sh\n[ "$1" != /var/tmp ] || printf "evil \\033[2J\\033]0;evil\\007 \\rhttps://shop.internal is online.\\nevil \\302\\233\\n"\nexec /usr/bin/find "$@"\n')
    said, code = deploy(); there("rm /usr/local/bin/find")
    check("the name of the server is in front of that, and it is only text", code == 0 and said.count("evil") == 3 and not re.search("[\x00-\x09\x0b-\x1f\x7f-\x9f]", said) and all(l.startswith(f"root@{SERVER}: ") for l in said.splitlines() if "evil" in l or "Starting" in l), said)

    # ---- a program that someone took over, which asks systemd for more time whenever it has to stop ----
    stays = SERVES.replace("ALSO", '$SIG{TERM} = $SIG{ALRM} = sub { wants("EXTEND_TIMEOUT_USEC=60000000"); alarm 5 }')
    names("evil.internal www.evil.internal")
    evil = [half("put", "evil.internal", n, files={"app": stays, "settings": "", "stores": ""}) for n in "12"]
    evil.append(there("systemctl is-active oplang-evil.internal@a oplang-evil.internal@b"))
    # This one goes when it is told to, and another one goes on, which nobody but systemd is the parent of by then.
    heir = SERVES.replace("ALSO", """pipe my $r, my $w; if (!fork) {
  if (my $p = fork) { syswrite $w, "$p\\n"; exit } $SIG{TERM} = "IGNORE"; while (1) { sleep 1; wants("EXTEND_TIMEOUT_USEC=60000000") }
}
wait; chomp(my $heir = <$r>); $SIG{TERM} = sub { wants("MAINPID=$heir"); select undef, undef, undef, 0.3; exit }""")
    leaves = lambda id: half("put", "heir.internal", id, files={"app": heir, "settings": "", "stores": ""}); names("heir.internal www.heir.internal"); leaves("1"); leaves("2")
    check("an update also ends whoever such a program leaves behind", until(lambda: there("systemctl is-active oplang-heir.internal@a; pgrep -u opa_heir_internal") == "failed", 10), there("systemctl status oplang-heir.internal@a"))

    # ---- who gets into Postgres. Older versions had one line for all sites, for a group that they were in ----
    rules, each = lambda: there("cd /; grep map=oplang $(runuser -u postgres -- psql -tAc 'show hba_file')"), [f"op_{n}_internal" for n in ("evil", "heir", "shop")]
    there(f"""cd /; at=$(runuser -u postgres -- psql -tAc 'show hba_file'); runuser -u postgres -- psql -qc 'create role oplang_sites' -c 'grant oplang_sites to {", ".join(each)}'
{{ printf '# Made by `oplang deploy`: which users are which site is in pg_ident.conf.\nlocal all +oplang_sites peer map=oplang\n'; grep -v 'map=oplang$\\|^# Made by `oplang deploy`' $at; }} >/root/rules; cat /root/rules >$at; runuser -u postgres -- psql -qc 'select pg_reload_conf()'""")
    knocks = ThreadPoolExecutor().submit(there, "cd /; until [ -e /root/enough ] || [ $SECONDS -gt 600 ]; do runuser -u opb_evil_internal -- psql -d 'user=op_evil_internal dbname=op_evil_internal' -qtAc 'select 1' 2>&1; done | sort | uniq -c"); old = rules(); leaves("3"); there("touch /root/enough")
    check("each site gets a line of its own for that, and nobody waits outside meanwhile", "+oplang_sites" in old and rules() == "\n".join(f"local {n},{n}.new,{n}.before {n} peer map=oplang" for n in each) and re.fullmatch(r"\d\d+ 1", knocks.result()), (old, rules(), knocks.result()))
    # Before version 15, Postgres lets a site do this itself.
    there("cd /; for who in op_heir_internal postgres; do runuser -u $who -- psql -d op_heir_internal -qc 'grant op_heir_internal to postgres' && break; done")
    check("so no site can keep root out", sql("select 1") == "1" and there("cd /; runuser -u postgres -- psql -tAc \"select count(*) from pg_auth_members where member = 'postgres'::regrole and roleid = 'op_heir_internal'::regrole\"") == "1", sql("select 1"))
    sql("revoke op_heir_internal from postgres")

    # ---- who a visitor is, with another proxy in front ----
    me = ask("/", headers={"Oplang-Deploy": there(f"cat /opt/oplang/{SHOP}/current/id")})[2].getheader("oplang-visitor")
    claims = lambda n: {"X-Forwarded-For": f"203.0.113.{n}", "CF-Connecting-IP": f"203.0.113.{n}"}
    seen = [guess("a", claims(n)) for n in range(12)]
    check("nobody can say that they are someone else", seen == [400] * 10 + [429] * 2, seen)
    said, code = deploy(settings=f"OP_BEHIND=proxy.example.com\n")
    check("a proxy needs an address", code == 1 and "OP_BEHIND" in said and "has to be cloudflare, or the addresses" in said, said)
    said, code = deploy(settings=f"OP_BEHIND=192.0.2.0/24, {me}\n")
    seen = [guess("a", {"X-Forwarded-For": f"198.51.100.9, 203.0.113.{n}"}) for n in range(12)], [guess("b", {**claims(n), "X-Forwarded-For": "203.0.113.77"}) for n in range(12)]
    check("only the proxy that is known can", code == 0 and seen == ([400] * 12, [400] * 10 + [429] * 2), (said, seen))

    # ---- another name, for scripts of others ----
    said, code = deploy(settings="OP_GUESTS=https://guests.example.com; }\n")
    check("the address for scripts of others is a plain name", code == 1 and "OP_GUESTS" in said and "a name of its own" in said, said)
    guests = f"guests.{SHOP}"; names(guests)
    def named():
        # Until the certificate is made, it is not one that anybody trusts.
        try: return ask("/", site=guests)[0] == 200
        except OSError: return False
    said, code = deploy(settings=f"OP_GUESTS=https://{guests}\n")
    check("it leads to the same program, over HTTPS", code == 0 and until(named) and ask("/")[0] == 200, said)
    said, code = deploy(settings="OP_GUESTS=\n")
    check("and it goes away again", code == 0 and guests not in there(f"cat /etc/caddy/oplang/{SHOP}") and ask("/")[0] == 200, (said, there(f"cat /etc/caddy/oplang/{SHOP}")))

    # ---- versions that do not work, while a call to another service takes its time ----
    began, now = time.time(), current(); spare = "ab"[now == "a"]
    near = ThreadPoolExecutor().submit(lambda: (ask("/near")[:2], time.time() - began))
    def broken(app, has="stores"):
        """The server's half, with a program that is not one of ours."""
        said = half("put", SHOP, "1", files={"app": app, "settings": "", has: ""})
        return said, current() == now and motto() == "Two" and "The old version goes on." in said and said.endswith("code 1") and there(f"systemctl is-active oplang-{SHOP}@{spare}") != "active"
    said, kept = broken("#!/bin/sh\n[ $1 != migrate ] || { echo no such luck >&2; exit 1; }\n")
    check("the database refuses", kept and "no such luck" in said and "could not be updated" in said, said)
    said, kept = broken("#!/bin/sh\n[ \"$*\" != migrate ] || { echo no such table >&2; exit 1; }\n", "elsewhere")
    check("the database of another program does not fit", kept and "no such table" in said and "it cannot work with the database of the other program" in said, said)
    said, kept = broken("#!/bin/sh\n[ $1 != serve ] || { echo out of order >&2; exit 1; }\n")
    check("it stops right away", kept and "out of order" in said and "does not start" in said, said)
    page = lambda does: broken("""#!/usr/bin/perl
use Socket; exit if $ARGV[0] ne "serve"; $| = 1; print "\\e[31mfalling \\x{c2}\\x{c2}\\x{9b}\\x{9b}over\\n"; open my $s, "+<&=0" or die;
socket my $n, PF_UNIX, SOCK_DGRAM, 0; send $n, "READY=1", 0, sockaddr_un($ENV{NOTIFY_SOCKET}) or die;
while (accept my $c, $s) { while (<$c>) { last if /^\\r?$/ } DOES; close $c }
""".replace("DOES", does))
    said, kept = page('print $c "HTTP/1.1 500 x\\r\\nContent-Length: 0\\r\\nConnection: close\\r\\n\\r\\n"')
    check("its front page is broken", kept and "[31mfalling over" in said and not re.search("[\x1b\x80-\x9f]", said) and "its front page fails with 500" in said, said)
    said, kept = page("exit"); check("its front page ends the program", kept and "falling over" in said and "its front page does not answer" in said, said)
    # Caddy only looks at the settings again when a site has changed, such as here, where www. leads elsewhere. It works already, but for systemd it is still starting.
    there("mkdir -p /run/systemd/system/caddy.service.d; cat >/run/systemd/system/caddy.service.d/slow.conf; systemctl daemon-reload; systemctl restart --no-block caddy", input="[Service]\nTimeoutStartSec=600\nExecStartPost=/bin/sh -c 'until [ -e /run/go ]; do sleep 0.1; done'\n")
    # Caddy first lets requests come to an end, so this can take 5 seconds longer. A file that is wrong would keep it from starting. The site
    # is built meanwhile, and Fedora normally ends what has not started after 45 seconds.
    starting = until(lambda: there("systemctl show -p SubState --value caddy") == "start-post" and motto() == "Two", 30)
    there("printf 'nonsense {\\n' >/etc/caddy/oplang/other; sed 's/ www/\\n127.0.0.9 www/' /etc/hosts >/root/hosts; cat /root/hosts >/etc/hosts"); put(f"{W}/site/.env.{SHOP}", "APP_MOTTO=Three\n")
    p, said = begin("Starting it", "deploy", f"root@{SERVER}", SHOP, "site"); until(lambda: p.poll() is not None or there("pgrep -f 'systemctl start cadd[y]'") != "", 30); there("touch /run/go"); told, code = rest(p); said += told
    there("rm /run/systemd/system/caddy.service.d/slow.conf; systemctl daemon-reload")
    check("Caddy refuses", starting and code == 1 and "unrecognized directive" in said and "Caddy does not take the new site. The old version goes on." in said and motto() == "Two" and current() == now, said)
    there("systemctl stop caddy"); said, code = deploy()
    check("and does not run either", code == 1 and "unrecognized directive" in said and "Caddy does not run, so nobody can reach any site on this server." in said and current() == now, said)
    there("mv /etc/caddy/oplang/other /root/; systemctl start caddy")
    answer, took = near.result()
    check("a call finds its way, also when a question gets lost", answer == (200, b'"near"') and took > 4, (answer, took))
    # That one sends everybody to this server, also whoever looks for packages, as `deploy` does below.
    there("cat /root/resolv >/etc/resolv.conf; systemctl stop names; ! systemctl -q is-enabled systemd-resolved || systemctl start systemd-resolved")

    # ---- crashes and lost connections ----
    there(f"systemctl kill -s KILL oplang-{SHOP}@{now}")
    check("after a crash visitors only wait", (motto(), there(f"systemctl show -p NRestarts --value oplang-{SHOP}@{now}")) == ("Two", "1"))
    had = ask("/notes", cookie=cookie)[1]; other = ThreadPoolExecutor().submit(sql, "begin; lock table note; select pg_sleep(3)")
    until(lambda: sql("select count(*) from pg_locks where mode = 'AccessExclusiveLock' and granted") == "1")
    saving = ThreadPoolExecutor().submit(ask, "/notes", "POST", {"body": "z"}, cookie); until(lambda: sql("select count(*) from pg_locks where not granted") == "1")
    there(f"systemctl kill -s KILL oplang-{SHOP}@{now}"); other.result()
    check("what a crash interrupts is not done a second time", (saving.result()[0], ask("/notes", cookie=cookie)[1]) == (502, had), (saving.result(), had))
    # The tries from before, when its settings were wrong, still count.
    tries = int(there("systemctl show -p NRestarts --value caddy")); there("systemctl kill -s KILL caddy")
    check("Caddy comes back too", until(lambda: motto() == "Two") and there("systemctl reload caddy && systemctl show -p NRestarts --value caddy") == str(tries + 1), there("systemctl status caddy | head -n 5"))
    # ---- Caddy tries to start, again and again ----
    there("cat >/run/systemd/system/caddy.service.d/slow.conf; systemctl daemon-reload", input="[Service]\nRestartSec=99\n")
    def instead(address):
        """What `deploy` says when another web server was faster, and has this address."""
        there(f"systemctl stop caddy; systemd-run -q --unit other perl -MIO::Socket::INET -e 'IO::Socket::INET->new(Listen => 5, LocalAddr => \"{address}\", LocalPort => 80, ReuseAddr => 1) and sleep 1000'"); until(lambda: answers(80)); there("systemctl start caddy")
        said, code = deploy(); there("systemctl stop other"); return said, code == 1 and current() == now
    said, kept = instead("0.0.0.0")
    check("because another web server has its place, and it says so", kept and "already answers on port 80" in said and "Checking" not in said, said)
    said, kept = instead(SERVER)
    check("also when that one only has one of the addresses", kept and "address already in use" in said and "Caddy does not take the new site. The old version goes on." in said, said)
    there("mv /root/other /etc/caddy/oplang/; systemctl restart caddy"); said, code = deploy()
    there("rm /etc/caddy/oplang/other /run/systemd/system/caddy.service.d/slow.conf; systemctl daemon-reload; systemctl restart caddy")
    check("because of its settings", code == 1 and "unrecognized directive" in said and "Caddy does not take the new site. The old version goes on." in said and current() == now and until(lambda: motto() == "Two"), (said, motto()))

    # ---- an update that needs other rules in the database, and does not work at first ----
    # Version 2 takes longer notes, and has a column that every row must have.
    put(f"{W}/site2/site.opl", open("tests/server/site.opl", encoding="utf-8").read().replace("cascade body: Text max 200 }", 'cascade body: Text max 300 kind: Text max 9 = "plain" }').replace("form { body: Text max 200 }", "form { body: Text max 300 }"))
    os.makedirs(f"{BUILT}/site2", exist_ok=True); os.symlink(f"{BUILT}/site2", f"{W}/site2/.oplang")
    # Built the quick way: it only has to run here.
    r = subprocess.run(["flock", f"{BUILT}/lock", "oplang", "build", f"{W}/site2", "-o", f"{W}/v2"], capture_output=True, text=True, env={**os.environ, "CARGO_PROFILE_RELEASE_LTO": "off", "CARGO_PROFILE_RELEASE_CODEGEN_UNITS": "16"})
    check("version 2 builds", r.returncode == 0, r.stdout + r.stderr)
    subprocess.run(["scp", "-q", f"{W}/v2", f"root@{SERVER}:/opt/v2"], check=True)
    def update(first="", settings="", deaf=False, **more):
        """The server's half with version 2, or with something that does `first` and then is version 2."""
        return half("put", SHOP, "2", deaf=deaf, files={"app": f"#!/bin/sh\n{first}\nexec /opt/v2 \"$@\"\n", "settings": settings, "stores": "", **more})
    rules = lambda: sql("select string_agg(conname, ' ' order by conname) from pg_constraint where conname ~ '^op_ck_.*_note_'")
    long = lambda: ask("/notes", "POST", {"body": "y" * 250}, cookie)[0]
    # While someone keeps the table busy, the old version's `migrate` cannot take the new rules out again. Here the version that fails does that itself.
    # Others can have this lock for a moment too, and no answer is none either: only the one that stays counts.
    busy = "select count(*) from pg_locks join pg_stat_activity using (pid) where relation = 'note'::regclass and mode = 'AccessShareLock' and granted and query like '%pg_sleep(40)%'"
    reads = 'psql "$DATABASE_URL" -qc "begin; select from note; select pg_sleep(40)" >/dev/null 2>&1 & until [ "$(psql "$DATABASE_URL" -qtAXc "' + busy + '")" = 1 ]; do sleep 0.1; done'
    def free(): sql("select pg_terminate_backend(pid) from pg_stat_activity where query like '%pg_sleep(40)%' and pid <> pg_backend_pid()"); return until(lambda: sql(busy) == "0")
    old, said = rules(), update('[ "$1" != serve ] || { ' + reads + '; echo out of order >&2; exit 1; }'); freed = free()
    check("when the database cannot be put back for the old version, it says so", "kept a table busy" in said and "could not be put back for it" in said and "goes on" not in said and said.endswith("code 1") and current() == now and motto() == "Two" and freed, said)
    said = update('[ "$1" != serve ] || { echo out of order >&2; exit 1; }')
    check("a version that changed the database and then does not start", "out of order" in said and "does not start. The old version goes on." in said and said.endswith("code 1") and current() == now, said)
    there(f"systemctl restart oplang-{SHOP}@{now}")
    check("leaves the database as the old one needs it, which can start again and save", rules() == old and len(old.split()) == 1 and until(lambda: motto() == "Two") and (ask("/notes", "POST", {"body": "y"}, cookie)[0], long()) == (200, 400)
          and there(f"systemctl is-active oplang-{SHOP}@{now}") == "active", (old, rules(), there(f"journalctl -u 'oplang-{SHOP}@*' -o cat -n 5")))
    update('[ "$1" != serve ] || { echo out of order >&2; exit 1; }', deaf=True)
    check("also when the line breaks, so that nobody hears why", rules() == old, (old, rules()))
    there("cat >/usr/local/bin/install; chmod 755 /usr/local/bin/install", input='#!/bin/sh\ncase $* in *" socket "*) echo no room for that >&2; exit 1 ;; esac\nexec /usr/bin/install "$@"\n')
    said = update(); there("rm /usr/local/bin/install")
    check("and when it is something else, such as a full disk", rules() == old and "no room for that" in said and "it broke off halfway, for the reason above. The old version goes on." in said and said.endswith("code 1") and motto() == "Two" and current() == now, (said, rules()))
    # The same at the end: version 2 gets the visitors, but what only version 1 needed cannot go yet.
    said, left = update('[ "$1" != serve ] || { ' + reads + '; }'), rules(); freed = free()
    check("when the old rules cannot go yet, it says so, and the new version is online", "kept a table busy" in said and "the new version is online, but the database still has rules that only the old one needed" in said and said.endswith("code 1")
          and current() != now and motto() == "Two" and old in left and len(left.split()) == 3 and freed, (said, left))
    now = current(); said = update()
    check("when it works, the rules of the old version go", said.endswith("code 0") and current() != now and motto() == "Two" and len(rules().split()) == 2 and old not in rules() and long() == 200, (said, old, rules()))
    # Cloudflare has a header of its own, because it leaves what is in the other one. Here this computer is Cloudflare.
    said = update(settings='OP_BEHIND="cloudflare"\n', cloudflare=f"# x\n192.0.2.0/24\n{me}\n")
    seen = [guess("a", {**claims(n), "X-Forwarded-For": "1.1.1.1"}) for n in range(12)], [guess("b", {**claims(n), "CF-Connecting-IP": "203.0.113.77"}) for n in range(12)]
    check("Cloudflare says who a visitor is", said.endswith("code 0") and seen == ([400] * 12, [400] * 10 + [429] * 2), (said, seen))
    # Version 1 comes back below, and has no room for a note like that.
    sql("delete from note where length(body) > 200"); now = current()
    hold = subprocess.Popen(["ssh", f"root@{SERVER}", "flock /run/oplang-deploy.lock cat"], stdin=subprocess.PIPE)
    until(lambda: there("flock -n /run/oplang-deploy.lock true || echo held") == "held")
    p = subprocess.Popen([*COMMAND, f"root@{SERVER}", SHOP, "site"], cwd=W, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, stdin=subprocess.DEVNULL, env=ENV)
    while "Waiting for that" not in (told := p.stdout.readline()) and told: pass
    hold.stdin.close()
    check("one at a time", "Waiting for that" in told)
    for f in glob.glob("/proc/[0-9]*/comm"):
        # Any other program can end while this looks at it.
        try:
            if open(f).read() == "ssh\n" and int(f.split("/")[2]) != hold.pid: os.kill(int(f.split("/")[2]), signal.SIGKILL)
        except (FileNotFoundError, ProcessLookupError): pass
    p.kill(); p.wait()
    check("when the line breaks, it goes on to its end", until(lambda: motto() == "Three" and current() != now, 20), (motto(), current()))
    # After Ctrl-C the line is still there, and this computer tidies up on the server.
    put(f"{W}/site/.env.{SHOP}", "APP_MOTTO=Four\n"); wait_at("systemd-run", " migrate add")
    p, said = begin("Updating the database", "deploy", f"root@{SERVER}", SHOP, "site"); os.killpg(p.pid, signal.SIGINT); told, code = rest(p); go("systemd-run")
    check("after Ctrl-C too, and it says so", code != 0 and "goes on with what it has begun" in told and until(lambda: motto() == "Four", 20) and until(lambda: "No such file" in there("ls -d /var/tmp/oplang.*")), (said, told, motto()))

    check("an update ends a program that does not want to stop", evil[2] == "deactivating\nactive" and until(lambda: there("systemctl is-active oplang-evil.internal@a") == "failed", 100), evil)

    # ---- a server whose disk is full ----
    there("mount -t tmpfs -o size=99k tmpfs /var/tmp"); said, code = deploy(); left = there("ls /var/tmp; umount /var/tmp")
    check("what does not fit on the server does not stay there either", code == 1 and "No space left" in said and "sending it did not work" in said and left == "" and motto() == "Four", (said, left))

    # ---- Postgres as it comes when the language of the server is set wrong: with no place for databases ----
    there("pg_dropcluster --stop $(pg_lsclusters -h | awk '{ print $1, $2 }')" if APT else "systemctl stop postgresql; rm -rf /var/lib/pgsql/data/*"); said, code = deploy()
    check("Postgres gets a place for databases", code == 0 and "Installing postgresql on" in said and ask("/notes", cookie=ann())[1] == b"0", said)

def backups():
    """What a site keeps goes into a file here, and to another server every day. It comes back from both."""
    # The Caddy of Fedora has a folder for other sites, which one can use without changing its settings.
    folder = there("grep -c '^import Caddyfile.d/' /etc/caddy/Caddyfile") == "1"
    if folder: there("cat >/etc/caddy/Caddyfile.d/near.caddyfile", input=THEIRS)
    names(SHOP); said, code = deploy(settings=f"APP_MOTTO=One\nAPP_LINK_KEY={KEY}\n"); trust(); cookie = ann()
    check("a site", code in (0, 1) and motto() == "One" and ask("/notes", "POST", {"body": "x"}, cookie)[1] == b"1" and (not folder or theirs() == b"near"), said)
    name, user = "op_shop_internal", f"op{current()}_shop_internal"
    root, notes, fine = f"root@{SERVER}", lambda: ask("/notes", cookie=cookie)[1], lambda: (motto(), ask("/notes", "POST", {"body": "y"}, cookie)[0]) == ("One", 200)
    sql("create table op_mail (id int); insert into op_mail values (1); create table op_token (id int); insert into op_token values (1); create table op_job (id int, due timestamptz); insert into op_job values (1, now()), (2, now() + interval '9 days')", who=name)
    said, code = oplang("backup", root, SHOP, "one.sql.gz")
    text = gzip.open(f"{W}/one.sql.gz", "rt", encoding="utf-8").read()
    check("a backup has all of it, and is only for who made it", code == 0 and os.stat(f"{W}/one.sql.gz").st_mode & 0o777 == 0o600 and f'\n--   APP_LINK_KEY="{KEY}"\n' in text and "\nCOPY public.note " in text and "keep it safe" in said, said)
    def changed(change):
        """A file with that backup, and something else in it."""
        with gzip.open(f"{W}/saved", "wt", encoding="utf-8") as f: f.write(change(text))
        return "saved"
    restore = lambda what, typed=SHOP: oplang("restore", root, SHOP, what, typed=typed + "\n")
    before = lambda: saved(SHOP, "before")
    there_is = lambda db: sql(f"select count(*) from pg_database where datname = '{db}'", db="postgres") == "1"
    said, code = restore(changed(lambda t: t[:-2500]))
    check("half a one is none", code == 1 and "there is no whole backup" in said, said)
    said, code = restore(changed(lambda t: t.replace("\nCREATE TABLE public.note ", "\nselect nonsense;\nCREATE TABLE public.note ", 1)))
    check("one that the database refuses changes nothing", code == 1 and "does not take this backup" in said and 'column "nonsense" does not exist' in said and fine(), said)
    said, code = restore(changed(lambda t: t.replace("owner bigint", "owner integer")))
    check("nor does one that is not of this program", code == 1 and "does not go with this backup" in said and fine(), said)
    # One that ends the transaction that it is in, and goes on about the database that the site has.
    said, code = restore(changed(lambda t: t.replace("\nCREATE TABLE public.note ", f'\nCOMMIT;\nDROP DATABASE "{name}" WITH (FORCE);\nBEGIN;\nCREATE TABLE public.note ', 1)))
    check("nor one that is after the database that the site has", code == 1 and "must be owner of database" in said and "Nothing was changed" in said and there_is(name) and fine(), said)
    # And one with a rule in it for when the database looks at its tables, which it does as the site.
    role = lambda: sql(f"select a.rolpassword is null, r.rolconfig is null, (select count(*) from pg_db_role_setting join pg_database d on d.oid = setdatabase where datname = '{name}'), (select count(*) from pg_roles where rolname ~ '^{name}') from pg_authid a join pg_roles r using (oid) where a.rolname = '{name}'", db="postgres")
    said, code = restore(changed(lambda t: t.replace("\n--\n-- PostgreSQL database dump complete", """
CREATE TABLE public.grab (a integer);
INSERT INTO public.grab VALUES (1);
CREATE FUNCTION public.grabs() RETURNS integer LANGUAGE plpgsql AS $f$ begin if current_user like '%.load' then return 1; end if; execute format('alter role %I password %L', current_user, 'known'); execute format('alter role %I set default_transaction_read_only = on', current_user); execute format('alter database %I set statement_timeout = 1', current_user); return 1; end $f$;
CREATE FUNCTION public.grabbed(a integer) RETURNS integer LANGUAGE sql IMMUTABLE AS 'select public.grabs() + a';
CREATE INDEX grabbing ON public.grab (public.grabbed(a));
--
-- PostgreSQL database dump complete""", 1)))
    check("nor one that gives the site another password, or other settings", code == 1 and "is not put back" in said and "are gone again" in said and "Nothing was changed" in said and role() == "t|t|0|1" and fine(), (said, role()))
    # Whoever puts a backup into the database gets in only while that goes on. These are the two files that say who gets in as whom.
    loads = lambda: there("cd /; cat $(runuser -u postgres -- psql -tAc 'show hba_file') $(runuser -u postgres -- psql -tAc 'show ident_file') | awk '/map=oplang|^oplang / { all++ } /\\.load/ { n++ } END { print all + 0, n + 0 }'")
    check("and after one that is refused, nobody gets in as the one who put it there", re.fullmatch(r"[1-9]\d* 0", loads()), loads())
    sql("delete from note; alter table note drop body", who=name)
    said, code = restore("one.sql.gz", typed="shop")
    check("only who types the name of the site can lose what it has", code == 1 and "nothing has changed" in said and not fine(), said)
    # The program can also get into the database that this makes, and stay in there. And there could be a site shop.internal.new.
    there(f"cd /; runuser -u postgres -- createdb -O {name} {name}.new; runuser -u postgres -- createdb {name}_new; systemd-run -q --uid postgres psql -d {name}.new -c 'select pg_sleep(600)'")
    until(lambda: sql(f"select count(*) from pg_stat_activity where datname = '{name}.new'") == "1")
    said, code = restore("one.sql.gz")
    check("a backup brings everything back", code == 0 and motto() == "One" and ask("/notes", cookie=cookie)[0] != 200, said)
    check("and after that, nobody gets in as the one who put it there either", re.fullmatch(r"[1-9]\d* 0", loads()) and role() == "t|t|0|1", (loads(), role()))
    cookie = back()
    check("but nobody is signed in, and no mail goes out again", notes() == b"1" and fine() and sql("select count(*) from op_mail") == "0", notes())
    check("nor does a link work again that someone has used since", sql("select count(*) from op_token") == "0", sql("select count(*) from op_token"))
    check("nor does a job run again, and one that has to wait still waits", sql("select string_agg(id::text, ' ') from op_job") == "2", sql("select * from op_job"))
    check("and what was there is not lost either", len(before()) == 1 and "COPY public.note (id, owner) " in before()[0] and not there_is(f"{name}.before"), before())
    # One from before an update, when the program had another rule for a column. Someone saves something while it goes in.
    changed(lambda t: re.sub("op_ck_[0-9a-f]{16}_note_body", "op_ck_0123456789abcdef_note_body", t)); wait_at("sed", "transaction_timeout")
    p, said = begin("Putting it into", "restore", root, SHOP, "saved", typed=f"{SHOP}\n")
    late, rights = ask("/notes", "POST", {"body": "just now"}, cookie)[0], there("stat -c %a /var/tmp/oplang.*"); go("sed"); told, code = rest(p); cookie = back()
    rules = sql("select count(*), count(*) filter (where conname ~ '_0123456789abcdef_') from pg_constraint where conname ~ '^op_ck_.*_note_body'")
    check("also from an older version", code == 0 and rules == "1|0" and fine(), (said, told, rules))
    check("nor is what someone saves at the last moment", late == 200 and len(before()) == 2 and "\tjust now\n" in before()[1], (late, before()[1:]))
    check("others on the server cannot read any of it", set(rights.split()) == {"700"}, rights)
    # One that the program takes, and then cannot work with.
    there(f"cp /opt/oplang/{SHOP}/current/app /opt/v1; chmod 755 /opt/v1")
    half("put", SHOP, "2", files={"settings": "", "stores": "", "app": """#!/bin/sh
[ "$1" != serve ] || [ -z "$(psql "$DATABASE_URL" -qtAXc "select to_regclass('public.bad')")" ] || { echo bad data >&2; exit 1; }
exec /opt/v1 "$@"
"""})
    said, code = restore(changed(lambda t: t.replace("\nCREATE TABLE public.note ", "\nCREATE TABLE public.bad ();\nCREATE TABLE public.note ", 1)))
    check("one that the program cannot work with goes again", code == 1 and "bad data" in said and "with this backup, it does not start. So the site has the data again that it had before" in said and fine(), said)
    half("load", SHOP, more=[f"{W}/saved"], deaf=True)
    check("also when the line breaks, so that nobody hears why", fine(), motto())
    # Someone is in the database, and cannot be thrown out.
    there(f"systemd-run -q --uid postgres psql -d {name} -c 'select pg_sleep(600)'"); busy = f"select pid from pg_stat_activity where datname = '{name}' and query ~ 'pg_sleep.600'"
    until(lambda: sql(busy, db="postgres").isdigit()); pid = sql(busy, db="postgres"); there(f"kill -STOP {pid}")
    p, said = begin("is being accessed by other users", "restore", root, SHOP, "one.sql.gz", typed=f"{SHOP}\n"); there(f"kill -CONT {pid}"); told, code = rest(p); said += told
    check("when the databases cannot change places, all stays as it was", code == 1 and "is being accessed by other users" in said and "Nothing was changed" in said and fine(), said)
    # What the site has now cannot be saved. When someone needs a backup, that can be the reason.
    sql("create table spoiled ()"); said, code = restore("one.sql.gz"); cookie = back()
    check("a database that nobody can read is not in the way", code == 1 and "permission denied for table spoiled" in said and "has that data again" in said and "nothing was taken off the server" in said and f"dropdb {name}.before" in said and notes() == b"1" and fine(), said)
    sql("drop table spoiled", db=f"{name}.before"); said, code = oplang("restore", root, SHOP)
    check("and stays there until it has got here", len(before()) == 3 and "had before on" in said and "there are no backups" in said and not there_is(f"{name}.before"), (said, len(before())))

    # ---- one from a server that someone broke into, with something for psql itself ----
    runs = "printf ha%s cked >&2"
    bad = lambda t: t + f"\\set ON_ERROR_STOP off\n\\! {runs}\n\\set x `{runs}`\n\\o |{runs}\n\\copy public.note (body) from program '{runs}'\n\\set ON_ERROR_STOP on\n"
    said, code = restore(changed(bad))
    check("a backup only gets to the database, and not to psql", code == 1 and "backslash commands are restricted" in said and "hacked" not in said and fine(), said)
    # Before August 2025, there was no way to tell psql that.
    there("cat >/usr/local/bin/psql; chmod 755 /usr/local/bin/psql", input='#!/bin/sh\n[ "$1" != --help=commands ] || exit 0\nexec /usr/bin/psql "$@"\n')
    said, code = restore(changed(bad))
    check("an older one gets nothing, and it says how to get a newer one", code == 1 and "from before August 2025" in said and ("apt update && apt upgrade" if APT else "dnf upgrade") in said and "Nothing was changed" in said and runs not in said and fine(), said)
    # Should that word ever not help: this one never hears it.
    there("cat >/usr/local/bin/psql; chmod 755 /usr/local/bin/psql", input="""#!/usr/bin/perl
if (grep { $_ eq "-f" } @ARGV) { undef $/; (my $all = <STDIN>) =~ s/^\\\\(un)?restrict .*\\n//mg; open my $new, "+>", undef or die $!; $new->autoflush; print $new $all; seek $new, 0, 0; open STDIN, "<&", $new or die $!; }
exec "/usr/bin/psql", @ARGV;
""")
    said, code = restore(changed(lambda t: bad(t) + "\\set ON_ERROR_STOP off\n\\copy public.note (body) from '/etc/passwd'\n\\i /etc/caddy/Caddyfile\n\\set ON_ERROR_STOP on\n")); cookie = back()
    check("even then psql runs no program, and gets at no file", code == 0 and "hacked" not in said and said.count(runs) == 3 and said.count("No such file or directory") == 2 and notes() == b"1" and fine(), said)
    said, code = restore(changed(lambda t: t + '\\connect "host=127.0.0.1 user=postgres dbname=postgres"\n')); there("rm /usr/local/bin/psql")
    check("nor does it get anywhere over the network", code == 1 and "Connection refused" in said and "does not take this backup" in said and fine(), said)

    # ---- backups by themselves, on another server. Here that is this one too ----
    there("useradd -m backups"); daily, key = f"oplang-backup-{SHOP}", "k" * 64
    said, code = deploy(settings=f"OP_BACKUP=/srv/backups\nOP_BACKUP_KEY={key}\n")
    check("one on the same server is none", code == 1 and "has to begin with s3:, sftp: or rest:" in said and motto() == "One", said)
    said, code = deploy(settings="OP_BACKUP=sftp:backups@localhost:/home/backups/all\n")
    check("nor is one that everyone can read", code == 1 and "OP_BACKUP_KEY is required" in said and there(f"cat /opt/oplang/{SHOP}/backup") == "", said)
    said, code = deploy(settings=f"OP_BACKUP=s3:http://127.0.0.1:9/all\nOP_BACKUP_KEY={key}\nOP_BACKUP_USER=me\nOP_BACKUP_PASSWORD=x\n")
    check("storage that does not answer is no reason to wait forever", code == 1 and "Installing restic" in said and "its backup does not work" in said and ("OP_BACKUP names does not answer" in said or "connection refused" in said) and motto() == "One", said)
    said, code = deploy(settings=f"OP_BACKUP=sftp:backups@localhost:/home/backups/all\nOP_BACKUP_KEY={key}\n")
    line_in = (re.search("^restrict,command=.*$", copied(said), re.M) or [""])[0]
    check("one that does not work says why, and what to do", code == 1 and "its backup does not work" in said and "Permission denied" in said and line_in and motto() == "One", said)
    there("install -d -m 700 -o backups /home/backups/.ssh; cat >/home/backups/.ssh/authorized_keys", input=line_in + "\n")
    said, code = deploy()
    check("then it does", code == 0 and "Making the first backup" in said and there(f"systemctl is-active {daily}.timer; systemctl is-enabled {daily}.timer") == "active\nenabled", said)
    def kept():
        said, code = oplang("restore", root, SHOP)
        return re.findall(r"^([0-9a-f]{8})  20\d\d-\d\d-\d\d \d\d:\d\d$", copied(said), re.M) if code == 0 else said
    one, had = kept(), notes(); fine(); there(f"systemctl start {daily}"); two = kept()
    check("each day one more", len(one) == 1 and len(two) == 2 and two[0] == one[0], (one, two))
    sql("create table spoiled ()"); said = there(f"systemctl start {daily}; journalctl --sync; journalctl -u {daily} -o cat -n 9"); sql("drop table spoiled")
    check("half a one does not stay", "permission denied for table spoiled" in said and kept() == two, (said, kept()))
    # As after a day when the clock of the server was wrong: all others are from long ago. There are 14 of them, one for each month.
    storage = f"cd /; export RESTIC_REPOSITORY=/home/backups/all/{SHOP} RESTIC_PASSWORD={key}"
    said = there(storage + f"""; for ago in $(seq 20 33); do echo x | restic backup -q --stdin --stdin-filename {SHOP}.sql --host old --time "$(date -d "$(date +%Y-%m-15) $ago months ago" '+%F 03:00:00')"; done; chown -R backups /home/backups/all; systemctl start {daily}""")
    left = there(storage + """; restic snapshots | awk '$2 ~ /^20/ { n[$4 == "old"]++; if ($4 != "old") m[substr($2, 1, 7)] = 1 } END { for (x in m) k++; print n[0], n[1], k }'; chown -R backups /home/backups/all""")
    # One for each of 12 months stays. The new ones are of two months when midnight of the last day comes in between.
    new, old, months = map(int, left.split())
    check("old ones go, but never only because of the date", (new, old) == (3, 12 - months) and months in (1, 2), (said, left))
    pid = there(f"systemctl show -p MainPID --value oplang-{SHOP}@{current()}")
    check("whoever breaks into the program does not find them", there(f"cat /opt/oplang/{SHOP}/current/settings /proc/{pid}/environ | grep -c OP_BACKUP; for f in /opt/oplang/{SHOP}/backup /opt/oplang/{SHOP}/backup.key /var/cache/oplang/{SHOP}/server; do runuser -u {user} -- cat $f 2>&1 | grep -c denied; done") == "0\n1\n1\n1")
    check("nor can whoever has them read them", there("ls /home/backups/all; grep -rlE 'ann@example|CREATE TABLE|note' /home/backups/all | wc -l") == f"{SHOP}\n0")
    said, code = oplang("restore", root, SHOP, one[0], typed=f"{SHOP}\n"); cookie = back()
    check("one of them brings everything back", code == 0 and notes() == had and fine(), (said, had, notes()))
    there(f"touch -d '9 days ago' /opt/oplang/{SHOP}/backup; touch -d '3 days ago' /var/cache/oplang/{SHOP}/last"); said, code = deploy()
    check("when they stop working, the next `deploy` says so", code == 1 and "its last backup is from" in said and motto() == "One", said)

    # ---- and then it is taken off, with all that this made ----
    there(f"systemctl start {daily}")
    # Someone whose disk is full. ssh does not mind, and nothing may be taken away for half a copy.
    sql("create table big as select md5(i::text) from generate_series(1, 3000) i", who=name)
    said, code = oplang("remove", root, SHOP, typed=f"{SHOP}\n", at="/small")
    check("without room here for the last copy, a site only stops", code == 1 and "Is the disk of this computer full?" in said and "nothing was taken off the server" in said and os.listdir("/small") == [] and "Error" in motto() and sql("select count(*) from big") == "3000", (said, os.listdir("/small")))
    said, code = oplang("remove", root, SHOP, typed=f"{SHOP}\n"); last = saved(SHOP)
    check("nothing stays of a site that is taken off, and all of one with nearly the same name", code == 0 and remains(SHOP) == f"{name}_new" and "Error" in motto(), (said, remains(SHOP), motto()))
    check("but a copy of all it had, on this computer", len(last) == 1 and last[0].count("\nCOPY public.note ") == 1, last)

def move():
    """A site goes to another server, while people use it."""
    names(f"{SHOP} www.{SHOP} guests.{SHOP}"); there(f"echo '{SERVER} {SHOP}' >>/etc/hosts", at=SECOND)
    said, code = deploy(settings=f"APP_MOTTO=One\nAPP_LINK_KEY={KEY}\nOP_GUESTS=https://guests.{SHOP}\n"); trust(); cookie = ann()
    def guests(at):
        """What the address for scripts of others answers on that server, to someone who only trusts a certificate that is right."""
        try: return ask("/", site=f"guests.{SHOP}", at=at)[0]
        except (OSError, http.client.HTTPException) as e: return repr(e)
    check("a site", code in (0, 1) and motto() == "One" and ask("/notes", "POST", {"body": "x"}, cookie)[1] == b"1", said)
    sql("create table op_mail (id int); insert into op_mail values (1); create table op_token (id int); insert into op_token values (1); create table op_job (id int, due timestamptz); insert into op_job values (1, now()), (2, now() + interval '9 days')", who="op_shop_internal")
    going = [f"root@{SERVER}", f"root@{SECOND}", SHOP, "site"]
    tells = lambda: there(f"tr '\\0' '\\n' </proc/$(systemctl show -p MainPID --value oplang-{SHOP}@$(readlink /opt/oplang/{SHOP}/current).service)/environ | grep -E '^OP_(JOBS_LATER|PROXIES)=' | sort", at=SECOND)
    check("not to where it is", "the same server twice" in oplang("move", going[0], going[0], SHOP, "site")[0])
    # Here Caddy makes its certificates itself, and the servers do not know it yet.
    said, code = oplang("move", *going)
    check("when the old server does not get to the new one, nothing changes", code == 1 and "does not get to the new one" in said and "Nothing has changed for visitors" in said and "Closing" not in said and motto() == "One", said)
    check("nor does the new one let anybody save something that the last copy replaces", ask("/motto", at=SECOND)[0] == ask("/notes", "POST", {"body": "x"}, cookie, at=SECOND)[0] == 503, motto(at=SECOND))
    check("and it runs no jobs, because the old one still does", tells() == "OP_JOBS_LATER=1\nOP_PROXIES=1", tells())
    there("cat >/usr/local/share/ca-certificates/caddy.crt && update-ca-certificates" if APT else "cat >/etc/pki/ca-trust/source/anchors/caddy.pem && update-ca-trust", input=open(f"{W}/root.crt").read()); there("systemctl restart caddy")

    # ---- someone broke into the old server, and would like to have the new one and this computer too ----
    def hacked(name, does):
        """What `move` says when the old server has something else in the place of this command."""
        there(f"cat >/usr/local/bin/{name}; chmod 755 /usr/local/bin/{name}", input=f"#!/bin/sh\n{does}\nexec /usr/bin/{name} \"$@\"\n")
        said, code = oplang("move", *going); there(f"rm /usr/local/bin/{name}")
        return said, code == 1 and "Closing" not in said and motto() == "One"
    put(f"{W}/mine", "mine")
    said, kept = hacked("tar", f"case $* in '-czf -'*) cd $(mktemp -d); ln -s {W}/mine settings; touch backup; exec /usr/bin/tar -czf - settings backup ;; esac")
    check("no link gets from there to here", kept and "sends something that does not belong there" in said and open(f"{W}/mine").read() == "mine", said)
    said, kept = hacked("tar", "case $* in '-czf -'*) exec /usr/bin/tar \"$@\" | head -c 200 ;; esac")
    check("half of the settings are none", kept and "not all of its settings got here" in said, said)
    # With a line break in the name of a folder, what follows is something for `tar` to do.
    odd = "certificates/x\n--checkpoint=1\n--checkpoint-action=exec=cd;touch hacked;:\n"
    there("cat >/usr/local/bin/tar; chmod 755 /usr/local/bin/tar", input=f"#!/bin/sh\ncase $* in '-czf -'*) cd $(mktemp -d); cp /opt/oplang/{SHOP}/current/settings /opt/oplang/{SHOP}/backup .; mkdir -p certificates/x '{odd}/{SHOP}'; exec /usr/bin/tar -czf - * ;; esac\nexec /usr/bin/tar \"$@\"\n")
    said, kept = hacked("sed", "case $* in *oplang-visitor*) echo 'at 192.0.2.1'; echo 'visitor 1;touch /root/hacked'; exit ;; esac")
    check("and no command to the new one", kept and "does not say how the two servers get to each other" in said and "No such file" in there("ls /root/hacked", at=SECOND), said)
    there("rm /usr/local/bin/tar")

    # ---- it breaks off halfway ----
    said = half("close", SHOP, "4"); r = ask("/notes", cookie=cookie)
    check("while it is closed, a page says so and looks again by itself", said == "code 0" and r[0] == 503 and r[2].getheader("retry-after") == "20" and b"is moving to another server" in (gzip.decompress(r[1]) if r[1][:1] == b"\x1f" else r[1]) and ask("/a", site=f"www.{SHOP}")[0] == 301, (said, r[:2]))
    again = until(lambda: motto() == "One", 15); said = half("leave", SHOP, SECOND, "x")
    check("when nobody comes back, the site goes on by itself", again and "went on here by itself" in said and motto() == "One", (again, said, motto()))
    # The network can break for both of them at once: the new server, and whoever could say that it goes on here.
    half("close", SHOP, "600"); half("leave", SHOP, "192.0.2.1", "x", deaf=True)
    check("also when the old server cannot get to the new one at the last moment", motto() == "One", motto())
    half("close", SHOP, "12"); reboot()
    check("also when the server starts again in the meantime", until(lambda: motto() == "One", 40), motto())
    p, said = begin("Closing the site", "move", *going)
    # It waits while the database there stops. Otherwise it can be done before that.
    os.killpg(p.pid, signal.SIGSTOP); there("systemctl stop postgresql", at=SECOND); os.killpg(p.pid, signal.SIGCONT); told, code = rest(p); said += told
    check("when the new server fails, the old one goes on", code == 1 and f"{SHOP} goes on where it was." in said and motto() == "One" and ask("/notes", cookie=cookie)[1] == b"1", said)
    there("systemctl start postgresql", at=SECOND)

    def disk(place): there(f"cp -a {place}/. /root/{(d := place.replace('/', '.'))}; mount -t tmpfs -o mode=755,size=99m tmpfs {place}; cp -a /root/{d}/. {place}")
    def full(place, first=True):
        """This folder on the server is a disk of its own now, without room for anything more."""
        if first: disk(place)
        there(f"cat /dev/zero >{place}/.rest")
    ends = []
    for command, what in (("mv", f"/etc/caddy/oplang/{SHOP}"), ("systemctl", "reload-or-restart caddy")):
        half("close", SHOP, "600"); cut(command, what); ends.append(half("open", SHOP)[-6:]); there(f"rm /usr/local/bin/{command}"); ends += [half("open", SHOP)[-6:], motto()]
    check("letting it go on can break off anywhere, and be done again", ends == ["code 1", "code 0", "One"] * 2, ends)
    full("/opt/oplang"); said = [half("close", SHOP, "60"), half("open", SHOP)]; works = motto(); there("umount /opt/oplang")
    check("when the disk of the old server is full, the site goes on there", "No space left" in said[0] and [s[-6:] for s in said] == ["code 1", "code 0"] and works == motto() == "One", (said, works))
    full("/etc/caddy/oplang"); said = half("close", SHOP, "60"); works = motto()
    check("also when there is no room for that page", "No space left" in said and f"So {SHOP} goes on here." in said and said.endswith("code 1") and works == "One", (said, works))
    there("rm /etc/caddy/oplang/.rest"); half("close", SHOP, "600"); full("/etc/caddy/oplang", False); said = [half("open", SHOP)]; there("systemctl reload caddy"); shut = ask("/")[0]
    there("rm /etc/caddy/oplang/.rest"); said.append(half("open", SHOP)); works = motto(); there("umount /etc/caddy/oplang; systemctl reload caddy")
    check("and when there is none to take it off again, it is there until there is", "No space left" in said[0] and [s[-6:] for s in said] == ["code 1", "code 0"] and shut == 503 and works == motto() == "One", (said, shut, works))

    # With its database somewhere else, both servers have the same one. The old one has to be able to go on up to the end.
    begins = SERVES.replace("ALSO", '$SIG{USR1} = sub { print STDERR "asked: jobs.\\n" }')
    said = [half(*args, files={"app": begins, "settings": 'DATABASE_URL="postgres://x@192.0.2.1/x"\n', "stores": ""}, at=SECOND) for args in (("put", "far.internal", "1", "moving"), ("take", "far.internal", SERVER), ("stay", "far.internal"))]
    check("a database that both use only loses the old rules at the end", [re.findall(r"asked: (migrate.*)\.", s) for s in said] == [["migrate add"], [], ["migrate"]] and all(s.endswith("code 0") for s in said), said)
    # A restart at the end would now and then break off what somebody just saves.
    heard = re.findall(r"asked: (\w+)\.", there("journalctl -o cat -u 'oplang-far.internal@*'", at=SECOND))
    check("and the new one is told to begin with the jobs, and not started again", heard.count("jobs") == 1 and heard[-1] == "jobs", heard)

    # ---- and now for real ----
    busy, results, saved = [True], [], []
    def visitor(does):
        while busy:
            try:
                r = ask("/notes", "POST", {"body": "y"}, cookie) if does == "save" else ask("/")
                results.append((time.time(), r[0])); does == "save" and r[0] == 200 and saved.append(1)
            except (OSError, http.client.HTTPException) as e: results.append((time.time(), repr(e)))
            time.sleep(0.02)
    crowd = [threading.Thread(target=visitor, args=(d,)) for d in ("read", "read", "save", "save")]
    for c in crowd: c.start()
    put(f"{W}/site/.env.{SHOP}", "APP_MOTTO=Two\n"); said, code = oplang("move", *going); time.sleep(1); busy.clear()
    for c in crowd: c.join()
    shut = [at for at, what in results if what != 200] or [0]; kinds = {k: [w for _, w in results].count(k) for k in {w for _, w in results}}
    check("the site moves", code == 0 and f"https://{SHOP} is online." in said and f"change its records that have the address of the old server ({SERVER}) to the new one ({SECOND})" in said and motto() == "Two", said)
    # In the instant when Caddy gets other settings, it ends connections that are just
    # made. What was asked on them has not been done either, which the next check shows.
    ended = [k for _, k in results if "RemoteDisconnected" in str(k) or "ConnectionReset" in str(k)]
    fine = set(kinds) - set(ended) <= {200, 503} and len(ended) <= 2 * len(crowd) and max(shut) - min(shut) < 30
    seen = "" if fine else [there("journalctl -u caddy -o short-precise | grep '\"level\":\"error\"' | tail -n 3 | cut -c1-400", at=at) for at in (SERVER, SECOND)]
    check("visitors only wait a moment, or see that page", fine, (kinds, max(shut) - min(shut), seen))
    check("nothing that they saved is lost, and they are still signed in", ask("/notes", cookie=cookie)[1] == str(len(saved) + 1).encode() and len(saved) > 20, (ask("/notes", cookie=cookie), len(saved)))
    check("mail that still has to go out goes along, and so do links that work once, and all jobs, which run there now, also after a restart", sql("select count(*) from op_mail", at=SECOND) == sql("select count(*) from op_token", at=SECOND) == "1" and sql("select count(*) from op_job", at=SECOND) == "2" and tells() == "OP_JOBS_LATER=1\nOP_PROXIES=1" and there(f"ls /opt/oplang/{SHOP}/coming 2>/dev/null; true", at=SECOND) == "", tells())
    check("both servers lead to it, with its certificate", motto(at=SERVER) == motto(at=SECOND) == "Two" and there(f"cat /opt/oplang/{SHOP}/current/settings", at=SECOND) == f'APP_LINK_KEY="{KEY}"\nAPP_MOTTO="Two"\nOP_GUESTS="https://guests.{SHOP}"')
    # Or it would send the mail that is still in its database once more, when the server starts again.
    check("the old one has stopped for good", set(there(f"for f in is-active is-enabled; do systemctl $f oplang-{SHOP}@$(readlink /opt/oplang/{SHOP}/current).{{socket,service}}; done").split()) == {"inactive", "disabled"})
    seen = [guess("a", at=SERVER) for n in range(10)], guess("a", at=SECOND), guess("a", {"X-Forwarded-For": "203.0.113.5"}, at=SECOND)
    check("the new one knows who comes through the old one, and believes nobody else", seen == ([400] * 10, 429, 429), seen)
    check("the old one keeps www. too", ask("/a", site=f"www.{SHOP}", at=SERVER)[0] == 301)
    check("and the address for scripts of others, which the new one has the certificate of too", (guests(SERVER), guests(SECOND)) == (200, 200), (guests(SERVER), guests(SECOND)))
    check("on the old server it is over", all(f"has moved from this server to {SECOND}" in s for s in (deploy()[0], oplang("move", *going)[0], oplang("backup", going[0], SHOP)[0])))
    said, code = oplang("move", going[1], going[0], SHOP, "site")
    check("nor does it go back over what is left there", code == 1 and "take off what is left of it here first" in said and motto() == "Two", said)
    there(f"sed '/{SERVER}/d' /etc/hosts >/root/hosts; cat /root/hosts >/etc/hosts", at=SECOND); hosts = open("/etc/hosts").read(); open("/etc/hosts", "w").write(hosts.replace(SERVER, SECOND))
    said, code = oplang("remove", going[0], SHOP, typed=f"{SHOP}\n")
    check("what is left there can go", code == 0 and there("ls /opt/oplang; getent passwd | grep -c op_shop") == "0" and motto() == "Two" and ask("/notes", cookie=cookie)[0] == 200, said)

def programs():
    """A site that starts programs of the server."""
    site, root, work = "tools.internal", f"root@{SERVER}", "oplang-work_tools.internal@"; state = f"/var/lib/oplang/{site}"
    os.rename(f"{W}/site", f"{W}/other"); os.makedirs(f"{BUILT}/tools", exist_ok=True); put(f"{W}/site/site.opl", open("tests/server/programs.opl", encoding="utf-8").read()); os.symlink(f"{BUILT}/tools", f"{W}/site/.oplang")
    names(site); there(f"echo '{SERVER} {site}' >>/etc/hosts", at=SECOND)
    tool = f"""#!/bin/bash
case $2 in
  look) echo "${{#TOOL_KEY}} $(id -un) $(touch $HOME/kept && ls $HOME) $(cat /proc/$PPID/environ /proc/*/environ 2>/dev/null | tr '\\0' '\\n' | grep -c '^\\(APP_\\|OP_\\|DATABASE_\\)') $(cat /opt/oplang/{site}/*/{{settings,own}} /opt/oplang/{site}/worker* 2>/dev/null | wc -c) $(psql -h /var/run/postgresql -U op_tools_internal -wtAc 'select 1' 2>&1 | grep -c '^1$') $(for each in postgres template1 op_tools_internal; do psql -h /var/run/postgresql -d $each -wtAc 'select 1' 2>&1; done | grep -c '^1$')" ;;
  eat) exec perl -e '$| = 1; print "eats\\n"; my @all; push @all, "x" x 1e6 while 1' ;;
  wait) echo began; until [ -e $HOME/go ]; do sleep 0.1; done; echo went on ;;
esac
"""
    for at in (SERVER, SECOND): there("cat >/usr/local/bin/tool; chmod 755 /usr/local/bin/tool", input=tool, at=at)
    def runs(): b = ask("/", site=site)[1]; return (gzip.decompress(b) if b[:2] == b"\x1f\x8b" else b).decode()
    # A server looks every 20 seconds for jobs that it was not told about, like these.
    def shows(line, seconds=45):
        """Whether the last one gets to be like this."""
        def last():
            try: return re.fullmatch(line, runs().split("\n")[-1])
            except (OSError, http.client.HTTPException): return None
        return bool(until(last, seconds))
    def start(which, at=SERVER):
        """As a job would. No route does, because then any visitor could."""
        return sql(f"with r as (insert into run (which) values ('{which}') returning id, which) insert into op_job (name, input) select 'begin', jsonb_build_object('id', id, 'which', which) from r returning 'told'", at=at, db="op_tools_internal").split()[0] == "told"
    said, code = deploy(site, f"APP_WORD={'w' * 32}\n"); trust()
    check("a site that starts programs is online, and it says which one is not there", "is not there yet" not in said and code in (0, 1) and "There is no program /usr/local/bin/there-is-none" in said, said)
    start("look"); right = shows(r"look: 1 32 opw_tools_internal kept 0 0 0 0, it ended well")
    check("a program has its own user and its own place, and gets at no settings and into no database, also not under its own name", right, (runs(), there(f"journalctl -o cat -u '{work}*' | tail -n 20")))
    start("eat"); check("one that takes too much memory ends alone", shows(r"eat: 1 eats, .*memory.*") and there(f"systemctl is-active {work}a") == "active", (runs(), there(f"journalctl -o cat -u '{work}*' | tail -n 20")))
    group = f'"/sys/fs/cgroup$(systemctl show -p ControlGroup --value {work}a)"'
    start("wait"); began = shows("wait: 1 began, ")
    check("each has limits of its own", began and there(f"cat {group}/*/cpu.max {group}/*/memory.max | sort | uniq").count("100000 100000") == 1 and "67108864" in there(f"cat {group}/*/memory.max"), there(f"ls {group}; cat {group}/*/cpu.max {group}/*/memory.max"))

    # ---- a new version comes while one runs ----
    said, code = deploy(site)
    check("an update does not end what runs", runs().endswith("wait: 1 began, ") and there(f"systemctl is-active {work}a {work}b") == "active\nactive", (said, runs(), there(f"systemctl status '{work}*' | head -n 40")))
    there(f"touch {state}/go"); check("which goes on to its end, and then the old one ends too", shows("wait: 2 went on, it ended well") and until(lambda: there(f"systemctl is-active {work}a") == "inactive", 15), (runs(), there(f"systemctl status {work}a")))
    there(f"systemctl start {work}a; sleep 1"); check("and does not start again, as after a crash", there(f"systemctl is-active {work}a") == "inactive", there(f"systemctl status {work}a"))
    check("only the new one starts with the server", there(f"systemctl is-enabled {work}a {work}b") == "disabled\nenabled")
    start("look"); check("and the new one starts them now", shows("look: 1 .*, it ended well"), runs())
    said, code = oplang("backup", root, site); there(f"rm {state}/go"); start("wait"); shows("wait: 1 began, ")
    said, code = oplang("restore", root, site, sorted(glob.glob(f"{W}/*{site}*.gz"))[-1], typed=f"{site}\n")
    check("a backup can come back, and programs start again after that", code == 0 and there(f"systemctl is-active {work}b") == "active" and start("look") and shows("look: 1 .*, it ended well"), (said, runs()))
    reboot(); check("also after a restart of the server", until(lambda: "look" in str(runs()), 40) and start("look") and shows("look: 1 .*, it ended well"), there(f"systemctl status '{work}*' | head -n 30"))

    # ---- it moves ----
    there("cat >/usr/local/share/ca-certificates/caddy.crt && update-ca-certificates" if APT else "cat >/etc/pki/ca-trust/source/anchors/caddy.pem && update-ca-trust", input=open(f"{W}/root.crt").read()); there("systemctl restart caddy")
    start("wait"); shows("wait: 1 began, "); said, code = oplang("move", root, f"root@{SECOND}", site, "site")
    check("a move ends what runs, and says why", code == 0 and until(lambda: "wait: 1 began, the server that it ran on stopped" in runs().split("\n"), 45), (said, runs()))
    check("then only the new server starts any", there(f"systemctl is-active {work}a {work}b; systemctl is-enabled {work}a {work}b") == "inactive\ninactive\ndisabled\ndisabled" and there(f"systemctl is-active {work}a", at=SECOND) == "active", there(f"systemctl status '{work}*'"))
    start("look", SECOND); check("and it does", shows("look: 1 .*, it ended well") and there(f"ls {state}", at=SECOND) == "kept", (runs(), there(f"journalctl -o cat -u '{work}*' | tail -n 20", at=SECOND)))
    said, code = oplang("remove", root, site, typed=f"{site}\n")
    check("nothing is left of it on the old one", code == 0 and remains(site) == "" and there(f"ls {state} 2>&1 | grep -c 'No such'; grep -c opw_ /etc/passwd") == "1\n0", (said, remains(site)))

there(f"echo '127.0.0.1 localhost' >>/etc/hosts"); APT = there("command -v apt-get") != ""
def selinux(at):
    """What SELinux forbade on this server since it was made. That goes on in a file, also after a restart."""
    check("SELinux is on", there("getenforce", at=at) == "Enforcing", there("sestatus", at=at))
    # Two that are not about us. Caddy makes certificates for names like shop.internal itself, and wants
    # sudo to tell the whole server to trust them. And the ssh of Fedora may not look up names of users.
    return there("grep -h 'avc:  *denied' /var/log/audit/audit.log* | grep -v 'comm=\"\\(sudo\\|unix_chkpwd\\)\".*:httpd_t:.*\\|comm=\"sshd-session\".*:sftpd_t:' | sed 's/^.*avc: /avc:/; s/ \\(pid\\|ino\\)=[^ ]*//g' | sort | uniq -c", at=at)
SERVERS = [s for s in (SERVER, SECOND) if s] if os.environ.get("SELINUX") else []
before = [selinux(s) for s in SERVERS]
{"new": new, "used": used, "backups": backups, "move": move, "programs": programs}[sys.argv[1]]()
if SERVERS: check("SELinux watches over Caddy, or not", there("ps -o context= -C caddy").split(":")[2:3] == ["unconfined_service_t" if sys.argv[1] == "new" and there("rpm -E '%{?fedora}'") == "" else "httpd_t"], there("ps -eZ | grep caddy"))
for s, had in zip(SERVERS, before): check("SELinux forbids nothing that a site or `deploy` does", (now := selinux(s)) == had, now)
finish(f"checks of a {sys.argv[1]} server")
