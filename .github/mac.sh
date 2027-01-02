#!/bin/bash
# Puts Docker on the Mac of GitHub, for .github/workflows/tests.yml. Homebrew has nothing
# ready-made for that kind of Mac any more, and takes a quarter of an hour to build these.
# To take a newer one: its version, and its checksum with `shasum -a 256`.
# Usage: mac.sh         gets Docker, and what it runs in
#        mac.sh start   starts Docker, and gets the `oplang` that another job of this run has built for
#                       this Mac. In a pull request, it gets the toolchain in the same way. This
#                       computer would take several times as long for both
set -eu
if [ "${1:-}" = start ]; then
  now() { echo "$(date +%T) $*"; }
  colima start --cpu 3 --memory 8 --disk 40 >colima.log 2>&1 & docker=$!
  made() { # by another job of this run
    until gh run download "$GITHUB_RUN_ID" -R "$GITHUB_REPOSITORY" -n "$1" 2>said; do
      [ $SECONDS -lt 900 ] || { echo "error: the job for $1 has not made one:" >&2; cat said >&2; exit 1; }
      sleep 5
    done
  }
  made oplang-for-mac; chmod 755 oplang-macos-x86_64; now "The oplang for this Mac is here."
  if [ "$GITHUB_EVENT_NAME" = pull_request ]; then
    made toolchain
    zstd -q -d --rm toolchain.tar.zst; now "The toolchain is here."
  fi
  wait $docker || { cat colima.log; exit 1; }
  cat colima.log; now "Docker is here."
  [ -e toolchain.tar ] || exit 0
  # In its machine, which sees this folder. On the way that `docker` takes from here, it takes minutes.
  colima ssh -- docker load -i "$PWD/toolchain.tar"
  rm toolchain.tar
  # It has to be the one for exactly these files, or ./oplang would quietly build it here again.
  said=$(./oplang version 2>&1); now "$said"
  [[ $said != *Building* ]] || { echo "error: the toolchain from the other job is not for what is here." >&2; exit 1; }
  exit
fi
lima=2.3.2 colima=0.10.3 docker=29.10.2 buildx=0.39.1
dir=$HOME/.oplang-mac; mkdir -p "$dir/bin" "$HOME/.docker/cli-plugins"
get() { # checksum, address, file
  curl -fsSL --proto '=https' --retry 3 -o "$3" "$2"
  echo "$1  $3" | shasum -a 256 -c - >/dev/null || { echo "error: $2 is not what it was." >&2; exit 1; }
}
get ee8fdd7001c04ae27056b212cef451a5453fa9533858a2d74773dc8a179f9f6f "https://github.com/lima-vm/lima/releases/download/v$lima/lima-$lima-Darwin-x86_64.tar.gz" "$dir/lima.tar.gz"
get 3082737fe8a98afda11cba7d9a20b6e56fe80c6153464beda04bec630758770b "https://github.com/abiosoft/colima/releases/download/v$colima/colima-Darwin-x86_64" "$dir/bin/colima"
get 9c6e016313cca6e838e902a8506e3da2aed0ebcbe0f1d40ca483e65e5523a14d "https://download.docker.com/mac/static/stable/x86_64/docker-$docker.tgz" "$dir/docker.tgz"
get 52f6c18ba57d1d103aaaecd9c38087af124909c83aa8aa66fd6f130fc6c0619d "https://github.com/docker/buildx/releases/download/v$buildx/buildx-v$buildx.darwin-amd64" "$HOME/.docker/cli-plugins/docker-buildx"
tar -xzf "$dir/lima.tar.gz" -C "$dir"
tar -xzf "$dir/docker.tgz" -C "$dir/bin" --strip-components 1 docker/docker
chmod 755 "$dir/bin/colima" "$HOME/.docker/cli-plugins/docker-buildx"
echo "$dir/bin" >>"$GITHUB_PATH"
# Colima starts its machine a second time when who uses it does not get to Docker yet, which
# takes minutes here. Nobody else is on this one, so everyone gets to it. With a file like this,
# most of what it does not name is empty. So the rest is what Colima takes without one.
mkdir -p "$HOME/.colima/_templates"
cat >"$HOME/.colima/_templates/default.yaml" <<'END'
arch: host
runtime: docker
sshConfig: true
mounts: []
network:
  mode: shared
  interface: en0
  gatewayAddress: 192.168.5.2
  dnsHosts:
    host.docker.internal: host.lima.internal
provision:
  - mode: after-boot
    script: sudo chmod 666 /var/run/docker.sock
END
