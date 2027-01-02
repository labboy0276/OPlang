#!/bin/bash
# Tries oplang where Docker has a network of its own: without root, and on a Mac. It
# uses the Docker that is there, and only what a Mac has too. Usage: tests/apart.sh [oplang [1|2]]
# With the path of an installed `oplang`, it tries that one. With a number, only one half, so that
# two slow computers can share the work.
set -eu
here=$(cd "$(dirname "$0")/.." && pwd)
oplang=${1:-$here/oplang} half=${2:-}
[[ $half = '' || $half = [12] ]] || { echo "error: there is no part $half here, only 1 and 2." >&2; exit 1; }
# Not in a folder for temporary files: on a Mac, Docker may only see those of who uses it.
tmp=$(mktemp -d "$HOME/oplang-try.XXXXXXXX") failed=0; trap 'rm -rf "${tmp:?}"' EXIT
cd "$tmp"
check() { # in which half, what it is, and what has to go well
  local in=$1 name=$2; shift 2
  [ -z "$half" ] || [ "$half" = "$in" ] || return 0
  if (set -e; "$@") >said 2>&1; then echo "pass  $name"; else failed=1; echo "FAIL $name"; tail -n 25 said; fi
}
# Starts a program, and asks for a page until it is there. Then it ends.
page() { # port, path, what has to be on it, and the command
  local port=$1 at=$2 has=$3 p end got=; shift 3
  # With a group of its own, Ctrl+C gets to all of it.
  set -m; PORT=$port "$@" & p=$!; set +m
  end=$((SECONDS + 600))
  while kill -0 $p 2>/dev/null && [ $SECONDS -lt $end ]; do
    ! got=$(curl -sf -m 5 "http://127.0.0.1:$port$at") || break
    sleep 0.5
  done
  kill -INT -- -$p 2>/dev/null || true; wait $p || true
  [[ $got == *"$has"* ]] || { echo "This came instead: ${got:0:300}"; return 1; }
}
mkdir small; cp -R "$here/examples/notes" notes; chmod -R u+w notes
cat >small/a.opl <<'END'
route GET "/" access public { return page("Small", <p>It works</p>) }
test "a page" {
  as ann
  get "/"
  assert text contains "works"
}
END
older() { git init -q small && git -C small add a.opl && git -C small -c user.name=a -c user.email=a@example.com commit -qm one && echo 'route GET "/two" access public { return plain_text("2") }' >>small/a.opl && "$oplang" changes small >out && cat out && grep -q /two out; }
notices() { "$oplang" notices small -o small/notices.txt && grep -q '^  tokio [0-9.]*: MIT' small/notices.txt && grep -q '^The library of Rust' small/notices.txt; }
built() { "$oplang" build small -o small/app && [ -O small/app ] && touch small/.oplang/mine; }
check 1 "tests, with a database for the pages" "$oplang" test small
check 2 "a program is there, and belongs to whoever built it" built
check 2 "the notices of what is in it" notices
check 1 "what is new since the last commit" older
check 1 "run, and a browser gets to it" page 8123 / "It works" "$oplang" run small
check 2 "demo" page 8124 /login "<form" "$oplang" demo notes
[ -z "$(docker ps -aq -f name='^oplang-demo-db-')" ] || { echo "FAIL demo leaves its database behind"; failed=1; }
exit $failed
