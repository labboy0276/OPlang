#!/bin/bash
# The half of `./oplang deploy` that runs on the server, and of backup, restore,
# move and remove. It can run as often as you like: what is there already stays,
# and visitors notice nothing.
# Usage: server.sh look deploy               whether this server will do for that
#        server.sh put example.com ID        puts the program next to this online
#        server.sh save example.com          writes out all that a site keeps
#        server.sh list example.com          which backups there are of it
#        server.sh load example.com [ID]     puts back the file `saved`, or a backup
#        server.sh save example.com before   writes out what it had until then
#        server.sh forget example.com        takes that away, once you have all of it
#        server.sh shut example.com          stops a site for good, before its last `save`
#        server.sh remove example.com saved  takes it off, with all it keeps, once you have
#                                            what `save example.com last` wrote out
# And for `move`, on the old server and on the new one, in this order:
#   old: keys example.com                    writes out what else the new one needs
#   new: put example.com ID moving           puts it there, with a first copy
#   old: reach example.com NEW ID            whether it gets to the new one
#   old: close example.com SECONDS           stops it, for so long at most, and `save`
#   new: take example.com OLD                goes on with that last copy
#   old: leave example.com NEW ID            sends visitors to the new one from now on
#   new: stay example.com                    from now on it is a site like any other
#   old: open example.com                    if any of that fails: it goes on there
#
# Everything of a site is in /opt/oplang/example.com. There are two places for
# the program, a and b, and `current` is the one that visitors get. A new version
# goes into the other one, and only gets visitors once it works.
set -euo pipefail
umask 022
# ssh brings the language of your computer along, and this reads what others say.
export LC_ALL=C.UTF-8 LANGUAGE=
say() { echo "$*" || true; }
fail() { say "error: $*" >&2; exit 1; }
# Whether something here answers on this port.
taken() { (: <"/dev/tcp/127.0.0.1/$1") 2>/dev/null; }
# Whether version $2 is $1 or newer.
newer() { [ "$(printf '%s\n' "$1" "$2" | sort -V | head -n 1)" = "$1" ]; }
has() { command -v "$1" >/dev/null; }
# The last versions of Caddy and Postgres that closed a hole. Of Postgres, that is one for each
# line that it still looks after, and for older ones that a system does. Once a week,
# tests/versions.py asks both whether this is still right.
closed_caddy=2.11.9
closed_postgres='14.25 15.20 16.16 17.12 18.7'
# Says so when this server has an older one. $1 is what Caddy says, and $2 what Postgres says, if a
# site has its database there. It is no reason to stop: the site is not better off without its update.
outdated() {
  local caddy=${1#v} postgres=$2 each last= how='apt update && apt upgrade' number='^[0-9]+\.[0-9]+(\.[0-9]+)?$'
  has apt-get || how='dnf upgrade'
  caddy=${caddy%% *} postgres=${postgres%% *}
  if [[ $caddy =~ $number ]] && ! newer $closed_caddy "$caddy"; then
    say "Note: this server has Caddy $caddy, and version $closed_caddy closed a security hole. To update it: $how. If that brings no newer one, the makers of the system have none yet, or closed the hole in their own way."
  fi
  [[ $postgres =~ $number ]] || return 0
  for each in $closed_postgres; do [ "${each%%.*}" != "${postgres%%.*}" ] || last=$each; done
  if [ -z "$last" ]; then
    # A line that is newer than all of these had no hole yet.
    newer "${closed_postgres%%.*}" "${postgres%%.*}" ||
      say "Note: this server has Postgres $postgres, and nobody closes security holes in Postgres ${postgres%%.*} any more. It needs a newer one, or a newer system."
  elif ! newer "$last" "$postgres"; then
    say "Note: this server has Postgres $postgres, and version $last closed a security hole. To update it: $how. If that brings no newer one, the makers of the system have none yet, or closed the hole in their own way."
  fi
}
# What Caddy does now, such as `running`. With `auto-restart`, it tries again and again.
state() { systemctl show -p SubState --value caddy; }
# Whether Caddy only has the settings that it came with, which show a page about Caddy.
caddyfile=/etc/caddy/Caddyfile
untouched() {
  [ -e $caddyfile ] || return 0
  if has dpkg-query; then
    [[ $(dpkg-query -W -f '${Conffiles}\n' caddy 2>/dev/null) = *"Caddyfile $(md5sum <$caddyfile | cut -d' ' -f1)"* ]]
  else
    # This names every file that is not as it came.
    rpm -q caddy >/dev/null 2>&1 && [[ $(rpm -V caddy 2>/dev/null || true) != *"$caddyfile"* ]]
  fi
}
# Where SELinux watches over Caddy, it has to know the socket for its settings, and
# those of the programs. This takes a few seconds, so only once.
allowed() {
  local at
  has semodule && selinuxenabled 2>/dev/null && [ -z "$(semodule -l | grep -x oplang)" ] || return 0
  at=$(mktemp -d)
  cat >"$at/oplang.cil" <<END
(optional oplang
  (allow httpd_t httpd_var_lib_t (sock_file (create getattr setattr unlink write)))
  (allow httpd_t var_run_t (sock_file (getattr write)))
  (allow httpd_t unconfined_service_t (unix_stream_socket (connectto))))
END
  semodule -i "$at/oplang.cil" >&2 </dev/null || fail "SELinux does not take what Caddy needs."
  rm -r "${at:?}"
}

look() {
  local os port libc caddy off
  os=$(. /etc/os-release && echo "$PRETTY_NAME") || os="something else"
  libc=$(getconf GNU_LIBC_VERSION 2>/dev/null | cut -d' ' -f2) || true
  # What programs need is what they were built with, see the Dockerfile.
  { [ -d /run/systemd/system ] && newer 2.34 "${libc:-0}" && [ "$(getconf LONG_BIT)" = 64 ]; } ||
    fail "this server has $os. It has to be Debian 12, Ubuntu 22.04, AlmaLinux 9, Rocky Linux 9 or CentOS Stream 9, or a newer one of these, or Fedora."
  if has caddy; then
    caddy=$(caddy version | sed 's/^v//; s/ .*//')
    off="apt remove caddy. Then this installs a newer one, which keeps its settings."
    has apt-get || off="dnf remove caddy. Then this installs a newer one. If its settings were changed, they are in $caddyfile.rpmsave after that."
    newer 2.9 "$caddy" || fail "this server has Caddy $caddy, and this needs 2.9 or newer. Take it off with: $off"
    if [ -r $caddyfile ] && ! untouched && ! grep -q '^[[:space:]]*admin unix/' $caddyfile &&
      # Caddy would not start with that line before SELinux knows of it, and only root can
      # change that. Someone else hears this a little later, when our half looks again as root.
      { [ $EUID = 0 ] || ! selinuxenabled 2>/dev/null; }; then
      allowed
      fail "Caddy has to take its settings from root and nobody else. The way it comes, every program on this server can change them, so one that gets hacked could take over all sites. Put this at the top of $caddyfile, or only the line in the middle if it has such a block already:
{
	admin unix//var/lib/caddy/admin.sock
}
Then restart Caddy with: systemctl restart caddy. And run this again."
    fi
  fi
  case $(state) in running | start* | reload*) return 0 ;; esac
  for port in 80 443; do
    ! taken $port || fail "another web server, such as nginx or Apache, already answers on port $port of this server. Two of them do not go together, so take that one off, or use a server of its own."
  done
}
does=$1
if [ "$does" = look ]; then
  case ${2:-deploy} in deploy | move) look ;; esac
  echo "oplang $(id -u) $(uname -m)"
  exit
fi

domain=$2 id=${3:-}
here=$(cd "$(dirname "$0")" && pwd)
# What came along can have keys in it, or all that people have saved. The other half
# takes away the rest, but not under one that is `busy`. That one does it itself.
clean() {
  case $does:$here in
    put:/var/tmp/oplang.*) rm -rf "${here:?}" ;;
    *:/var/tmp/oplang.*)
      rm -f "${here:?}"/{saved,busy}
      [ ! -e "$here/gone" ] || rm -rf "${here:?}"
      ;;
  esac
}
trap clean EXIT
# This goes on to its end when the line breaks.
trap '' HUP PIPE
[ "$(id -u)" = 0 ] || fail "only root can do this."
# Where the line broke before this began, such a folder with settings stayed.
find /var/tmp -maxdepth 1 -type d -name 'oplang.??????????' \( -user root -o -user "${SUDO_USER:-root}" \) -mmin +1440 -exec rm -rf {} + 2>/dev/null || true
[ "$does" != put ] || look
cd "$here"
# Whoever can open this could keep everyone from updating anything.
(umask 077; : >>/run/oplang-deploy.lock)
exec 9>/run/oplang-deploy.lock
flock -n 9 || { say "Someone else is putting something on this server. Waiting for that..." >&2; flock 9; }
# Nor does Ctrl-C leave a half-installed package behind.
trap '' INT
# If someone gave up while this was waiting, its folder is gone, and this ends here.
: >busy

