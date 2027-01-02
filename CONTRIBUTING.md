# Helping with OPlang

## What helps most

- **Have an AI build something with it**, and tell us where it got stuck, or where the compiler refused something that was right. The smallest program that shows it is worth more than a long story.
- **Find something that the compiler accepts and should refuse.** If someone could use that to get at what is not theirs, it is a security hole. Then please go to [SECURITY.md](SECURITY.md) first.
- **Take something from [TODO.md](TODO.md).** Say so in an issue, so that nobody does it twice.

Please open an issue before you change the language or add a package. The rules that settle most arguments are at the top of [SPEC.md](SPEC.md): the compiler is the reviewer, secure by default, one way to do each thing, and syntax that a model already knows. So something that can be written already does not get a second way, also if that would be shorter.

Most of OPlang was written by AI, and yours can be too. But look at it before you send it, know why each line is there, and say in the pull request that an AI wrote it.

## Where things are

| | |
| --- | --- |
| `compiler/` | Reads `.opl` files, checks them, and writes Rust |
| `runtime/` | The web server, the database access and the sign-in that every program is built with |
| `deploy/` | Puts a program on a server. `send.sh` runs here, `server.sh` there |
| `oplang`, `test` | Scripts that run all of that in Docker |
| `tool/` | What `oplang` does with Docker, git and ssh: `run.sh` for everyone, and `alone.sh` for an `oplang` that someone installed, which has these scripts inside |
| `install.sh` | Installs `oplang`, and updates it |
| `.github/` | The tests for pull requests, and the releases |
| `tests/` | See below |
| `examples/` | Four complete apps, which are tested too |
| `bench/` | The speed test, the speed recording, and the test with AI |

## Trying your change

