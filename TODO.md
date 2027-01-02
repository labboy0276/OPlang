# To do

Gaps found by comparing OPlang with PHP (Laravel), Node (Next.js), Django and Rails, in the order to build them. Every new feature needs cases in `tests/cases.opl` or checks in `tests/live.py`, and a place in `GUIDE.md` and `tests/random_programs.py`.

## 1. Language basics
- [x] Dates: a date in a form, reading one from text, year/month/day, the time between two dates
- [x] A time of day in a form, time zones, month names, and writing a fixed date in code
- [x] Lists: sort, sum, join two lists together
- [x] Database totals: sum, average, smallest, largest, grouped counts
- [x] Unique together, like one vote per person per post
- [x] Several choices for one form field, and nested JSON input
- [x] Exact decimals for money
- [x] Lookup tables (maps)
- [x] JSON and list columns
- [x] Changing one value in a stored list or in stored JSON, so that two people can do it at the same moment
- [x] Month names, dates and amounts in other languages than English
- [x] Declaring a set of form fields once, for routes that take the same ones, such as adding and editing
- [x] Pattern matching in text (regex), without patterns that can run forever

## 2. A real public website
- [x] Images, favicon and other fixed files
- [x] Page description, preview image and language, for search engines and sharing
- [x] Custom error pages, and errors in JSON for programs
- [x] Plain text and XML replies, for sitemaps, RSS and robots.txt
- [x] Other status codes, permanent redirects, and redirects to other sites
- [x] Catch-all paths
- [x] Video and audio

## 3. The outside world
- [x] Settings and secret keys, which cannot be shown or logged
- [x] Calling other services, limited to the addresses an app declares
- [x] Sending email
- [x] Password reset and email confirmation
- [x] File and image uploads
- [x] Reading request headers and setting cookies, for example to follow the language of a visitor's browser, or to remember their choice
- [x] Webhooks: checking what another service has signed, such as a payment

## 4. Deploy
- [x] `./oplang deploy you@server yourdomain.com`: build, upload, set up Postgres, migrate, keep it running after a crash or reboot (systemd), HTTPS through Caddy (with `OP_PROXIES=1`). Running it again updates the site
- [x] Backups by themselves, to somewhere else than that server (`OP_BACKUP`), and `./oplang backup` and `restore`
- [x] A command that takes a site off a server (`./oplang remove`), and one that moves it to another (`./oplang move`)
- [x] A server with another kind of processor than the computer that builds (x86-64 and ARM)
- [x] Other systems than Debian and Ubuntu: AlmaLinux, Rocky Linux, CentOS Stream and Fedora
- [x] Sites behind Cloudflare or another proxy, where the app still knows who its visitors are (`OP_BEHIND`)
- [x] Settings of Postgres that fit the memory of the server
- [x] Dozens of sites on one server: one that nobody visits lets go of its connections to the database
- [x] The old and the new version of a site as two users, so that whoever breaks into the old one during an update cannot look into the new one
- [x] What a server says is only text, with its name in front of every line. One that someone broke into could change the window of the terminal, or say things that looked as if `./oplang` said them, also to an AI that reads along
- [x] `restore` stops when `psql` on the server is from before August 2025, and says how to update it. And `psql` sees no files there but its own, whatever its version
- [x] What a hacked old version leaves behind is also stopped on a server with the older cgroups (v1). No container can show that, so it was tried in virtual machines with AlmaLinux 9 and Debian 12

## 5. Safer programs
Found with small programs that the compiler accepted and that still went wrong. Some of what it accepted before, it refuses now, which was best done before the repository is public.