home=/opt/oplang/$domain unit=oplang-$domain@ log=/var/log/oplang-deploy.log
sites=/etc/caddy/oplang units=/etc/systemd/system
daily=oplang-backup-$domain cache=/var/cache/oplang/$domain
old=$(readlink "$home/current" || true)
# Its database has this name, and so has the user who looks after that. Linux
# allows 32 letters.
short=${domain//./_} hash=$(printf %s "$domain" | sha256sum | cut -c1-8)
# Many people type www. too. That works if it leads to the same place.
twin=www.$domain; [ "$domain" = "${domain#www.}" ] || twin=${domain#www.}
# If a move does not come to its end, this lets the site go on.
opener=oplang-open-$domain
name=op_$short
[ ${#name} -le 32 ] || name=${name:0:23}_$hash
# The program is another user in each of the two places. So whoever breaks into
# the old version during an update cannot look into the new one.
[ ${#short} -le 28 ] || short=${short:0:19}_$hash
user() { echo "op$1_$short"; }
# What starts the programs of the server that a site names is a service of its own, with a user of
# its own. No domain has a _ in it, so no other site has a service with this name.
worker=opw_$short works=oplang-work_$domain@
# Whether the version in place $1 starts any.
starts() { [ -n "$1" ] && [ -e "$home/$1/programs" ]; }
# Makes all of them, unless they are there.
accounts() {
  local each
  for each in "$name" "$(user a)" "$(user b)" $([ ! -e programs ] || echo "$worker"); do
    id -u "$each" >/dev/null 2>&1 || useradd --system --user-group --no-create-home --home-dir /nonexistent --shell /usr/sbin/nologin "$each"
  done
}
# The place that visitors do not get.
spare=a; [ "$old" != a ] || spare=b
# The way from Caddy to the program: a socket, with .a or .b behind this name.
door=/run/oplang/$name
# What systemd does not let the programs of a site do. They can use the network
# and their own database, and nothing else here.
safe='CapabilityBoundingSet=
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=yes
PrivateTmp=yes
PrivateDevices=yes
ProtectProc=invisible
ProtectClock=yes
ProtectHostname=yes
ProtectControlGroups=yes
ProtectKernelLogs=yes
ProtectKernelModules=yes
ProtectKernelTunables=yes
LockPersonality=yes
MemoryDenyWriteExecute=yes
RemoveIPC=yes
RestrictAddressFamilies=AF_INET AF_INET6 AF_UNIX
RestrictNamespaces=yes
RestrictRealtime=yes
RestrictSUIDSGID=yes
SystemCallArchitectures=native
SystemCallFilter=@system-service
SystemCallErrorNumber=EPERM
UMask=0077'
# Runs something shut in like that, with more for systemd in $1, which wins over what is
# above. Nothing of it goes on after that. systemd puts something else for each $ in the
# command.
within() {
  local all=() each
  while read -r each; do all+=(-p "$each"); done <<<"$safe"$'\n'"$1"
  shift
  systemd-run --quiet --wait --pipe --collect "${all[@]}" "$@"
}
# Runs the program in place $1, a or b, as the user that it has there, with its
# settings, and with those in the file $other for this time.
other=
run() {
  local at=$home/$1 more
  more="User=$(user "$1")
EnvironmentFile=$at/settings
EnvironmentFile=$at/own"
  shift
  within "$more${other:+$'\n'EnvironmentFile=$other}" "$at/app" "$@" </dev/null
}
# Does something that says a lot, which only matters if it fails.
quietly() { "$@" >>"$log" 2>&1 </dev/null 9>&- || { tail -n 15 "$log" >&2 || true; fail "this did not work: $*. All of it is in $log on the server."; }; }
# Keeps what comes in, in a file that only root can read, and with $2 that group.
secret() { (umask 077; cat >"$1.new"); [ -z "${2:-}" ] || { chgrp "$2" "$1.new"; chmod 640 "$1.new"; }; sync "$1.new"; mv "$1.new" "$1"; }
# Puts file $1 at $2, as a whole or not at all. The version that visitors have
# needs it too, so half of it would be bad when the disk is full, or the power fails.
place() { install -m 644 "$1" "${2%/*}/.oplang" && sync "${2%/*}/.oplang" && mv "${2%/*}/.oplang" "$2"; }
# The value of $1 in file $2, if it has no special characters.
setting() { sed -n "s/^$1=\"\(.*\)\"\$/\1/p" "$2" 2>/dev/null || true; }
# Whether file $2 is there, with the same text as $1. Not every system has `cmp`.
same() { [ -e "$2" ] && [ "$(<"$1")" = "$(<"$2")" ]; }
# What someone said since this began. A program can say anything, also what a
# terminal takes for a command. All that stands together goes at once, or two halves
# could meet once what was between them is gone.
began=$(date +%s)
# Where this ends with >&2, it needs `|| true`: if the line broke, nobody hears it, and
# that must not be the end.
plain() { LC_ALL=C sed -E 's/[\x00-\x08\x0b-\x1f\x7f]//g; s/\xc2+[\x80-\x9f]+//g'; }
heard() { journalctl --sync 2>/dev/null || true; journalctl -q -u "$1" --since "@$began" -o cat | plain || true; }
# Stops these for good. One by one, because an older systemd does nothing at all
# when one of them is not there.
off() { local each; for each; do systemctl -q disable --now "$each" 2>/dev/null || true; done; }
# Lets the version in place $1 start programs, if it has any. What goes wrong is in $wrong.
start_worker() {
  starts "$1" || return 0
  systemctl -q enable "$works$1.service"
  if ! systemctl restart "$works$1.service" 2>/dev/null; then
    heard "$works$1" | tail -n 15 >&2 || true
    wrong="the site works, but what starts its programs does not, for the reason above"
  else
    heard "$works$1" | grep -E '^\[note\] (There is no program|Nothing keeps|The system does not let)' | sort -u >&2 || true
  fi
}
# Starts the program in place $1. If its front page does not work, this says why.
trouble() {
  local code
  systemctl start "$unit$1.service" 2>/dev/null || { echo "it does not start"; return; }
  code=$(curl -s -o /dev/null -m 40 -w '%{http_code}' --unix-socket "$door.$1" -H "Host: $domain" -H 'X-Forwarded-For: 127.0.0.1' http://localhost/) || true
  case $code in [1-4]??) ;; 5??) echo "its front page fails with $code" ;; *) echo "its front page does not answer" ;; esac
}

# ---- the database ----
# As the one who may do everything there, so with nothing that a site could have put
# into a database: only what Postgres comes with.
sql() { (cd / && runuser -u postgres -- env PGOPTIONS='-c client_min_messages=error -c search_path=pg_catalog' psql -qtAX -v ON_ERROR_STOP=1 ${2:+-d "$2"} -c "$1"); }
# Does what comes in, in database $1, as the one who owns it, or as $as. A backup can be from
# someone who broke into another server, and have commands for psql in it, which start
# programs, read files and go elsewhere. psql is told to take none, see `load`. And should
# it still do so, this is the user of the place that nobody uses now, who gets into the
# database, and at nothing else: psql is the only process that it can have, there is no
# network, and no files but the ones that it needs to run. These are all folders: where
# SELinux is on, systemd cannot put a single file there.
shut_in='TasksMax=1
PrivateNetwork=yes
ProtectSystem=no
TemporaryFileSystem=/:ro
BindReadOnlyPaths=/usr -/bin -/lib -/lib64 -/etc/alternatives -/etc/postgresql -/etc/postgresql-common -/run/postgresql -/run/postgresql:/var/run/postgresql'
own_sql() { within "User=$(user $spare)"$'\n'"$shut_in" psql -qX -v ON_ERROR_STOP=1 -o /dev/null -U "${as:-$name}" -d "$1" "${@:2}" -f -; }
# A backup goes in as this one, who has the new database and nothing else. As the one who has the
# database of the site, it could end the one transaction that it is in, and then take that one away.
loader=$name.load
# Whether that is on this server. With a DATABASE_URL, it can be anywhere, and a
# program without tables has none.
stored() { grep -qs '^DATABASE_URL=' "$home/${1:-$old}/own"; }
# Whether there is a Postgres, with a place for databases.
postgres() { sql 'select 1' >/dev/null 2>&1 || [ -n "$(pg_lsclusters -h 2>/dev/null || ls /var/lib/pgsql/{,*/}data/PG_VERSION 2>/dev/null || true)" ]; }
# Whether it has database $1. No answer is not a no: what is not there gets no copy
# before the rest goes.
exists() {
  local said
  postgres || return 1
  said=$(sql "select 1 from pg_database where datname = '$1'") || fail "Postgres does not say whether there is a database $1, for the reason above."
  [ -n "$said" ]
}
# Makes database $1, which only this site gets into, or only $2.
database() {
  sql "create database \"$1\" owner \"${2:-$name}\" template template0 encoding 'UTF8' locale 'C.UTF-8'"
  sql "revoke all on database \"$1\" from public"
}
# Takes database $1 away, also when the program is in there. It can get into all
# that are of its site.
drop() { sql "drop database if exists \"$1\" with (force)"; }
# How the program gets to database $1. Postgres knows it by its user, so there is
# no password.
address() { echo "DATABASE_URL=postgres://$name@%2Fvar%2Frun%2Fpostgresql:$(sql 'show port')/$1"; }
# Gives a file of Postgres the content of file $2, all of it or nothing, also when the
# power fails. As the user of Postgres, who has that folder: a link in there could lead root anywhere.
rewrite() { same "$2" "$1" || (cd / && runuser -u postgres -- sh -c 'rm -f "$1.oplang" && cp -p "$1" "$1.oplang" && cat >"$1.oplang" && sync "$1.oplang" && mv "$1.oplang" "$1"' sh "$1") <"$2"; }
# Lets all users of this site in as the one who has its database. With `loading`, also as
# the one who puts a backup into its new database: only while that goes on, so every other
# call takes that away again. With `out`, there is no such site any more.
let_in() {
  local each people rules all workers who was
  people=$(sql 'show ident_file') rules=$(sql 'show hba_file')
  [ -n "$people" ] && [ -n "$rules" ] || return 1
  if [ "${1:-}" = out ]; then
    sed "/^oplang [^ ]* $name\$/d; /^oplang [^ ]* ${loader//./\\.}\$/d" "$people" >people
  else
    who=("$name $name" "$(user a) $name" "$(user b) $name")
    [ "${1:-}" != loading ] || who+=("$(user a) $loader" "$(user b) $loader")
    # The last one ends a last line that has no end.
    sed -e "/^oplang [^ ]* ${loader//./\\.}\$/d" -e '$a\' "$people" >people
    for each in "${who[@]}"; do grep -qx "oplang $each" people || echo "oplang $each" >>people; done
  fi
  # Each site has a line of its own, for its own databases. One for all of them, as in
  # older versions, has to name a group. Before Postgres 15, a site could put anyone into
  # that, such as `postgres`, who then got in nowhere.
  # No role of a site has a dot in its name, so these are the ones that put a backup into its new
  # database just now. Of another site, they are left from a restore that was cut off, until that site comes by again.
  all=$(sed -n -e 's/^oplang [^ ]* \(op_[^ .]*\)$/local \1,\1.new,\1.before \1 peer map=oplang/p' -e 's/^oplang [^ ]* \(op_[^ .]*\)\.load$/local \1.new \1.load peer map=oplang/p' people | sort -u)
  # What starts programs has a password. By its user, those programs would get in too, and with any
  # database they could give it another password.
  # Only names as this makes them. Whoever may make roles in this Postgres could give one a name that is a line of its own here.
  workers=$(sql "select format('local all %s scram-sha-256 # oplang', rolname) from pg_roles where rolname ~ '^opw_[a-z0-9_-]+\$' order by 1")
  all+=${workers:+$'\n'$workers}
  # The first line that fits counts, so these have to be at the top.
  {
    [ -z "$all" ] || printf '# Made by `oplang deploy`: which users are which site is in %s.\n%s\n' "${people##*/}" "$all"
    sed '/^# Made by `oplang deploy`: which users are which site is in /d; /^local .* peer map=oplang$/d; /^local .* scram-sha-256 # oplang$/d' "$rules"
  } >rules
  rewrite "$people" people
  rewrite "$rules" rules
  was=$(sql 'select pg_conf_load_time()')
  sql 'select pg_reload_conf()' >/dev/null
  # Postgres reads them a moment later, and the one who loads comes at once. Whoever gets in
  # after it has read them is told a new time.
  [ "${1:-}" != loading ] || for each in {1..50}; do [ "$(sql 'select pg_conf_load_time()')" = "$was" ] || break; sleep 0.1; done
}
# Puts what was saved into a new database, next to the one that the site has, and
# lets them change places if the program works with it. What the site had stays until
# all of it is on your computer. A copy from before this would not have what people
# save while it runs. With `all`, that is really all. In a backup, mail that has not
# gone out is of another day, and has gone out since. So have jobs run whose time has
# come by now. And who was signed in then may have signed out, or have been thrown out,
# and a link that works once may have been used.
# What a backup can still get at outside its own database, once the program works with it: the
# password and the settings of the site's role, and what the database of the site is set to.
role_is() { sql "select rolpassword is null, array(select setconfig::text from pg_db_role_setting where setrole = r.oid and setdatabase = 0) from pg_authid r where rolname = '$name'"; }
set_to() { sql "select datconnlimit, datallowconn, datistemplate, datacl, array(select setrole::text || setconfig::text from pg_db_role_setting where setdatabase = d.oid order by 1) from pg_database d where datname = '$name'"; }
# Whether the first is as $role_was says, and with `all` the second as $set_was says. If not, this
# takes away what the backup gave them, and says so.
unchanged() {
  local ok=yes
  [ "$(role_is)" = "$role_was" ] || { ok=; sql "alter role \"$name\" password null; alter role \"$name\" reset all"; }
  [ -z "${1:-}" ] || [ "$(set_to)" = "$set_was" ] || { ok=; sql "alter database \"$name\" reset all; alter role \"$name\" in database \"$name\" reset all; alter database \"$name\" connection limit -1 allow_connections true is_template false"; }
  [ -z "$ok" ] || return 0
  say "Note: this backup changed who gets into the database of $domain, or what that is set to. The password and the settings that it gave them are gone again." >&2 || true
  [ "$(role_is)" = "$role_was" ] && { [ -z "${1:-}" ] || [ "$(set_to)" = "$set_was" ]; } || say "Note: not all of that is as it was before. To look at it: sudo -u postgres psql -c '\\du $name' -c '\\l $name' -c '\\drds'" >&2 || true
  return 1
}
# No other site has a name like these two.
load() {
  local next=$name.new before=$name.before word why role_was set_was
  id -u "$(user a)" >/dev/null 2>&1 || fail "an older version of OPlang put $domain here. Run ./oplang deploy first."
  [[ $(gzip -dc saved | tail -c 2000) = *'PostgreSQL database dump complete'* ]] || fail "this backup is not whole, or has no database in it. Nothing was changed."
  # Versions from before August 2025 cannot be told to take nothing else from a backup.
  [[ $(psql --help=commands) = *'\restrict '* ]] ||
    fail "Postgres on this server is from before August 2025. That one also does what a backup says to programs and files of the server, and this backup can be from someone who broke into the place where it was. Update it with: $(has apt-get && echo 'apt update && apt upgrade' || echo 'dnf upgrade'). Then run this again. Nothing was changed."
  # The first copy of a move is only there to try it.
  [ ! -e "$home/coming" ] || drop "$before"
  ! exists "$before" || fail "what $domain had before its last restore is still here, and nobody has got it yet. Run this again, which gets it first."
  say "Putting it into the database..."
  let_in loading
  role_was=$(role_is) set_was=$(set_to)
  drop "$next"
  sql "drop role if exists \"$loader\""
  sql "create role \"$loader\" login"
  database "$next" "$loader"
  spoiled() { rm -f "${home:?}/other"; drop "$next"; sql "drop role if exists \"$loader\""; let_in || true; unchanged all || true; fail "$1, for the reason above. Nothing was changed."; }
  # After this word, psql takes only what is for the database. Newer backups say a word of
  # their own for that, at their head and at their end, but that is known to whoever wrote
  # them.
  word=$(od -An -N16 -tx1 /dev/urandom | tr -d ' \n')
  {
    printf '\\restrict %s\n' "$word"
    # Nor does a Postgres older than the one that it is from know the first of these.
    gzip -dc saved | sed -e '1,/^SET client_encoding/{/^SET transaction_timeout/d;/^\\restrict /d}' -e '/^-- PostgreSQL database dump complete$/,${/^\\unrestrict /d}'
  } | as=$loader own_sql "$next" -1 || spoiled "the database does not take this backup"
  for each in op_mail op_session op_token 'op_job where due <= now()'; do
    [ "${1:-}" = all ] || as=$loader own_sql "$next" <<<"do \$\$ begin if to_regclass('${each%% *}') is not null then delete from $each; end if; end \$\$" || spoiled "the database does not take this backup"
  done
  # From here on it is a database of the site. This runs nothing that is in there.
  sql "reassign owned by \"$loader\" to \"$name\"; drop owned by \"$loader\"" "$next" || spoiled "the database does not give this backup to the site"
  sql "alter database \"$next\" owner to \"$name\"; alter database \"$next\" reset all; drop role \"$loader\"" || spoiled "the database does not give this backup to the site"
  # Nobody loads any more, so nobody gets in as that one.
  let_in
  # The program can be newer than what was saved. Where SELinux is on, systemd
  # reads nothing in /var/tmp.
  other=$home/other
  address "$next" | secret "$other"
  run "$old" migrate >/dev/null || spoiled "the program does not go with this backup"
  rm "${other:?}"; other=
  # Until it has looked at the new tables, Postgres takes long ways through them.
  own_sql "$next" <<<'set client_min_messages = error; analyze' || spoiled "the database cannot look at this backup"
  # Before the program starts again: what it is told when it gets in stays for as long as it is in.
  unchanged all || spoiled "this backup is not put back"
  # Whoever comes now waits until the program is back.
  ! starts "$old" || systemctl stop "$works$old.service"
  systemctl stop "$unit$old".{socket,service}
  swap "$next" "$before" || { unchanged all || true; systemctl start "$unit$old.service" || true; again; spoiled "someone keeps the database busy"; }
  why=$(trouble "$old")
  if [ -n "$why" ]; then
    heard "$unit$old.*" | tail -n 15 >&2 || true
    systemctl stop "$unit$old".{socket,service}
    swap "$before" "$next"
    unchanged all || true
    systemctl start "$unit$old.service" || true
    again
    drop "$next"
    fail "with this backup, $why. So the site has the data again that it had before."
  fi
  again
  unchanged || true
  [ ! -e "$home/coming" ] || drop "$before"
}
# The programs can start again too. While a site moves here, they only do so on the old server.
again() { [ -e "$home/coming" ] || start_worker "$old"; }
# Database $1 becomes the one of the site, and that one gets the name $2.
swap() {
  sql "select count(pg_terminate_backend(pid)) from pg_stat_activity where datname in ('$name', '$1')" >/dev/null
  sql "alter database \"$name\" rename to \"$2\"; alter database \"$1\" rename to \"$name\""
}

# ---- backups ----
# How backup.sh runs: as the user who has the database, which the program is not.
# So whoever breaks into the program cannot get at the backups.
keeper="User=$name
EnvironmentFile=$home/backup
CacheDirectory=oplang/$domain
CacheDirectoryMode=0700"
keep() {
  mkdir -p "$home"
  place backup.sh "$home/backup.sh"
  # An older `deploy` did not know backups.
  [ -e "$home/backup" ] || secret "$home/backup" "$name" </dev/null
  [ ! -e "$home/$old/settings" ] || { chgrp "$name" "$home/$old/settings"; chmod 640 "$home/$old/settings"; }
  within "$keeper" /bin/bash "$home/backup.sh" "$1" "$domain" "${@:2}"
}
# Whether the site has a place for backups, and something to put there.
backed_up() { [ -n "$(setting OP_BACKUP "$home/backup")" ] && stored "$1"; }
# Sets up the daily backup of the program in place $1, or takes it away. If it
# does not work, $wrong says so.
wrong=
backups() {
  local code=0
  if ! backed_up "$1"; then
    off "$daily.timer"
    if stored "$1"; then
      say "Note: nothing makes backups of $domain by itself yet. SERVER.md says how to set that up, with OP_BACKUP."
    elif [ -n "$(setting OP_BACKUP "$home/backup")" ]; then
      say "Note: OP_BACKUP does nothing here, because $domain has no database on this server. If it is somewhere else, it needs backups there."
    fi
    return 0
  fi
  place backup.sh "$home/backup.sh"
  {
    printf '# Made by `oplang deploy`, which writes it again each time.\n[Unit]\nDescription=%s, the daily backup\nAfter=network-online.target postgresql.service\nWants=network-online.target\n\n' "$domain"
    printf '[Service]\nType=oneshot\nExecStart=/bin/bash %s make %s\n# One that hangs must not keep the next ones from being made.\nTimeoutStartSec=12h\nNice=19\n%s\n' "$home/backup.sh" "$domain" "$keeper"$'\n'"$safe"
  } >service
  cat >timer <<END
# Made by \`oplang deploy\`, which writes it again each time.
[Unit]
Description=$domain, when its daily backup is made

[Timer]
# Not all sites at once.
OnCalendar=daily
RandomizedDelaySec=5h
# If the server was off then, as soon as it is on again.
Persistent=yes

[Install]
WantedBy=timers.target
END
  for each in service timer; do place $each "$units/$daily.$each"; done
  systemctl daemon-reload
  systemctl -q enable --now "$daily.timer"
  # One right now shows whether it works with these settings.
  if [ ! "$cache/last" -nt "$home/backup" ]; then
    say "Making the first backup..."
    timeout 120 systemctl start "$daily.service" 2>/dev/null || code=$?
    [ $code != 124 ] || { say "It takes long, so it goes on by itself. To see how it went: journalctl -u $daily"; return 0; }
    [ $code = 0 ] || { heard "$daily" | grep -v '^$' | tail -n 8 >&2 || true; let_us_in >&2; wrong="the site is online, but its backup does not work, for the reason above. Correct that, and run this again"; }
  elif [ -n "$(find "$cache/last" -mmin +2880)" ]; then
    journalctl -q -u "$daily" -n 8 -o cat | plain >&2 || true
    wrong="the site is online, but its last backup is from $(date -u -r "$cache/last" '+%Y-%m-%d'). The log above says why"
  fi
}
# What another server with backups needs, so that this one gets in there. The key can
# be from a server where the site was before, and only one line of that counts.
let_us_in() {
  [ -e "$home/backup.key" ] || return 0
  say "The other server has to let this one in. For that, add this line there to the file .ssh/authorized_keys of that user:"
  say "restrict,command=\"internal-sftp\" $(head -n 1 "$home/backup.key.pub" | plain)"
}

# ---- how visitors get there ----
# Who a visitor is, for the program in place $1. Another proxy in front says who,
# and so does the server where the site was before. Nobody else is believed.
visitor() {
  local behind from= header=X-Forwarded-For
  behind=$(setting OP_BEHIND "$home/$1/settings")
  case $behind in
    '') ;;
    cloudflare) from=$(grep -v '^#' cloudflare | tr '\n' ' ') header=CF-Connecting-IP ;;
    # The compiler only lets addresses through, but a server where it was before does not.
    *[!0-9a-fA-F.:/,\ ]*) ;;
    *) from=${behind//,/ } ;;
  esac
  printf '\tvars visitor {remote_host}\n'
  [ -z "$from" ] || printf '\t@behind {\n\t\tremote_ip %s\n\t\theader %s *\n\t}\n\tvars @behind visitor {header.%s}\n' "$from" $header $header
  [ ! -s "$home/from" ] || printf '\t@before {\n\t\tremote_ip %s\n\t\theader X-Forwarded-For *\n\t}\n\tvars @before visitor {header.X-Forwarded-For}\n' "$(cat "$home/from")"
}
# So that `oplang deploy` can see whether the domain leads here.
asked() {
  cat <<END
	@deploy header Oplang-Deploy {file.$home/current/id}
	header @deploy Oplang-Visitor {remote_host}
	respond @deploy "here {header.Oplang-Deploy}"
END
}
# Scripts of others can have an address of their own, which leads to the same program.
# The compiler only lets a plain name through, but a server where it was before does not.
guest() {
  local at
  at=$(setting OP_GUESTS "$home/$1/settings") at=${at#https://}
  [[ $at =~ ^([a-z0-9-]+\.)+[a-z0-9-]+$ && $at != "$domain" && $at != "$twin" && ! -e $sites/$at ]] || return 0
  echo "$at"
}
guests() {
  local at
  at=$(guest "$1"); [ -n "$at" ] || return 0
  printf 'https://%s {\n%s\n\tvars place {file.%s}\n\treverse_proxy unix/%s.{vars.place} {\n\t\theader_up X-Forwarded-For {vars.visitor}\n\t\ttransport http {\n\t\t\tkeepalive 10s\n\t\t}\n\t}\n}\n' "$at" "$(visitor "$1")" "$home/current/place" "$door"
}
# What Caddy has to know about the site, with the program in place $1. It looks up
# a or b for every request, so that it never has to load its settings again for
# an update. That would end connections that are just made.
site() {
  cat <<END
# Made by \`oplang deploy\`, which writes it again each time.
$domain {
$(asked)
	encode zstd gzip
$(visitor "$1")
	vars place {file.$home/current/place}
	reverse_proxy unix/$door.{vars.place} {
		header_up X-Forwarded-For {vars.visitor}
		# If more come at once than the socket has room for.
		lb_try_duration 10s
		transport http {
			# The program ends a connection that nobody uses after 15 seconds.
			# Caddy has to be first, or it sends a request just when that happens.
			keepalive 10s
			# If the program is gone, visitors wait until it is back, but not
			# forever. After a payment, an answer can take 78 seconds.
			response_header_timeout 100s
		}
	}
}
END
  guests "$1"
}
# The same while the site is moving, with the program in place $1. On the new server too, because
# what someone saves there would be gone when the last copy comes. Scripts of others hear it too.
closed() {
  local at
  cat <<END
$domain {
$(asked)
	header Content-Type "text/html; charset=utf-8"
	header Retry-After 20
	respond \`<!DOCTYPE html><html><head><meta name="viewport" content="width=device-width"><meta http-equiv="refresh" content="10"><title>$domain</title></head><body><p>This site is moving to another server. It is back in a minute.</p></body></html>\` 503
}
END
  at=$(guest "$1"); [ -z "$at" ] || printf 'https://%s {\n\theader Retry-After 20\n\trespond 503\n}\n' "$at"
}
# The same once it has moved to the server at $1: everyone who still comes here gets there. The new one
# knows both names, and has a certificate for the first one for sure.
moved() {
  local each
  echo '# It is on another server now, since `oplang move`.'
  for each in "$domain" $(guest "$old"); do
    [ "$each" = "$domain" ] || each=https://$each
    cat <<END
$each {
$(visitor "$old")
	reverse_proxy https://$1 {
		header_up Host {host}
		header_up X-Forwarded-For {vars.visitor}
		transport http {
			tls_server_name $domain
		}
	}
}
END
  done
}
# Has Caddy look at its settings again. While it is just starting, systemd would do
# nothing, and call that a success. And when its port is taken, Caddy first says that it
# is ready, and then ends.
reread() {
  case $(state) in start*) systemctl start caddy || true ;; esac
  case $(state) in
    running | reload*) systemctl reload-or-restart caddy ;;
    *) systemctl restart caddy && sleep 0.5 && [ "$(state)" = running ] ;;
  esac
}
# Gives Caddy file $1 as what it has to know. If it refuses that, or if there is no room
# for it, all stays as it was. Up to then, that only has another name, which Caddy does
# not look at. So it can come back also when the disk is full.
tell() {
  local at=$sites/$domain was=$sites/.before
  rm -f "${was:?}"
  [ ! -e "$at" ] || ln "$at" "$was" || return 1
  place "$1" "$at" || { rm -f "${was:?}"; return 1; }
  ! reread || { rm -f "${was:?}"; return 0; }
  if [ -e "$was" ]; then mv "$was" "$at"; else rm "${at:?}"; fi
  # The second is how it said that before version 2.11.
  heard caddy | grep '"level":"error"\|^Error: ' >&2 || true
  # It can have been off before this. Then the old file may still work.
  systemctl -q is-active caddy || systemctl start caddy 2>/dev/null || say "Caddy does not run, so nobody can reach any site on this server." >&2
  return 1
}
# Whether the site answers here, with HTTPS. Without a certificate, it does not.
certified() { curl -sk -o /dev/null -m 9 --resolve "$domain:443:127.0.0.1" -H "Oplang-Deploy: $id" "https://$domain/"; }
# Where Caddy keeps its certificates, and which of those in folder $1 are of this
# site, with the program in place $2. The one with or without www. can be a site too, and
# so can the address for scripts of others, or the www. of one: a certificate that comes
# from another server must not take the place of theirs. Caddy only makes plain names.
# Any other is from someone who broke into the server where the site was, and wants
# `tar` to take it for something to do.
storage=/var/lib/caddy/.local/share/caddy
certificates() {
  local all=("$domain") one at
  [ -e "$sites/$twin" ] || all+=("$twin")
  one=$(guest "$2")
  [ -z "$one" ] || grep -rqsxF --exclude="$domain" -e "$one {" -e "https://$one {" $sites || all+=("$one")
  (cd "$1" 2>/dev/null && for one in "${all[@]}"; do
    for at in certificates/*/"$one"; do ! [[ -d $at && $at =~ ^[A-Za-z0-9/_@.-]+$ ]] || echo "$at"; done
  done) || true
}
# What is in the site's file for Caddy, $1, next to the site itself: www., if that leads there.
others() { sed "/^$domain {\$/,/^}\$/d; /^https:.* {\$/,/^}\$/d" "$1"; }
# Nothing has to let the site go on by itself any more.
settled() { off "$opener.timer"; rm -f "${units:?}/${opener:?}".{service,timer}; }
# The command that gives Caddy the site back. It can stop anywhere, and be run again. On
# the same disk, it is one step that takes no room. On another one, that can be full.
back() {
  if [ "$(stat -c %d "$home")" = "$(stat -c %d $sites)" ]; then echo "mv '$home/site' '$sites/$domain'"
  else echo "install -m 644 '$home/site' '$sites/.oplang' && mv '$sites/.oplang' '$sites/$domain' && rm '$home/site'"; fi
}
# The site goes on here, after a move that did not get to its end. If this does not get
# there either, the timer still does it.
goes_on() {
  systemctl start "$unit$old.service"
  start_worker "$old"
  [ -z "$wrong" ] || say "error: $wrong." >&2
  # An empty one is from an older version, when the disk was full.
  [ ! -s "$home/site" ] || sh -c "$(back)"
  reread
  settled
}
# Nobody gets to the site any more, and nothing of it runs.
shut() {
  settled
  [ ! -e "${sites:?}/${domain:?}" ] || { rm "${sites:?}/${domain:?}"; reread; }
  systemctl stop "$opener.service" "$daily.service" 2>/dev/null || true
  off "$daily.timer" "$works"{a,b}.service "$unit"{a,b}.{socket,service}
}

# ---- everything but putting it online ----
if [ "$does" != put ]; then
  case $does:$id in
    shut:* | forget:* | remove:*) ;;
    # Whatever is there, before it is taken off.
    save:last | save:before) ;;
    *)
      [ -n "$old" ] || fail "there is no $domain on this server."
      [ ! -e "$home/moved" ] || fail "$domain has moved from this server to $(cat "$home/moved"). If that did not get to its end, run ./oplang deploy with that one."
      ;;
  esac
fi
case $does in
  put) ;;
  save)
    what=$name; stored || what=nothing
    case $id in
      before) what=$name.before; exists "$what" || exit 5 ;;
      # That can be less than a site has, after a `remove` that did not get to its end. Or
      # more, when an older one left the database here, but not its users.
      last) what=nothing; ! exists "$name" || what=$name; [ "$what$old" != nothing ] || exit 5 ;;
    esac
    if [ -n "$id" ]; then
      accounts
      [ $what = nothing ] || let_in
    fi
    [ "$id $what" != "last $name" ] || stored || say "Note: no program uses the database $name any more. It goes too, and this copy has all of it. If $domain has another one, in a DATABASE_URL, that one stays, and is not in here." >&2
    ! keep print "$what" | gzip || exit 0
    [ "$id" != before ] || say "What $domain had before is in the database $what. If nobody needs that, this takes it away: sudo -u postgres dropdb $what" >&2
    exit 1
    ;;
  list)
    backed_up "$old" || fail "there are no backups of $domain that were made by themselves, because it has no OP_BACKUP, or no database on this server."
    keep list
    exit
    ;;
  load)
    stored || fail "the database of $domain is not on this server, because it has a DATABASE_URL, or no tables. If it is somewhere else, put the backup back there."
    [ -z "$id" ] || { say "Fetching it..."; (umask 077; keep get "$id" | gzip -1 >saved); }
    load
    [ -z "$wrong" ] || say "error: $wrong." >&2
    exit
    ;;
  forget) drop "$name.before"; exit ;;
  shut) say "Stopping it..."; shut; exit ;;
  remove)
    # Whoever asks for this says whether there is a copy.
    [ "$id" = saved ] || ! exists "$name" || fail "$domain has a database now, and nobody has a copy of it. Run this again, which makes one first."
    say "Taking it off..."
    shut
    certificates $storage "$old" | while read -r each; do rm -rf "${storage:?}/${each:?}"; done
    rm -f "${units:?}/${works:?}.service" "${units:?}/${unit:?}".{socket,service} "${units:?}/${daily:?}".{service,timer}
    systemctl daemon-reload
    systemctl reset-failed "$daily.service" "$works"{a,b}.service "$unit"{a,b}.{socket,service} 2>/dev/null || true
    # This can stop anywhere, and is done again then. So each step only needs what is
    # still there after the ones before it.
    if postgres; then
      # What it had before its last restore is not among these. If that is here after all,
      # nobody has it, and then the role cannot go either.
      for each in "$name"{,.new}; do drop "$each"; done
      sql "drop role if exists \"$loader\""
      sql "drop role if exists \"$worker\""
      sql "drop role if exists \"$name\""
      let_in out
    fi
    # From here on there is no program.
    rm -f "${home:?}/current"
    rm -rf "/var/cache/oplang/${domain:?}" "/var/lib/oplang/${domain:?}" "/opt/oplang/${domain:?}"
    for each in "$name" "$(user a)" "$(user b)" "$worker"; do
      id -u "$each" >/dev/null 2>&1 || continue
      # Such as a `psql` that someone still has open, now without a database.
      for _ in $(seq 20); do pkill -KILL -u "$each" 2>/dev/null || break; sleep 0.1; done
      userdel "$each"
    done
    exit
    ;;
  keys)
    # Its settings, the key for another server with backups, and the certificate.
    # Until the domain leads to the new server, that one cannot get one itself.
    [ -e "$home/backup" ] || secret "$home/backup" "$name" </dev/null
    all=(-C "$home/$old" settings -C "$home" backup)
    [ ! -e "$home/backup.key" ] || all+=(backup.key backup.key.pub)
    mapfile -t those < <(certificates $storage "$old")
    [ ${#those[@]} = 0 ] || all+=(-C $storage "${those[@]}")
    # With -z, half of it is not taken for all of it.
    tar -czf - "${all[@]}"
    exit
    ;;
  reach)
    at=$(getent ahosts "$3" | awk 'NR == 1 { print $1 }') || true
    [ -n "$at" ] || fail "this server does not know a server with the name $3. Use the address of the new one, like root@203.0.113.7."
    # Only with a certificate that is right, because Caddy will want one too.
    said=$(curl -sS -m 20 -D heads --resolve "$domain:443:$at" -H "Oplang-Deploy: $4" "https://$domain/" 2>&1) || true
    [ "$said" = "here $4" ] || fail "this server does not get to the new one, at $at: ${said:-it does not answer}. If there is a firewall in front of that one, it has to let port 443 through. Nothing has changed for visitors."
    echo "at $at"
    sed -n 's/^oplang-visitor: *\([0-9a-fA-F.:]*\).*/visitor \1/Ip' heads
    exit
    ;;
  close)
    settled
    [ -s "$home/site" ] || place "$sites/$domain" "$home/site"
    # If nobody comes back to say how it went, the site goes on by itself. Also when
    # this server starts again in the meantime. But not while `leave` is at work, which
    # has that lock, or once it is done.
    cat >service <<END
# Made by \`oplang move\`.
[Unit]
Description=$domain, which goes on here if its move does not get to an end

[Service]
Type=oneshot
UMask=0077
ExecStart=/usr/bin/flock /run/oplang-deploy.lock /bin/sh -c "[ -e '$home/moved' ] || [ ! -s '$home/site' ] || { $(back); systemctl start '$unit$old.service' caddy$(! starts "$old" || echo " '$works$old.service'"); systemctl reload-or-restart caddy; }"
END
    printf '# Made by `oplang move`.\n[Unit]\nDescription=%s, when it goes on here\n\n[Timer]\nOnActiveSec=%s\nAccuracySec=1\n\n[Install]\nWantedBy=timers.target\n' "$domain" "$3" >timer
    for each in service timer; do place $each "$units/$opener.$each"; done
    systemctl daemon-reload
    systemctl -q enable --now "$opener.timer"
    { others "$home/site"; closed "$old"; } >page
    tell page || { rm "${home:?}/site"; settled; fail "Caddy does not take the page that says so. So $domain goes on here."; }
    # First, because how its programs ended has to come along too.
    ! starts "$old" || systemctl stop "$works$old.service"
    systemctl stop "$unit$old".{socket,service}
    exit
    ;;
  open) goes_on; say "$domain goes on where it was."; exit ;;
  leave)
    [ -e "$home/site" ] || fail "copying it took too long, so $domain went on here by itself, and people may have saved something since. Try again when it is less busy."
    at=$3; [[ $at != *:* ]] || at="[$at]"
    { others "$home/site"; moved "$at"; } >gone
    if ! tell gone || [ "$(curl -sk -m 20 --resolve "$domain:443:127.0.0.1" -H "Oplang-Deploy: $4" "https://$domain/")" != "here $4" ]; then
      # When it is the network, nobody can tell it to go on either.
      goes_on
      fail "visitors who come to this server do not get to the new one, so $domain cannot move there."
    fi
    echo "$3" >to
    place to "$home/moved"
    off "$daily.timer" "$works"{a,b}.service "$unit$old".{socket,service}
    rm "${home:?}/site"
    settled
    exit
    ;;
  take)
    [ -e "$home/coming" ] || fail "$domain is a site of this server already."
    ! stored || load all
    # The server where it was sends people here, and says who they are.
    echo "$3" >"$home/from"
    site "$old" >site
    [ ! -e "$sites/$domain" ] || others "$sites/$domain" >>site
    tell site || fail "Caddy does not take the site."
    exit
    ;;
  stay)
    # From here on, it also does its jobs. It begins when it is told to, because people are
    # there already. A restart would end connections that Caddy is just about to use.
    rm -f "${home:?}/coming"
    systemctl kill -s USR1 "$unit$old.service" || true
    why=$(trouble "$old")
    start_worker "$old"
    [ -z "$why" ] || { heard "$unit$old.*" | tail -n 15 >&2 || true; wrong="$domain has moved here, but $why"; }
    backups "$old"
    # If its database is somewhere else, the old server had the same one. Up to here, that
    # one could have had to go on, and it needs its rules in there.
    [ -z "$(setting DATABASE_URL "$home/$old/settings")" ] || run "$old" migrate >/dev/null ||
      fail "the database still has rules that only the old version needed, for the reason above. They can refuse what the new one allows. Run ./oplang deploy with the new server"
    [ -z "$wrong" ] || fail "$wrong."
    exit
    ;;
  *) fail "there is no $does." ;;
esac

# ---- putting it online: the program and its settings, where nobody uses them yet ----
moving=${4:-}
[ ! -e "$home/moved" ] || fail "$domain has moved from this server to $(cat "$home/moved"). So put it online there. If it should be here again, take off what is left of it here first, with ./oplang remove."
[ -z "$moving" ] || [ -z "$old" ] || [ -e "$home/coming" ] || fail "$domain is on the new server already. If nobody uses it there, take it off first, with ./oplang remove."
new=$spare to=$home/$new
# Ends an update that does not work, while the old version still has the visitors.
# By then the database can have rules of the new version, which are in the way of
# the old one. Its own `migrate` takes them out again.
changed=
give_up() {
  local said was=$changed; changed=
  off "$unit$new".{socket,service}
  [ -n "$old" ] || fail "$1."
  if [ -z "$was" ] || said=$(run "$old" migrate 2>&1); then fail "$1. The old version goes on."; fi
  say "$said" >&2
  fail "$1. The old version still has the visitors, but the database could not be put back for it, for the reason above. Like this it may not start again. So put a version online that works, or do what it says there."
}
# Also when it is something else, such as a disk that is full.
trap 'clean; [ -z "$changed" ] || give_up "it broke off halfway, for the reason above"' EXIT
[ ! -e "$units/$unit.service" ] || systemctl stop "$unit$new".{socket,service}
accounts
# An older `deploy` had one user for both places.
[ -z "$old" ] || chgrp "$(user "$old")" "$home/$old/app"
mkdir -p "$to"
# What the version before the old one has started can still run. This ends that.
[ ! -e "$units/$works.service" ] || off "$works$new.service"
if [ -e programs ]; then : >"$to/programs"; else rm -f "${to:?}/programs"; fi
# Until a move is done, the old server still does all jobs. Here, each would run twice.
if [ -n "$moving" ]; then echo OP_JOBS_LATER=1 >"$home/coming"; else rm -f "${home:?}/coming"; fi
# Only its own user has to run it.
install -m 750 -g "$(user $new)" app "$to/app"
# What the file does not mention stays as it is. With other names than those that
# the compiler lets through, one can start programs, and these can be from a server
# that someone broke into. For systemd, more than the end of a line ends one.
merged() {
  for each; do [ ! -e "$each" ] || cat "$each"; done |
    LC_ALL=C awk -F= '/^((APP|OP)_[A-Z0-9_]+|DATABASE_URL)="([^"\\\001-\010\012-\037\177]|\\[^\001-\037])*"$/ { all[$1] = $0 } END { for (n in all) print all[n] }' | sort
}
merged "$home/${old:-none}/settings" settings | secret "$to/settings" "$name"
merged "$home/backup" backup | secret backups
printf %s $new >"$to/place"
printf %s "$id" >"$to/id"
printf '%s\n' OP_PROXIES=1 "OP_URL=https://$domain" | secret "$to/own"
run $new check >/dev/null || exit 3
keeps=$(setting OP_BACKUP backups)
if [ -n "$keeps" ]; then
  key=$(setting OP_BACKUP_KEY backups)
  case $keeps in s3:*|sftp:*|rest:*) ;; *) say "error: OP_BACKUP has to begin with s3:, sftp: or rest:. A backup on this server would be gone together with it." >&2; exit 3 ;; esac
  [ ${#key} -ge 20 ] || { say "error: OP_BACKUP_KEY is required, with at least 20 letters. It locks the backups: \`openssl rand -hex 32\` makes a good one. Keep it somewhere else too, because without it nobody can open them." >&2; exit 3; }
fi
# Where it was before stops sending people here at some point, and then someone
# else can have that address.
[ -z "$(find "$home/from" -mtime +7 2>/dev/null)" ] || rm "${home:?}/from"

# ---- Caddy, for HTTPS, and Postgres ----
ours=; [ ! -e stores ] || grep -q '^DATABASE_URL="..*"$' "$to/settings" || ours=yes
need=()
# While this is there, an earlier deploy has begun with Postgres and did not get to its end. It
# says `made` as soon as there is a whole place for databases.
unfinished=/opt/oplang/.postgres
[ -z "$ours" ] || { postgres && [ ! -e $unfinished ]; } || need+=(postgresql)
has caddy || need+=(caddy)
has curl || need+=(curl)
if [ -n "$ours" ] && [ -n "$keeps" ]; then
  has restic || need+=(restic)
  case $keeps in sftp:*) has ssh-keygen || need+=(ssh) ;; esac
fi
# It comes with settings for a small computer. The rest of the memory is for the
# programs and for Caddy.
fitting() {
  awk '/^MemTotal/ {
    mb = int($2 / 1024); n = int(mb / 20); n = n < 100 ? 100 : n > 1000 ? 1000 : n
    shared = int(mb / 8); shared = shared < 128 ? 128 : shared > 8192 ? 8192 : shared
    sort = int(mb / n / 4); sort = sort < 4 ? 4 : sort
    build = int(mb / 16); build = build < 64 ? 64 : build > 1024 ? 1024 : build
    print "# Made by `oplang deploy`, for a server with " mb " MB of memory."
    print "max_connections = " n
    print "shared_buffers = " shared "MB\neffective_cache_size = " int(mb / 2) "MB"
    print "work_mem = " sort "MB\nmaintenance_work_mem = " build "MB"
  }' /proc/meminfo
}
if [ ${#need[@]} -gt 0 ]; then
  say "Installing ${need[*]} on the server. This is only needed once..."
  wants() { [[ " ${need[*]} " = *" $1 "* ]]; }
  # What was there before this is not for this to set up.
  ! wants postgresql || [ -e $unfinished ] || : >$unfinished
  if has apt-get; then
    export DEBIAN_FRONTEND=noninteractive NEEDRESTART_MODE=l
    apt() { quietly apt-get -q -y -o DPkg::Lock::Timeout=600 -o Dpkg::Options::=--force-confdef -o Dpkg::Options::=--force-confold "$@"; }
    # A new server is often busy with its first updates. This one does not wait.
    update() {
      for _ in $(seq 200); do
        ! apt-get -q update >>"$log" 2>&1 </dev/null || return 0
        tail -n 5 "$log" | grep -q /lists/lock || break
        sleep 3
      done
      apt update
    }
    update
    [ -e /etc/ssl/certs/ca-certificates.crt ] || apt install ca-certificates
    if wants caddy; then
      if ! grep -rqs dl.cloudsmith.io/public/caddy/stable /etc/apt/sources.list.d; then
        install -m 644 caddy.sources /etc/apt/sources.list.d/caddy.sources
        printf '%s\n' '// Where the system updates itself, Caddy is a part of that.' \
          'Unattended-Upgrade::Origins-Pattern { "origin=cloudsmith/caddy/stable"; };' >/etc/apt/apt.conf.d/52oplang-caddy
        update
      fi
      # The one that comes with the system is too old, if there is one.
      [[ $(apt-cache policy caddy) = *dl.cloudsmith.io* ]] || fail "the place where Caddy comes from, dl.cloudsmith.io, does not work at the moment. The reason is in $log on the server. Try again later."
    fi
    apt install "${need[@]/%ssh/openssh-client}"
    if wants postgresql; then
      # Where the language of the server is set wrong, it comes without any place
      # for databases, and calls that a success.
      [ -n "$(pg_lsclusters -h)" ] || quietly pg_createcluster --locale C.UTF-8 "$(ls /usr/lib/postgresql | sort -V | tail -n 1)" main
      for each in /etc/postgresql/*/main/conf.d; do fitting >"$each/oplang.conf"; done
      quietly systemctl restart postgresql
      rm -f $unfinished
    fi
  elif has dnf; then
    dnf() { quietly command dnf -q -y "$@"; }
    # Fedora has a Caddy that is new enough.
    if wants caddy && [ -z "$(rpm -E '%{?fedora}')" ] && ! grep -rqs caddy/caddy /etc/yum.repos.d; then
      sed -n '/^-----BEGIN/,/^-----END/p' caddy.repo >caddy.key
      sed "/^-----BEGIN/,/^-----END/d; s/SYSTEM/epel-$(rpm -E %rhel)/" caddy.repo >caddy.new
      place caddy.key /etc/pki/rpm-gpg/RPM-GPG-KEY-oplang-caddy
      place caddy.new /etc/yum.repos.d/oplang-caddy.repo
    fi
    # Backups need more than the relatives of Red Hat come with.
    ! wants restic || command dnf -q list restic >/dev/null 2>&1 || dnf install epel-release
    # The Postgres that version 9 of these comes with is from 2020.
    ! wants postgresql || [ -z "$(command dnf -q module list postgresql 2>/dev/null | grep '^postgresql  *16 ')" ] || dnf module enable postgresql:16
    need=("${need[@]/%postgresql/postgresql-server}")
    dnf install "${need[@]/%ssh/openssh-clients}"
    if wants postgresql-server; then
      each=/var/lib/pgsql/data
      if [ "$(<$unfinished)" != made ] && ! sql 'select 1' >/dev/null 2>&1; then
        # Half a place for databases is none, and Postgres makes no other one where something is. It
        # has never run with that, but what is in the way is put aside, and not thrown away.
        if [ -n "$(ls -A $each 2>/dev/null)" ]; then
          aside=$each.unfinished.$(date +%s)
          mv $each "$aside"
          say "An earlier deploy broke off while it made the place for databases. What it left is in $aside now, and nothing needs that."
        fi
        PGSETUP_INITDB_OPTIONS='--encoding=UTF8 --locale=C.UTF-8' quietly postgresql-setup --initdb
        sync
        echo made >$unfinished
      fi
      install -d -o postgres -g postgres -m 700 $each/conf.d
      fitting >$each/conf.d/oplang.conf
      grep -qx "include_dir = 'conf.d'" $each/postgresql.conf || printf "\n# Made by \`oplang deploy\`.\ninclude_dir = 'conf.d'\n" >>$each/postgresql.conf
      quietly systemctl enable postgresql
      # It can run already, without these settings.
      quietly systemctl restart postgresql
      rm -f $unfinished
    fi
  else
    fail "this server has no apt or dnf, so this cannot install anything. Install ${need[*]} yourself, and run this again."
  fi
fi
outdated "$(caddy version)" "$([ -z "$ours" ] || sql 'show server_version')"
allowed
if ! grep -qsx "import $sites/\*" $caddyfile; then
  # What someone wrote stays.
  if untouched; then
    # The one of Fedora has a folder for the sites of others.
    more=$(grep -s '^import ' $caddyfile || true)
    systemctl stop caddy
    printf '{\n\tadmin unix//var/lib/caddy/admin.sock\n}\n%s' "${more:+$'\n'$more$'\n'}" >caddyfile
    place caddyfile $caddyfile
  fi
  printf '\n# The sites that `oplang deploy` put here.\nimport %s/*\n' "$sites" >>$caddyfile
fi
# Normally, one crash of Caddy takes all sites off until someone notices.
if [ "$(systemctl show -p Restart --value caddy)" = no ]; then
  mkdir -p $units/caddy.service.d
  printf '# Made by `oplang deploy`.\n[Unit]\nStartLimitIntervalSec=0\n[Service]\nRestart=always\nRestartSec=1\n' >$units/caddy.service.d/oplang.conf
  systemctl daemon-reload
fi
if has ufw && [[ $(ufw status) = *"Status: active"* ]]; then
  for each in 80/tcp 443/tcp 443/udp; do quietly ufw allow $each; done
fi
if has firewall-cmd && firewall-cmd -q --state 2>/dev/null; then
  # Now, and after a restart. With --reload, it would let nobody in for a moment, at every
  # update, and forget what someone has only set for now.
  for each in "" --permanent; do quietly firewall-cmd -q $each --add-port=80/tcp --add-port=443/tcp --add-port=443/udp; done
fi

if [ -n "$ours" ]; then
  [ -n "$(sql "select 1 from pg_roles where rolname = '$name'")" ] || sql "create role \"$name\" login"
  exists "$name" || database "$name"
  if [ -e programs ]; then
    [ -s "$home/worker.word" ] || od -An -N24 -tx1 /dev/urandom | tr -d ' \n' | secret "$home/worker.word"
    [ -n "$(sql "select 1 from pg_roles where rolname = '$worker'")" ] || sql "create role \"$worker\" login in role \"$name\""
    # Not as an argument, because others on the server could see that. All that it makes is of the
    # one who has the database.
    (cd / && runuser -u postgres -- psql -qtAX -v ON_ERROR_STOP=1 >/dev/null) <<<"set password_encryption = 'scram-sha-256'; alter role \"$worker\" password '$(<"$home/worker.word")'; alter role \"$worker\" set role = '$name'"
    line=$(address "$name")
    printf '%s\n' "${line/\/\/$name@/\/\/$worker:$(<"$home/worker.word")@}" | secret "$home/worker"
  fi
  let_in
  # The others still need some, whatever this one does.
  sql "alter role \"$name\" connection limit $(($(sql 'show max_connections') * 3 / 4))"
  address "$name" >>"$to/own"
fi
if [ -e stores ]; then
  say "Updating the database..."
  # The old version needs its rules in there for as long as it has the visitors,
  # or it would not start again. So this only adds, and the rest follows below.
  changed=yes
  # The same when it is moving, and has its database somewhere else.
  run $new migrate ${old:+add} $([ -n "$old" ] || [ -z "$moving" ] || echo add) >/dev/null || give_up "the database could not be updated"
elif [ -e elsewhere ]; then
  # It only has tables that another program takes care of. This changes nothing in there.
  run $new migrate >/dev/null || give_up "it cannot work with the database of the other program"
fi

# ---- the new version, next to the old one ----
cat >socket <<END
# Made by \`oplang deploy\`, which writes it again each time.
[Unit]
Description=$domain, the way in (%i)
StartLimitIntervalSec=0

[Socket]
# Only Caddy can use it. It stays while the program starts again, so visitors only
# wait. In that moment, another program could take over a port, and get them all.
ListenStream=$door.%i
SocketUser=$(systemctl show -p User --value caddy)
SocketMode=0600
RemoveOnStop=yes

[Install]
WantedBy=sockets.target
END
cat >service <<END
# Made by \`oplang deploy\`, which writes it again each time.
[Unit]
Description=$domain, made with OPlang (%i)
After=network-online.target postgresql.service
Wants=network-online.target
Requires=$unit%i.socket
# However often it stops, it starts again.
StartLimitIntervalSec=0

[Service]
User=$(user %i)
EnvironmentFile=$home/%i/settings
EnvironmentFile=$home/%i/own
# Only there while it moves to this server.
EnvironmentFile=-$home/coming
ExecStart=$home/%i/app serve
StandardInput=socket
StandardOutput=journal
# It says when it is ready.
Type=notify
TimeoutStartSec=40
Restart=always
RestartSec=1
# When someone has just paid, it needs up to 78 seconds to stop. One that someone
# took over can ask systemd for more, again and again, but this waits no longer. Nor
# does it wait for others that such a one has started, and left behind. Where the kernel
# still groups programs in the older way, their list is one folder further down.
ExecStop=+/bin/sh -c '[ -z "\$\$MAINPID" ] || { kill \$\$MAINPID; timeout 80 tail --pid=\$\$MAINPID -s 0.1 -f /dev/null || systemctl kill -s KILL %n; }; in=\$\$(systemctl show -p ControlGroup --value %n); for at in "\$\$in" "/systemd\$\$in"; do at=/sys/fs/cgroup\$\$at/cgroup.procs; [ ! -e "\$\$at" ] || while read -r each; do [ \$\$each = \$\$\$\$ ] || systemctl kill -s KILL %n; done <"\$\$at"; done'
TimeoutStopSec=85
# The rest is for Postgres and Caddy. The program divides what it gets.
MemoryMax=60%
$safe

[Install]
WantedBy=multi-user.target
END
for kind in socket service; do place $kind "$units/$unit.$kind"; done
if [ -e programs ]; then
  # Programs need more than a site does, such as code that they make while they run, and a place for
  # their own files. But they do not get at the settings of the site or into its database: what
  # starts them has both, and does not show them.
  cat >service <<END
# Made by \`oplang deploy\`, which writes it again each time.
[Unit]
Description=$domain, what starts its programs (%i)
After=network-online.target postgresql.service
Wants=network-online.target
StartLimitIntervalSec=0

[Service]
User=$worker
# For the app itself, which is of this group.
SupplementaryGroups=$(user %i)
EnvironmentFile=$home/%i/settings
EnvironmentFile=$home/%i/own
$([ -z "$ours" ] || echo "EnvironmentFile=$home/worker")
# After a crash, only the version that is online starts again.
ExecCondition=+/bin/sh -c '[ "\$\$(readlink $home/current)" = %i ]'
ExecStart=$home/%i/app work
StandardOutput=journal
Type=notify
TimeoutStartSec=40
# After an update, the one before ends by itself, once all that it has started has.
Restart=on-failure
RestartSec=1
TimeoutStopSec=40
# Each program gets a group with limits of its own. One that needs too much ends alone.
Delegate=yes
OOMPolicy=continue
MemoryMax=50%
$safe
ProtectControlGroups=no
MemoryDenyWriteExecute=no
RestrictAddressFamilies=AF_NETLINK
# The only place that is theirs, and that stays: /var/lib/oplang/$domain
StateDirectory=oplang/$domain
StateDirectoryMode=0700

[Install]
WantedBy=multi-user.target
END
  place service "$units/$works.service"
fi
systemctl daemon-reload
say "Starting it..."
began=$(date +%s)
why=$(trouble $new)
if [ -n "$why" ]; then
  heard "$unit$new.*" | tail -n 15 >&2 || true
  give_up "$why"
fi

# ---- visitors ----
if [ -n "$moving" ]; then closed $new >site; else site $new >site; fi
mkdir -p "$sites"
where() { getent ahosts "$1" | cut -d' ' -f1 | sort -u; }
leads=$(where "$domain" || true) also=$(where "$twin" || true)
# The addresses of this server itself. On some systems its own name leads to 127.0.1.1 here, whatever
# the rest of the world is told, and then the two names never lead to the same place. Not every
# system has `ip`, and the kernel itself only lists the ones of the older kind in a way that fits.
mine=$({ ip -o addr 2>/dev/null | awk '{ sub("/.*", "", $4); print $4 }'; awk '/32 host LOCAL/ { print last } { last = $2 }' /proc/net/fib_trie 2>/dev/null; } | sort -u || true)
www() { printf '%s {\n\tredir https://%s{uri} permanent\n}\n' "$twin" "$domain" >>site; }
if [ -e "$sites/$twin" ]; then
  # That is a site too. Up to now, it had this name for that.
  cp "$sites/$twin" twin
  sed "/^$domain {\$/,/^}\$/d" twin >alone
  place alone "$sites/$twin"
elif [ -n "$also" ] && { [ "$also" = "$leads" ] || [ -z "$(grep -vxFf <(echo "$mine") <<<"$also")" ]; }; then
  www
elif { [ -z "$also" ] || [ -z "$leads" ]; } && grep -qsxF "$twin {" "$sites/$domain"; then
  # Not knowing where a name leads is no reason to take away what works.
  www
  say "Note: this server cannot find out right now where $twin leads. It led here before, so it still goes on to $domain."
fi
# From another server that it was on, until Caddy has to get a new one here.
mapfile -t those < <(certificates . $new)
if [ ${#those[@]} -gt 0 ]; then
  tar -cf - "${those[@]}" | runuser -u "$(systemctl show -p User --value caddy)" -- sh -c "umask 077; mkdir -p $storage && tar -xf - --no-same-owner -C $storage"
fi
# What a `move` that broke off left behind.
settled
rm -f "${home:?}/site"
# When it has no certificate, loading its settings again makes Caddy ask for one
# right away.
if ! same site "$sites/$domain" || ! systemctl -q is-active caddy || ! certified; then
  if ! tell site; then
    [ ! -e twin ] || place twin "$sites/$twin"
    give_up "Caddy does not take the new site"
  fi
fi
# From here on, visitors get the new version, all at once. If the power fails
# halfway, both versions start again, so all of the new one has to be on the disk.
sync -f "$home" /etc
systemctl -q enable caddy "$unit$new".{socket,service}
ln -sfn "$new" "$home/next"
mv -T "$home/next" "$home/current"
added=$changed changed=
sync -f "$home"
# What only the old version needed in the database is in the way of the new one
# now. Someone who is just saving can keep a table busy, so this tries twice.
left=
if [ -n "$old" ]; then
  # First, so that the old version does not come back after a restart of the
  # server. Without its rules it would try to start forever.
  systemctl -q disable "$unit$old".{socket,service}
  [ -z "$added" ] || run $new migrate >/dev/null 2>&1 || run $new migrate >/dev/null || left=yes
  # Until the last request on the way to it has arrived. It finishes them all.
  sleep 1
  systemctl stop --no-block "$unit$old".{socket,service}
  # What it has started goes on to its end.
  if starts "$old"; then
    systemctl -q disable "$works$old.service"
    systemctl kill --kill-who=main -s USR1 "$works$old.service" 2>/dev/null || true
  fi
fi
[ -n "$moving" ] || start_worker $new
same backups "$home/backup" || secret "$home/backup" "$name" <backups
[ ! -e backup.key ] || { secret "$home/backup.key" "$name" <backup.key; place backup.key.pub "$home/backup.key.pub"; }
[ -z "$left" ] || fail "the new version is online, but the database still has rules that only the old one needed, for the reason above. They can refuse what the new one allows. Run this again."
if [ -n "$moving" ]; then
  # With this copy, the site shows whether it works here. The last one follows.
  if stored $new; then spare=${old:-b} old=$new; load; fi
else
  case $keeps in
    sftp:*)
      if [ -n "$ours" ] && [ ! -e "$home/backup.key" ]; then
        quietly ssh-keygen -q -t ed25519 -N '' -C "$domain" -f key
        place key.pub "$home/backup.key.pub"
        secret "$home/backup.key" "$name" <key
      fi
      ;;
  esac
  backups $new
fi

if ! certified; then
  trap - INT
  say "Getting a certificate for HTTPS..."
  why= end=$((SECONDS + 60))
  until certified; do
    [ -z "$why" ] && [ $SECONDS -lt $end ] || { say "Caddy did not get one yet: ${why:-it is still trying.}"; [ -z "$wrong" ] || say "error: $wrong." >&2; exit 4; }
    sleep 0.5
    why=$(heard caddy | sed -n "/could not get certificate.*\"identifier\":\"$domain\"/s/.*\"error\":\"\(.*\)\"}$/\1/p" | tail -n 1 | tr -d '\\')
  done
fi
[ -z "$wrong" ] || fail "$wrong."