You need git and [Docker](https://docs.docker.com/get-started/get-docker/).

```sh
git clone https://github.com/labboy0276/OPlang
cd OPlang
./oplang demo examples/notes
```

`./oplang` knows the same commands as an installed `oplang`, but builds the compiler and the Docker image from what is in this folder. So the first time takes a few minutes, and so does the first time after a change. `git pull` takes the place of `oplang update`.

## Running the tests

You need Linux and Docker. The tests in a browser also need Chrome and Node 22, and they run in Firefox too if that is there. Without Chrome or Node, `./test` says that it leaves them out, and GitHub runs them for your pull request.

```sh
./test                    # everything
./test code               # only the own tests of the compiler, the runtime and ./oplang
./test live               # only the test programs, attacked while they run, and opened in Chrome and Firefox
./test programs           # only random programs, and what they calculate, and random rights
./test servers            # only putting sites on throwaway servers, with Debian 13, Ubuntu 26.04 and AlmaLinux 9
./test servers fedora:43  # or with another system. .github/needed.sh has all of them
./test servers 'almalinux:10 and SELinux'  # in virtual machines, which needs /dev/kvm
./test rootless           # only ./oplang with a Docker that runs without root
./test random             # a minute of random programs, new ones each time
```

After the first time, all of it takes about 20 minutes on a computer with 16 processors. `./test code` takes about 5 minutes with 2 processors, also the first time. What the tests build stays in the Docker volume `oplang-target`, so that they are faster the next time.

## What a change needs

- **A new rule:** a case in `tests/cases.opl`, once accepted and once refused.
- **The language:** also `GUIDE.md`, with its grammar, and `Writer` in `tests/random_programs.py`, which writes programs that have to be accepted. Lines like `read by .paper` go into `tests/rights.py` too. Then run `./test random` a few times. When it finds something, the guide decides who is right. What a calculation or a condition gives also goes into `tests/results.py`, which works it out a second time in Python.
- **What a program does while it runs:** a check in `tests/live.py`, or in `limits.py` when it needs a server of its own, `outside.py` for files, mail, cookies and other services, `starts.py` for programs that a job starts, or `databases.py` for tables of other programs, encrypted connections and `migrate`.
- **What happens in the browser:** a check in `tests/browser.mjs`, which opens the pages of `tests/browser/app.opl` in Chrome. `tests/browser.sh sort people` only tries those parts. After a change to `live.js`, `reload.js` or `join.js`, their fingerprints (`.print`, next to them) have to change too: `./test code` says what to.
- **What a script in a cage may do:** another way to try to get out, in `tests/browser/public/steal.js`. Chrome and Firefox both run it.
- **`./oplang` itself, and the one that people install:** a check in `tests/wrapper.py`. The second one is the compiler with the feature `alone` (`compiler/src/alone.rs`), and `tests/apart.sh <path of it>` tries it with a real Docker. `tests/demo.sh` starts a demo for real, and `tests/apart.sh` tries `./oplang` where Docker has a network of its own: without root, and on GitHub also on a Mac. `tests/apple.sh` tries what needs no Docker on a Mac with an Apple processor. The scripts have to work with bash 3.2 and without `timeout` and `sha256sum`, because that is what a Mac has. What it does on a server: one in `tests/deploy.py`. Containers have no SELinux, so for that there are virtual machines (`tests/server/machine.sh`).
- **The scripts in `bench/` that sum up measurements:** a check in `tests/measuring.py`.
- **Whether the tests would notice:** `tests/mistakes.sh compiler`, `runtime` or `server` puts a hundred small mistakes into the code, one at a time, and lists those that no test sees. The first two take a few minutes, and `server` about 15 the first time. It is not part of `./test`.
- **A mistake that you repair:** first a check that fails because of it, and then the repair.

Write for someone who does not know the code yet, in plain English. That goes for comments, messages of the compiler, and the texts here. A comment says why, and not what.

Once a week, GitHub also looks for known holes in the packages (`tests/holes.py`) and in the two Docker images (`tests/images.py`). The second one fails when a newer build of the pinned Rust or Postgres image closes one, and says what to put into the `Dockerfile` or `tool/run.sh`. `tests/versions.py` fails when Caddy or Postgres have closed a hole since the versions that `deploy/server.sh` knows, and says what to put there.

## New versions of what others make

- **Wait a week.** A new version of a package, an image or an action comes in when it has been out for at least 7 days. When someone puts something bad into one, that is mostly found within days. That also goes for what a package brings along, so look at all that changes in a `Cargo.lock`.
- **Unless it closes a hole that matters here.** Then it can come in at once. Say in the pull request which hole, and look at what has changed in it.
- **Always exactly one version:** a lock file for packages, a `sha256` for images, also for those that only tests use, and a commit for actions. The packages of Debian that build for the other kind of processor have a sum in the `Dockerfile`. The parts of Rust have to be the ones that its image knows. Only the systems in `tests/deploy.sh`, and the tools from Debian that only tests use, are always the newest, because servers are too.

There is no Dependabot that makes pull requests here. If someone switches it on, give it `cooldown: default-days: 7`.

## How it gets in

Nothing goes into `main` directly. Make a branch or a fork, and open a pull request. It then runs the tests on GitHub, on Debian 13, and on all 13 systems when it changes something for servers, three of them also in virtual machines with SELinux. It also tries a Mac when the change can matter there, in two halves on two of them (`.github/needed.sh` decides, and `.github/mac.sh` puts Docker on it, and the toolchain and the `oplang` that other jobs have built), and another one with an Apple processor, which cannot run Docker there. The first two take the longest, and `tests passed` waits for none of them. When the check `tests passed` is green, a maintainer looks at it and merges it.

## How it gets to people

`.github/workflows/release.yml` builds the one file `oplang` for Linux and Mac, and the Docker image that it takes. Its steps are in `.github/release.sh`, which also runs on your own computer.

- **A preview**, like `0.2.1-preview.12`, comes by itself after every merge that changes more than texts. The five newest stay.
- **A release** comes when a maintainer starts it: on GitHub under Actions, Release, Run workflow. `repairs` makes 0.2.1 out of 0.2.0. `new` makes 0.3.0 out of it, and is also for when programs may have to change. The list of what is new has the titles of the merged pull requests, so write those for the people who read them. Say it first there when a program may have to change.

Run `bench/record.sh` before a release, and `./test` after that.

What is out never changes: when the step that puts a release there runs again with other files, it stops. A mistake in a release gets a new version.

**So that a stolen login is not enough for a release,** whoever owns the repository can switch this on once. Without it, releases work as before.

1. On GitHub: Settings, Environments, New environment, with the name `release`. If a release has been made since this was written, it is there already.
2. Tick "Required reviewers", and add who may say yes. "Prevent self-review" makes that someone other than who started it, so it takes two people. Without a second person, leave it off. Then this only guards against a mistake, because the same login can start a release and say yes to it.
3. Untick "Allow administrators to bypass configured protection rules".
4. Under "Deployment branches and tags", take "Selected branches and tags", and add `main`.
5. Settings, General, Releases: tick "Enable release immutability". Then nobody can change the files of a release that is out, also not with a login.

After that, a release waits at its last step, "put it out", until someone presses "Review deployments". While it waits, no preview comes out. Previews go through an environment named `preview`. Leave that one without reviewers, or each merge waits for someone. For all of this, everyone who can write here needs two-factor sign-in, and a change to `.github/workflows/` needs a careful look, because it could take the environment out.

By sending something, you agree that it comes under the same [Apache License 2.0](LICENSE) as the rest. Only send what is yours to give.