- [x] Dividing says what happens at zero: `/`, `%` and `divide` give an optional, like `get(i)`, unless they divide by a fixed number. In queries too
- [x] Numbers from visitors need a `min` and a `max`, as text needs a `max`. Those that a service signs do not
- [x] The server ends when one of its threads breaks down outside a request, so that it gets started again
- [x] "Remember me" as a choice when signing in. Without it, the login ends when the browser closes, and after 16 hours at most. The privacy regulators of the EU want people to agree to more than that first (opinion 04/2012, WP 194)
- [x] A text for every form field, button and link, for people who cannot see the page, as pictures need an `alt`
- [x] What an app knows about people: `explain` names its cookies and how long they stay. And `AGENTS.md` tells the AI to ask which countries the app is for, to name the personal data and the other services that get it, and to leave what the law wants to a person
- [x] A row that is loaded, changed and saved without `lock` is refused, also when functions lie in between. When two visitors did that at once, one of the two changes was lost. Looking whether there is a place left and then taking it is refused as well
- [x] A stored list that something is added to needs a `max`
- [x] `offset` from a visitor needs a `max` too. And the compiler asks for an index where a query would read the whole table without one, also for each side of an `or`, and for the day of a time
- [x] A secret in the path of a link, like `/reset/{token}`, is refused. Paths are written to the log when a request fails, and what comes after `?` is not
- [x] A route can see whether its mail went into the queue
- [x] Mail addresses with letters outside of English after the `@`, like `bücher.example`. They are kept the way mail servers know them (`xn--bcher-kva.example`), and `migrate` changes the ones that an older version kept
- [x] Signing in with a link from a mail, without a password
- [x] Ask for a confirmed address where an address picks the owner, makes someone an admin who signs up, or finds something in the database. And a token that lets someone in only goes to the address of that account
- [x] A table that points to a person says whose its rows are: `owned by student`, or `owned by nobody`. Without that, a school app let every student read the grades of all others
- [x] `when user.admin` also picks someone when a route that is open to everyone sets `admin`, if it does so after a check of its own
- [x] An `Id` from a text that a program already has, like the number in a link from a mail: `text.to_id(Note)`
- [x] A hint for a long row of `else if`. Up to 500 of them work
- [x] The hint for a `Bool?` in a page says at once to choose what to show with `if`, after `?? false`
- [x] Which choice may follow which, like `Approved` before `Paid` (`enum Status { Approved then Paid ... }`, an idea from the language Brass). Before that, a program could pay a report that was rejected, or pay one twice, and the compiler said nothing
- [x] A table that points to something that belongs to someone, like remarks on a private note, says whose its rows are too. Before, a page could show them to everyone
- [x] `explain` lists each column that pages show without an account, and what every account gets out of tables that do not say whose their rows are. Before, a list of patients that everyone could read was one ordinary line among many
- [x] Run random programs too, and compare what comes out with a second calculation in plain Python (`tests/results.py`): calculations, queries and totals on three databases, and people who sign up, in and out. No calculation was wrong. But signing in as someone else in the same browser left the first login open, where nobody could end it, and a program with hundreds of routes crashed in `oplang run` and `oplang test`
- [x] Put small mistakes into the compiler and the runtime with a script, and see which ones no test notices (`tests/mistakes.sh`). In the compiler 71 of 340 went unnoticed, and in the web server 25 of 60. Rules that had no case of their own got one. The numbers are in `THREAT_MODEL.md`
- [x] A second, small check of the queries in a finished program, which does not trust the compiler: does each one on a table that says who may do what ask who it is for (`compiler/src/second.rs`)? It has about 500 lines, the rest of the compiler 25,000, and it runs with every `check`
- [x] A `lock` only counts when everyone who gets to the same thing has to take the same one, on every way through. Before, one on another gift let two requests use one code, and one on the item let someone spend the same money on two items
- [x] A token cannot go into a call to a `service`, because the compiler does not see who gets it

## 5a. Ready for other people to see
The repository is public since 2026-12-28. Everyone can read it, also everything that was ever in it.

- [x] Every pull request runs `./test` on GitHub, and all systems of `tests/deploy.sh` when it changes something that runs on a server. Those also run once a week, because the systems change by themselves. On a computer of one's own, `./test` takes three of them
- [x] A ruleset for `main`: changes only come in through a pull request whose tests have passed, and nobody can delete the branch or change what is already in it
- [x] The README for someone who has never heard of OPlang: what it is, how to try it, how to have an AI build a site, and what it cannot do yet. What a server needs is in `SERVER.md` now
- [x] `BEST_PRACTICES.md`: how to get a good and safe site out of an AI with OPlang, what a person has to look at, and what to do before and after it goes online
- [x] Go over `SPEC.md`: whether every sentence is still true and can be understood without knowing how it came about. One was not true any more. The long tables are short points now
- [x] `CONTRIBUTING.md`, for whoever wants to change something, and `SECURITY.md`, for whoever finds a hole and should not write about it in public first
- [x] Look through everything that was ever committed for keys, addresses and other private things. Nothing was in there but keys made up for tests. Every commit has the name and the mail address of whoever made it, as always with git
- [x] The licenses of all packages that end up in a program, and whether a program has to name them. All of the 120 allow this. Whoever gives a program to others has to add their notices, and the README says so
- [x] A command that writes down those notices for a program: `oplang notices`. Every text is in there once, with the names of all packages that bring it along, and Rust's own library is in there too
- [x] Look for known holes in packages on every pull request and once a week (`tests/holes.py`). None in the 416 there are, on 2026-12-28
- [x] The same for the Docker images (Rust and Postgres), once a week (`tests/images.py`). On 2026-12-28, no hole in the Rust image was closed in a newer package. In the one of Postgres 5 were, but there is no newer build of it yet, and it is only for tests and `demo`. The Rust image is pinned to one exact build, and the search says when there is a better one
- [x] The settings on GitHub that a private repository can have already: a description, only actions of GitHub itself and only by their exact version, and branches that go once they are merged
- [x] Follow the README word by word as a stranger, on a computer that only has Docker and git. From nothing to the first page took 2 minutes with 4 processors. An AI that got the text from there built the site for the tennis club in 2 minutes and 21 seconds, and found a right program that the compiler refused
- [x] A page that says who could attack a site, what has to be trusted, and what is not covered (`THREAT_MODEL.md`)
- [x] Try it on Windows with WSL and Docker Desktop. Someone did: `demo` could not reach its database, and with the repair it works there
- [x] Try `oplang run` with Docker Desktop and its setting for the network of the computer. With WSL, that is enough: the app gets to a database on `127.0.0.1`, and Windows gets to the app. The note about the setting also comes when it is already on. Tried with 0.2.0 ([#16](https://github.com/labboy0276/OPlang/pull/16))
- [x] Docker without root. There, nothing could write into the folder of a program, so `run`, `build` and `test` did not work (`./test rootless`)
- [x] Make it public, and switch on what GitHub only offers for public ones: tests of people from outside wait for a click, nobody can push a key by accident, and holes can be reported in private, which `SECURITY.md` leads to

## 5b. Install it like any other tool
Before this, everyone had to clone this repository, let it build a Docker image, and write `../OPlang/oplang` for every command. Now it is like Composer or Lando: install it once, and then `oplang` works in every folder. The first preview came out on 2026-12-29.

Measured on 2026-12-29: the compiler alone is one file of 7 MB that needs neither Docker nor Rust, and `check` takes 0.006 s with it, instead of 0.44 s through Docker. Only what makes a program out of it (`run`, `test`, `build`, `deploy`) needs the image with Rust, which is about 390 MB to download, and Postgres with 120 MB.

First, what makes it one tool:
- [x] One file `oplang` that has the compiler, the guide and the scripts for Docker, git and ssh (`compiler/src/alone.rs` and `tool/`). 7 MB for Intel and AMD, and 6 MB for ARM. The tests build it for this computer, and try it with a real Docker
- [x] Build it for Linux and Mac, each for Intel/AMD and ARM, together with the release (`.github/release.sh`). On GitHub, all four were tried on the processor that they are for. On Windows it runs in WSL
- [x] `check`, `explain`, `changes` and `guide` run right in there, without Docker. So an AI can also use them where there is no Docker, as in many places where AI works
- [x] The image with Rust ready to download, for both kinds of processor, from GitHub's own registry (ghcr.io). `oplang` gets it when a command first needs it, says how big it is, and only takes the exact one that it was made with. The one of the first preview was tried from there
- [x] `oplang new my-shop`: a folder with a first page, a `.gitignore` that leaves out `.env`, and an `AGENTS.md` that sends an AI to `oplang guide`. `oplang practices` has the part of `BEST_PRACTICES.md` for the AI. And `oplang demo` instead of a script of its own
- [x] In this repository, `./oplang` still builds everything from what is there, for whoever changes OPlang itself

Then, how it gets to people:
- [x] Versions with three numbers, like 0.2.1, and `oplang version`. The last one goes up for repairs, and the middle one for something new or when a program may have to change, which the list of what is new then says first. 1.0 comes when that no longer happens without a big reason
- [x] Not every merge is a release, because many only change a text. Every other one makes a preview by itself. What is merged has passed the tests exactly as it is then, because a branch has to be up to date. A release is made when someone starts it on GitHub and says whether it has repairs or something new. That decides the number. It makes the list of what is new from the titles of the merged pull requests.
- [x] The first release: 0.1.0, on 2026-12-29. Afterwards, everything in the README up to the first page was tried with it as a stranger would, with what GitHub gives to everyone: installing, `update`, `new`, `check`, `explain`, `test`, `build`, `notices`, `changes`, `run` and `demo`
- [x] GitHub builds all of it, and a release only after a person has clicked. The jobs that put it out are the only ones that may write anything, and never run for a pull request. Every file gets a checksum and a proof of where it was built
- [x] Install it with one line (`curl … | sh`), which checks the checksum, needs no root, and says how to take it off again (`install.sh`)
- [x] `oplang update`, as with Lando: it gets the newest release, checks its checksum, and only then puts it in place of the old one, all at once, so that a lost connection breaks nothing. Where GitHub's own tool `gh` is there and signed in, that also checks that GitHub built it from this code. It says where to read what is new. `oplang update 0.2.1` goes back to an older one, and `oplang update --preview` takes the newest preview. The image with Rust comes along, and the old one goes. When Homebrew installed it, it says to use `brew upgrade`
- [x] `oplang` says when there is a newer release. It looks at most once a day, only when a person is at the terminal, sends nothing about them or their site, and a setting switches it off. It never updates by itself
- [x] After an update, sites that are online still run what they were built with. So `oplang update` says that they need a `deploy` to get it
- [x] The notices of what is in the file, next to it in each release (`NOTICES.txt`)

## 6. Bigger apps
- [x] Run `tests/deploy.sh` on all 13 systems again, because the scripts for the server changed a lot after that was last done. All of them passed on GitHub on 2026-12-28. This found three mistakes, which are repaired: every update on relatives of Red Hat shut visitors out for a moment, someone who saved something just when a move ended could get an error, and a program that was stopped while people used it could stand still, and once kept them waiting for 30 seconds
- [x] Browser interactivity, without scripts of one's own: `live` forms and searches, `sortable` lists, menus and dialogs
- [x] Live updates (server-sent events): `live` on a part of a page
- [x] Pages that change by themselves only ask again for what they can show: the columns that they read, and the rows that a query picks with `==`, like the messages of one room
- [x] Background and scheduled jobs (`job clean_up every day at ...`, `jobs.start(remind(visit.id))`)
- [x] Start programs of the server from a job, and follow what they say (`program agent "/usr/local/bin/agent"`, issue 22). `./app work` runs them, next to `./app serve`. They can read what the app tells them, use a terminal, get files and give some back, and have limits for memory and processors. `run --programs`, `demo --programs` and `deploy` start that worker, and a test makes up what a program says
- [x] Give such a program a token that a service gives just before each start ([#28](https://github.com/labboy0276/OPlang/issues/28)), and go on with one whose server has stopped, as often as the app says ([#30](https://github.com/labboy0276/OPlang/issues/30))
- [ ] A fresh token for a program that is running, through a file in its folder. Only when somebody needs it
- [x] Small gaps in pages ([#29](https://github.com/labboy0276/OPlang/issues/29)): tables in Markdown, a button that copies a text, a time that counts up, and times in the zone of the visitor
- [x] Database joins, by following a link: `.author.name`
- [x] Migrations that rename or remove a column or a table (`as "old_name"`, `drop .column`, `drop table`)
- [x] Existing databases that do not follow OPlang's own table layout (`table Customer existing "customers"`)
- [x] Database rules for the limits inside lists and stored types, and for the form of an `Email`
- [x] Encrypted connections to databases
- [x] Tables of other programs in MySQL and MariaDB
- [x] A command that looks into the database of another program and writes down its tables as OPlang (`oplang tables`), in Postgres, MySQL and MariaDB. A test puts odd tables into each, and checks that the program that comes out of it fits
- [x] A token in a text message. A `service` says which field has the receiver (`sends to "to"`), and that has to be a column of the account that the token is for. Codes to type over come with two-factor codes, in [part 9](#9-later-on-items). A number that is confirmed does not confirm the mail address of that account, nor the other way around
- [x] Sharing as a part of the table: who may read a row and who may change it, next to who owns it (`read by everyone where .public`, `change .text by Share.person`, `owned by paper`)
- [x] An `Id` that the visitor sends, for a column that no line in its table names, like a task that points to the project of someone else
- [x] More ways to say who may do what: some columns only (`read .name by ...`), people with a role (`by User where .is_staff`), and everyone who has a secret link (`read by .code`)
- [x] An error for a route that lets people set a column of their own account that a line goes by, such as `role`. One of our own test programs did that
- [x] A quick look before the `lock`, when the same one comes again after it, is accepted, also where a row is added
- [x] The rule about `lock` also looks at a lock that not every way takes: one on a row that a value picks which was worked out, one in a loop or in the second half of an `and`, `or` or `??`, and one after a function has given `none`. Of eight such routes that are not safe, it found one before and all of them now. One lock in a loop does not count for a second loop, so there it can still ask for one too many
- [x] Decided against it, see `SPEC.md`: a route in which the compiler cannot follow what decides runs so that Postgres itself refuses two at once (SERIALIZABLE, and again when it was refused). Measured with a gift code and 16 requests at a time: as fast as without on a large table, up to ten times slower on a small one, and a few gave up after 100 tries. And the papers on programs that are safe with READ COMMITTED (Vandevoort and others, 2021 to 2025) have a way to prove it instead of looking for known mistakes
- [x] Asking only once for a right. After a page has found a paper `for user`, the queries for its files and for who else sees it no longer ask whether this person may see that paper
- [x] An error for a field in a form that nothing uses. In the test against TypeScript, one of the planted mistakes went online that way
- [x] The visitor's real address behind a proxy, for the login limit
- [x] Building an index on a large table while people keep saving to it
- [x] A search for any number of words in the database, and one `where` for a list, its count and its sum (`all(.title contains w for w in words)`, `let found = Paper for user where ...`)
- [x] A limit of its own for any route, such as how many accounts one address can make in an hour: `limit 5 per hour`
- [x] Reading only the columns that a page uses
- [x] A page that uses `user.name` no longer loads the `name` of every note. Measured with 20 rows per query: a short name costs nothing that can be measured, and a text of 9,600 letters that nobody uses made it 20 times slower (54,209 against 2,624 queries per second)
- [x] A read that comes while a connection is being opened no longer ends up behind a slow one. It opens one of its own. What is left is the first 20 ms, in which nobody knows yet that the other one is slow (see `SPEC.md`)
- [x] Answers that are the same for everyone are kept, with nothing to write for it. The compiler finds out which pages that can be, `explain` says so for each and why not for the others, and a change in one of their tables ends that at once
- [x] A browser or a search engine that has a page already gets a short "nothing has changed" instead of all of it (ETag and 304), for every page that is kept
- [x] An answer that is kept only goes when something changes in the columns and rows that it shows, so a new account no longer clears every blog post. Everyone who has the same page open on the same server shares one answer. A test makes 120 random changes on two servers, and no page may miss one
- [x] SELinux in the tests of the servers. Containers have none, so nothing noticed when it forbade something that `deploy` does. Now GitHub also puts sites on virtual machines with AlmaLinux 9 and 10 and Fedora 45, where it is on, with all that the other servers are tried with. In the end, SELinux may not have forbidden anything that a site or `deploy` does. This found a mistake, which is repaired: where Caddy was there already, `deploy` says what to put into its settings, and Caddy did not start with that (`./test servers 'almalinux:10 and SELinux'`, on a computer with `/dev/kvm`)
- [x] The compiler no longer needs four times as long when twice as many lines of one function change the same variable: 0.18 s for 3,600 lines, and 0.67 s for 14,400

## 6a. Scripts of others, kept in a cage
Nobody else's script runs in a page. This keeps it that way, and still makes most things possible that need one: such a script runs in a frame that gets at nothing, and all that comes back is the value of one form field.

- [x] The cage (`guest`): a program declares the script, what it gets and which sites it may reach. The compiler checks both sides like the fields of a form, and `explain` says what each script gets to know
- [x] The attacks as a test, in Chrome and in Firefox
- [x] Whether a frame can move itself elsewhere with what it knows: no, the policy of the page stops that in both browsers. Whether WebRTC can be stopped: not in Chrome. So whatever goes into a cage counts as given to whoever wrote the script
- [x] A cage with an address of its own (`own address`, `OP_GUESTS`), for scripts that do not run without one
- [x] Statistics as a part of OPlang (`visits`), counted by the server without a cookie, in a table of the program
- [x] Frames of others from a fixed list: YouTube, Vimeo, Google Maps, OpenStreetMap and Spotify
- [x] Ready-made: a map, a chart and an editor, whose text becomes a page on the server (`.markup()`)
- [x] In OPlang's own script: where someone is (`locate`), and a page for when there is no connection (`/offline`). The camera needs none (`capture`)
- [x] Work for the computer of whoever sends a form (`work`), against programs that fill it in

Three things need real accounts or a real site to try them, so they come later, in [part 8](#8-more-of-the-outside-world): messages that arrive when the page is closed, Google Analytics, and Stripe's card field and Cloudflare's Turnstile in a cage.

Not possible: ads of Google AdSense, because its rules forbid them in a frame.

## 7. Tools
- [x] Tests that request whole pages (`as ann post "/notes" { ... }`)
- [x] Rows that a test adds itself before it opens a page. The program that goes online has nothing of them ([#13](https://github.com/labboy0276/OPlang/pull/13))
- [x] JSON in such tests, and what a service signs
- [x] Send files in such tests, and add rows with a file in them (`sample_file`, `sample_image`)
- [x] When an `assert` about a page fails, say what the page has instead
- [x] Try all of the script for browsers in Firefox too. Safari is in [part 9a](#9a-on-a-mac)
- [x] The line in the `.opl` file for a crash in the log
- [x] A way to put the first rows in a new database of a real site, like its first pages (`first_rows`)
- [x] Live reload while writing (`./oplang run`)
- [x] Say in plain words what a change did: what the program can do now that it could not do before, for people who do not read the code (`./oplang changes`, an idea from Brass)
- [x] `explain` says how someone gets a right: every place that sets a column of an account that an `access` or a line asks for, like `.admin`. An AI that built a site with nothing but the README missed that most
- [ ] An outline of a program in one call: every table, function and page with its place, without the code in it, and where each is used. In Brass's own test, that made the work of AI cheaper. Measure with `bench/ai` whether it does here
- [ ] Only the part of the guide that is asked for, like `oplang guide mail`. The guide has 100 KB. In a test of the language Tacit, AI did better with a longer guide up to a point, and then worse. So first measure with `bench/ai` whether a short one and looking things up do as well
- [ ] OPlang as a skill for AI tools such as Claude Code, so that "build this in OPlang" is enough in any folder. Until now, someone has to point the AI at `GUIDE.md`
- [ ] Code formatter and editor support
- [ ] Ready-made admin area, and a command that makes someone the first admin
- [ ] Grow `examples/blog` into a small site like WordPress: pages as well as posts, a menu to edit, more than one author role
- [ ] Packages. Last, because they are the biggest security risk

## 8. More of the outside world
- [ ] Making pictures smaller, and taking out where a photo was taken
- [ ] Files larger than 25 MB, and keeping them outside the database, such as in S3
- [ ] Colors and fonts in mail, and files that go with it
- [x] A header for one call, such as `Idempotency-Key`, so that a payment cannot be made twice, and keys that a service gives for an hour
- [x] Tokens signed with a key pair (RS256), as GitHub wants from an app: a private key as a setting that can only sign
- [ ] Such a token in a form, as Google wants it, and other kinds of keys, such as ES256 for Apple
- [x] `signed_by` for services that call their headers something else, and sign the time, a dot and the body
- [x] JSON in a test that opens pages
- [ ] An `access` for programs that send a key in `Authorization: Bearer`, so that no route can forget to check it
- [ ] The headers of an answer, such as where the next page of a list is, and services that want every call signed, such as AWS
- [ ] Messages that arrive when the page is closed (web push). They go through the servers of Google, Mozilla and Apple, so it takes real browsers and a real site to see whether they arrive. On an iPhone, only for sites on the home screen
- [ ] Google Analytics, for whoever needs it. In a cage its script loads, but nobody has seen it measure there: that takes a real account. Google does not support this in the similar frames of Shopify, and says that sending from the server is meant to add to its script, and not to replace it
- [ ] Try the card field of Stripe and Cloudflare's Turnstile in a cage with `own address`. In the trial before this was built, both loaded that way

## 9. Later On Items
Installing it:
- [ ] Check that a release was built on GitHub from this code also without `gh`, so that everyone has that check
- [ ] Say it louder when a newer release closes a security hole
- [ ] The notices of what is in the image with Rust, because we are the ones who give it to others. Each package in there has its license along. It also has programs under the GPL, such as gcc: find out what that asks for
- [ ] Follow the README again as a stranger, on a computer that never had OPlang
- [ ] A site says which version of OPlang it was made with, and `oplang` uses that one, so that it still builds the same in two years. Decide what happens when that version has a known hole
- [ ] Without Docker at all: `oplang` gets Rust and Postgres by itself. That takes a version of both for every system, so first see whether anyone misses it
- [ ] Windows without WSL. For that, the scripts have to become a part of the compiler

Bigger apps:
- [ ] Try workers for programs (`./app work`) on several computers with one database, and on a real server, on Intel/AMD and ARM. Until now, two workers on one computer were tried, and services of systemd in the test servers
- [ ] Try `deploy` and its relatives on real servers from a hosting company, also an ARM one, with rented storage for the backups and with Cloudflare in front. Until now they have only run on throwaway ones on one computer
- [ ] Tables of other programs in SQL Server, Oracle or SQLite. First ask who needs that
- [ ] Sign-in with Google and others, two-factor codes, API keys
- [ ] Someone who starts a program again by hand (`systemctl restart`) can give an error to whoever is saving something at that very moment: 82 of 320 times, with 12 people who save all the time. Updates and moves no longer do this, because they never start a program again that has visitors
- [ ] Jobs that wait under a name that the app no longer has: with a million of them, each look for the next job took 0.9 seconds
- [ ] `oplang tables` shows a column that the database computes by itself as a normal one, and then saving a row fails
- [ ] Keep the programs on a server away from the address where hosting companies give out keys of the server (`169.254.169.254`), unless the app says that it needs it
- [ ] A release that someone starts by hand and that waits for a preview is called off by the next merge (`.github/workflows/release.yml`)

## 9a. On a Mac
What was tried on a Mac, what still has to be, and what only a Mac needs. GitHub has Macs with an Intel processor, where Docker runs with Colima, and with an Apple processor, where no Docker runs. It tries both when a change can matter there, and once a week.

- [x] `oplang`, `demo` and `deploy` without the commands that a Mac does not have, like `timeout` and `sha256sum`, and with its old bash
- [x] With an Intel processor and Colima: `run`, `test`, `demo`, `build`, `notices` and `changes` (`tests/apart.sh`, `a Mac` in the tests)
- [x] Try what needs no Docker on a Mac with an Apple processor: the compiler with its own tests, `check`, `explain`, `changes`, `guide`, `new`, and the installer (`tests/apple.sh`, `a Mac with an Apple processor` in the tests)
- [ ] The rest with an Apple processor: `run`, `test`, `demo`, `build` and `notices`. This takes someone who has such a Mac
- [ ] The same with Docker Desktop. For `run`, with its setting for the network of the computer switched on: that works with WSL, and nobody has tried it on a Mac
- [ ] `deploy` and its relatives from a Mac to a real server. GitHub's Macs do not try that at all
- [ ] The pages in Safari: all of the script for browsers, the cage, and whether a chart is dark on a dark page. Its makers say so since April 2026, and nobody has looked
- [ ] Install it with Homebrew. That takes a repository of its own, `homebrew-…`. First look whether the name is free

## Project
- [ ] Test whether AI can change an app that is there already, as most work is that. Until now it only built new ones. The same change, such as folders for papers that can be shared as a whole, in the OPlang app and in the TypeScript one of `bench/ai/base`, by two models, three times each: 12 runs. Count what works, what broke, who sees what they should not, and minutes and tokens. It needs a new task and new hidden checks
- [x] Build apps with a ready-made recording of real use (PGO)
- [ ] A speed recording for ARM too, and for programs that are built on one kind of processor for the other. It knows functions by names that Rust makes from both, so the one from x86-64 fits none of those programs
- [ ] The same for programs with MySQL, with passwords of another program, or with patterns in text. They are built from other parts, so no recording fits them yet
- [ ] Before every release, or after changing the Rust version: run `bench/record.sh`, then `./test` and `bench/run.sh`, and update the numbers in the README. Last done on 2026-12-29, for 0.1.0. It was left out for 0.2.0 to 0.4.1, so do it before the next one
- [ ] A few times a year: take over the new rules for time zones (`tzdb_data` in `runtime/Cargo.toml`, then `runtime/src/zones.txt` and `compiler/app.lock`), because countries change their clocks. Apps get them when they are built again. In the same way, take over whom to trust for HTTPS (`webpki-roots`)
- [ ] Once a year: take over how languages write dates and amounts, with `node runtime/languages.mjs > runtime/src/languages.txt` and a new version of Node.js. It compares everything with what Node.js makes of it
- [ ] Once a year: compare `deploy/cloudflare` with https://www.cloudflare.com/ips/, and try `tests/deploy.sh` on the newest versions of all systems that `SERVER.md` names, and write new ones into `.github/needed.sh`. The key in `deploy/caddy.repo` ends in October 2028
- [ ] Replace the fixed pauses that are left in `tests/outside.py` by waiting for the thing itself, as `tests/live.py` and `tests/limits.py` do
- [ ] The same in `tests/browser.mjs`, where about 30 are left
- [ ] Teach `Writer` in `tests/random_programs.py` what it does not write yet: `visits keep`, `form work`, places, copying, popovers, sortable lists, `<time>` in the zone of the visitor, files in `public/`, the page for when there is no connection, guests with two looks, and passwords of other programs
- [ ] Measure 10,000 open pages on one server that each show something else
- [ ] Three checks compare seconds and fail when the computer is busy with something else: "a crowd at the sign-in is told at once" (`tests/limits.py`), "up to the limit and not more" and "whoever sends almost nothing is in nobody's way" (`tests/outside.py`). Make them count something instead, as "everyone can go on while a new rule is compared with all rows" does now: it asks the database how long someone waited. Two servers in `tests/outside.py` also start with half a second or a second for every statement, and on a busy computer the first questions of a server can take longer
- [ ] Measure when there is time: the memory of the mail worker, a pattern search in a long text, and packages that are built in two versions (`cargo tree -d`)
- [ ] Prove with a tool like Kani that the code that reads what visitors send cannot crash, such as `input.rs`, `parse.rs`, `json.rs` and `upload.rs` in `runtime/src`. Tests only try some values
- [x] Choose a license: Apache 2.0
- [x] The test in SPEC.md: the same app by AI in OPlang and in TypeScript, twelve times
- [x] Rewrite an app that is there already: a dashboard made with Laravel and Vue, by AI. What was missing for it ([#9](https://github.com/labboy0276/OPlang/issues/9)) came with [#13](https://github.com/labboy0276/OPlang/pull/13): rows in tests, the address of a service from a setting without a default, charts on a dark page, and `<svg>` and `<datalist>`. The dashboard uses all of that
- [ ] The same test with Rust, and with an app of another kind that OPlang was not made for
- [ ] A security review by someone outside the project
