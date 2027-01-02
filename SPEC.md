# How OPlang is designed, and why

The language itself is in [GUIDE.md](GUIDE.md), and how to use it is in [README.md](README.md). This file is for whoever wants to know why it is the way it is: the decisions, what it protects against and how, what it does not protect against, and how well AI does with it.

## Rules that settle arguments

1. **The compiler is the reviewer.** No human reads the code, so anything we care about must be checked by the compiler, not left to convention.
2. **Secure by default.** If security and speed conflict, security wins, and we look for a way to do the check at compile time so it costs nothing at runtime.
3. **One way to do each thing.** Fewer choices means fewer AI mistakes and retries.
4. **Familiar syntax, strict meaning.** Models already know braces, functions and types. The new part is what the compiler refuses.

## What it looks like

```
table Note owned by owner {
  owner: Id<User> cascade
  title: Text max 200
  body: Text max 10_000
  read by Share.person
}

route GET "/notes/{id: Id<Note>}" access signed_in(user) uses db.read {
  let note = db.one(Note for user where .id == id)?
  return page(note.title, <article><h1>{note.title}</h1><p>{note.body}</p></article>)
}
```

- Leaving out `access` is a compile error. Public routes must say `public`.
- Leaving out `for user` is a compile error, because notes belong to someone. With it, the query finds what the lines in the table let this person read: their own notes, and those that someone shared with them.
- Writing to the database here is a compile error, because the route only declares `db.read`, and because it is a GET.
- `note.body` is escaped automatically. Text cannot become HTML by accident.

## Decisions

### The language

- **It becomes Rust, and then one native program.** Rust has a mature optimizer, and checks a second time that what we generate is safe with memory.
- **There is no garbage collector.** Each request gets its own block of memory, which is freed all at once. Values never change, so everything can simply be copied, and who owns a value never comes up. That is fast, and the AI does not have to manage lifetimes.
- **Requests share nothing except through the database.** So there are no data races.
- **Errors are values that have to be handled.** There are no exceptions and there is no null, because AI tends to hide exceptions.
- **Every function says what it does besides calculating**, like `uses db.read, mail`. That shows exactly what code can touch.
- **Money is exact.** `Decimal<2>` has its number of decimals in the type. Rounding is always written out, and dividing says how many decimals to keep. Floats lose cents, and hidden rounding is where sums go wrong.
- **Dividing gives an optional**, in queries too, unless it is by a fixed number that is not 0. Otherwise a page with an average works until the day that there is nothing to count.
- **A moment has no time zone.** Showing it, or reading a day and a time, always names one, because "Which day is it?" has no answer without a zone. The rules of all zones are built into the program, so the answer does not depend on the server.
- **So are 94 languages:** how each writes dates, numbers and amounts. It comes from the Unicode CLDR, and is compared with what browsers make of it.
- **Text is sorted by character**, in the program and in the columns that it makes. Columns that were there before keep the order of their database. A sorted list must not depend on how a server was set up.
- **Patterns in text are checked by the compiler**, with the library that later runs them. It never goes back to try again from an earlier place. The size of a pattern times the length of a text has a limit, and so has the memory for what it remembers. Elsewhere, one odd text can keep a pattern busy for years.
- **What the compiler says is data**, with a suggested fix, so an AI needs fewer tries.
- **One file teaches the language**, and tests keep it in step with the compiler, because no model has seen OPlang in its training.

### Data

- **Postgres, with queries that the compiler checks** against the tables. A bad query fails before anyone runs it.
- **A dot follows a link:** `.author.name`, anywhere in a query. There is no `join ... on`. The row of a missing link is `none`, and so is what someone may not see. No row comes back twice. The link is in the table already, so writing down again what belongs together only makes room for mistakes. And a list does not get shorter because somebody deleted their account.
- **The database does the searching**, with `all(... for w in words)` and `any(...)` in a condition. In the comparison with TypeScript below, three of six programs in OPlang wrote out every word by hand, in 33 to 60 lines, and the other three loaded all rows and searched in memory.
- **Rows can get a name**, like `let found = Paper for user where ...`. The compiler writes that whole condition into each query that uses it, before it checks them. A list, its count and its sum have to go by the same condition, also after someone changes it.
- **A query loads only the columns that the route does something with.** The compiler works that out. Nobody has to think of it, and a column that is added later makes no old page slower.
- **Stored lists and JSON have a declared type too.** The database gets a rule made from that type, and keeps out what the program could not read, whoever writes it. That includes the limits of fields in a stored `type`, how long each text in a list is, and what a mail address looks like. One bad row would break every page that lists it. For names of zones and languages, addresses, and what is inside lists, there are small functions next to the tables, because a rule with 400 names in it would make every save slower.
- **The database makes a change itself**, to what it has at that moment: `set .tags = .tags.concat([x])`. For anything else there is `lock`. A row that is loaded, changed and saved without it does not compile, and neither does looking how many there are and then adding one. What someone else saved in between would get lost, or two people would both take the last place, and no test with one visitor shows it.
- **An enum says which choice may follow which:** `Sent then Paid or Draft`. It does not compile to change such a column when nothing says so, or `in any order`. The database looks at each step in the same moment as it saves, and a wrong one ends the request with 409. In programs that compiled and looked right, a report that was rejected got paid, or one got paid twice. One rule at the enum holds for every route, also for one that is written later.
- **Defaults are written by the program**, with every insert. `migrate` uses them only to fill rows that are there already. The database would go on using the old one after a change.
- **Only `drop` takes something away** when tables change. A new name keeps the old one in the database, with `as "title"`, and what the program does not mention stays. An update has two versions running at once, and it can fail, so each step has to work for both, and only a word that nobody writes by accident may lose data.
- **A mail address is kept in one way:** in small letters, and after the `@` as mail servers know it, so `bücher.example` is `xn--bcher-kva.example`. However people type it, they are the same person, and mail arrives.

### Who may do what

- **The table says it**, the query says `for user`, and there is nothing in between. A rule that each page has to repeat gets forgotten on one of them.
- The compiler makes one condition for each way in which someone can have a right, and joins them with `or`. A list of people is read first, as `id = any(array(select ...))`. With a million papers and two million shares, a page of 100 that someone may read took 0.2 ms like this, and 170 with `exists` or `in`.

### Tables of other programs

- **They keep their names, types and rules**, with `existing "customers"`. `migrate` only compares, and never changes anything there. That other program goes on using them, so nothing may change under its feet. Only a column with `cascade` in one of the program's own tables makes a foreign key to them.
- **Rows come in through the same checks as everything from outside.** One that does not fit ends the request, and the log says which column it was.
- **MySQL and MariaDB are only for tables of other programs**, with a client of our own of about 1,900 lines. A program's own tables are always in Postgres. Everything that the compiler promises about those, such as rules made from types, `lock`, and indexes that nobody waits for, would have to be built and proven a second time.
- **One query looks at one database.** A request that saves in two saves there first, then here. There is no way to save in both as one thing that never leaves one of them waiting for the other.

### Pages and input

- **Forms, addresses and JSON are read into declared types.** A wrong kind, a missing or repeated field, or too much of anything is refused before the route runs. A text, a list or a number without a limit does not compile. So nobody has to remember to check.
- **Pages are made on the server.** That is fast, and there is one place that decides who sees what.
- **What is the same for everyone is made once.** The server keeps such an answer and gives it to the next one who asks the same, until something changes in the columns and rows that it came from. There is nothing to write for that, because what someone writes can be wrong: a page with a name on it that is kept for all, or a list that stays old because one of ten places forgot to clear it. The compiler knows who may open a route, which tables it reads, and whether it looks at the clock or at the request, so it decides. Only a `GET` that anyone may open, that comes out of tables of its own and uses nothing but `db.read` is kept. With `public(visitor)`, that holds for people who are not signed in. The runtime looks once more: whatever asks for a cookie, a header or a session is never kept, no matter what the compiler said. We measured two other ways. A number for each table in the database, which every change counts up, made saving 17 times slower when 32 people do it at once. And a time to live alone shows old things. So each server counts the changes itself, as for `live`, and tells the others. It goes by what the page can show: the compiler writes down for each query which columns it reads and which value picks its rows, and for each change which columns it sets and what is known of the row. Where it does not know, it says that everything can have changed. So a new account does not end what is kept of a blog that only shows the names of its authors.
- **A page can change by itself, without a script of its own.** `live` stands on the part that changes, or on the form. OPlang brings one small script, always the same, and the policy of the page lets a browser run that text and nothing else. We looked at generating JavaScript or WebAssembly instead. Then every app would have code of its own in the browser, with its own mistakes, and a second place that has to keep the rules. The price is that a page itself can only do what that script can.
- **Scripts of others run in a cage.** A map, an editor or the script of a service is worth having, and is also the usual way in which sites get robbed: such a script can read and do all that the visitor can. So here each runs in a frame without an origin, with a policy of its own that names the sites it may reach. Data of a declared type goes in. What comes out is the value of one form field, which the route checks like anything from a browser, and a cage can never send a form that changes something. We looked at checking or rewriting such scripts instead. Browsers keep a frame shut far better than we could.
- **A map, a chart and an editor come with it**, in 40 to 80 lines each and without a library. The map is the only one with the origin of the site, because browsers otherwise do not say who asks for its pictures, and OpenStreetMap then refuses them. It is our own code, and may do less than the others: run nothing but itself, and only fetch pictures. What the editor gives back is text, and the server alone makes the page out of it. So nothing has to be cleaned up afterwards, which is where such editors go wrong. The chart and the editor are as dark as the page around them. Browsers pass `color-scheme` on to a frame that allows both, so that also holds when a visitor chooses it, and no script has to tell them. Whatever others have made stays on white, because nobody knows whether it has light letters, unless the program says `light and dark` where it declares it. Then that is in the frame from the start. A script could say it too, but the frame would be white until it runs.
- **An `<svg>` in a page has only shapes and words.** As a file format it can also run scripts, lead elsewhere and load things, and this is where many sites that clean up HTML went wrong. So there is a list of what it can have, and not of what it cannot. Even a color is checked, because `url(...)` in there loads something. Everything else goes in a file, which a browser shows as a picture and nothing more.
- **Visits are counted by the server**, as numbers for each day, page, site and kind of device. They go into a table that the program declares, so nothing is hidden, and the same rules hold for it. There is no number for different people, because that needs something that stands for each of them.
- **An open page only hears that something changed, never what.** It keeps a connection open at its own address, so its access rule has let it in, and then asks for the page again like anyone else. So nothing has to decide a second time who may see a row, and someone who lost that right gets nothing more. The compiler knows which tables each query reads and changes. The servers of one database tell each other with `LISTEN` and `NOTIFY`. Such a connection has no memory of a request, only the numbers of a few tables.
- **A test can open pages as different visitors.** It starts the real server with an empty database, so it goes through the same access rules, forms and cookies as people do. It runs in a network that leads nowhere, and settings that a server has to give are made up there. So a test cannot send mail, call a service, or need a key that someone would then write down.
- **A test adds the rows that it needs, and those never go online.** Many pages show what a job has brought, and no form can make that. Without this, people wrote a public route that adds rows, for the tests only, and hoped that it would never get out. A test may add any row, whoever it belongs to, because nobody asks. It cannot read or change them itself: what counts is what a page shows, and to whom. The program for a server is built without any of its tests.
- **What a new site starts with is in the program, and only comes once.** `first_rows` is a block like the one before a page in a test, and `migrate` runs it, in one transaction that also leaves a row in `op_first`. So two that start at the same moment do not add everything twice, one that is interrupted leaves nothing behind, and pages that the owner has removed stay away. Where a table has rows already, someone has begun without it, and it does nothing. A password in there does not compile: whoever can read the program would know it.
- **A failure says enough to repair it.** An `assert` that is not true says what the page has instead. A crash in the log names the line of the `.opl` file: the compiler leaves marks in the Rust that it makes, and turns them into a small table in the finished program. File names in it start at the folder of the program, so they do not tell where it was made.
- **A field, button, link or picture without a text for people who cannot see it does not compile.** Whoever makes the page can see it, and does not notice that something is missing.
- **What went wrong is one message**, as a page for people, which a program can design itself, and as JSON for other programs.
- **Fixed files become part of the program**, from the folder `public`. Every address in a page or style is checked, and gets the version of its file. So there is one file to put on a server, no path leads elsewhere, and browsers can keep everything until it changes.
- **The database keeps the files of visitors**, together with the row that they belong to. Large ones go in and out piece by piece, as fast as the visitor takes them. One that no row has any more is removed. So one backup has everything, no row is ever without its file, and there is no folder that someone can break out of. The price is that a file can be 25 MB at most.

### What goes on outside of a request

- **Mail is saved together with everything else that a request does**, and sent after that by the program itself, 4 at a time. Whoever sent the least goes first. So nobody gets mail about something that did not happen, and nobody waits for a mail server, or for someone who writes to a hundred people.
- **A job is a function that is started instead of called.** It waits as a row in the database, which is saved together with the rest of the request. A server locks that row, runs the job in one transaction, and removes the row at the end of it. What does not work is undone and tried again, up to 10 times in two days. So there is nothing else to set up, several servers can share them, no job is lost or runs before the thing that it is about is saved, and what it saves happens once. When it calls a service, that can happen twice, and only the service can prevent it.
- **Everyone takes turns.** 1,000 jobs of one visitor can wait, and 10,000 with those that are due later, so nobody holds up everyone else.
- **A job can run by itself**, at a time of day in a zone. During an update the version that started last decides about these times. When that one does not work and is gone again, the one before it goes on with its own.
- **Other services are declared in one place**, with their address and the headers with keys. In a call, the path is written in place, and so are the names of headers that only this call has. A few lines show everyone that a program talks to, and no value can send a key to someone else.
- **A program of the server is started by a job, and never by a request.** The job only saves that it should start. `app work` starts it, a process of its own next to the one that visitors ask, so that a program that takes a lot of memory or crashes takes no visitor along. What it says and how it ends come back as jobs. So its output is saved the way everything else is, a page shows it with the `live` that there is already, and an update of the site loses none of it. A worker takes a run only once. When it is gone, the run is over and says so: nobody knows what the program had done by then, and starting it again could do that twice. A program that can go on by itself is the exception. The app has to ask for it, with a limit, and is told `no` when the run ended in any other way. After an update, the worker of the old version only waits for what it has started. What such a program needs on a server, like a place of its own or code that it makes while it runs, only that worker allows, and not the process that visitors reach. Files go to a program and come from it by name, through the tables: it never learns where they are, and a link in the place of one is not followed. A test makes up what a program says, because the real one costs money and says something else each time. A token that a service gives for an hour is asked for just before the start, by the worker, so it never waits in a table.
- **Names from elsewhere** go in with `kind: Text as "type"`, because other services do not follow our rules for names.
- **When a visitor leaves halfway, everything is undone** that the request did. Only when it has already told a service to do something, or has saved its part in another database, it goes on to its end, also when the server is busy. For that it gets up to 70 seconds, from the database too, and some memory that is only for such requests. A payment cannot be undone, so the program has to be able to save that it was made.

### On a server

- **Settings are declared with a type**, like input. The program reads them before it does anything else, and does not start when one is missing or wrong. A key cannot become text: a program can sign with it, check a signature, and ask whether a visitor sent the same one. The other ways end with a password that was meant for testing, or with a key in a log.
- **One command puts a site online**, over `ssh` on a plain server: Caddy for HTTPS, Postgres, and systemd, which keeps the program running. That takes no account with anyone, and nothing else to learn or install.
- **A new version starts next to the old one.** With each request, Caddy looks up in a small file which of them is the current one. Telling Caddy about every update would cut off visitors who are just connecting.

### On your own computer

- **`oplang` is one file.** It has the compiler, the guide and the scripts for Docker, git and ssh inside. So the guide that an AI reads is always the one of the compiler that checks its code.
- **What only reads a program needs no Docker**, like `check` and `explain`. An AI often works where there is none, and runs these after every change.
- **Building needs Rust, a linker and Postgres, so that happens in Docker.** The image with them belongs to one version of `oplang`, and each `oplang` takes exactly that one. So the same version builds the same on every computer.
- **It never updates by itself.** A new version can refuse what the old one accepted, and a site is only as new as its last `deploy`. So a person decides when.
- **In the repository, `./oplang` builds the compiler and the image from what is there.** Both use the same script, `tool/run.sh`.

## What it protects against

[THREAT_MODEL.md](THREAT_MODEL.md) has the short version: who could attack, what has to be trusted, and what is not covered.

### Who sees and changes what

- **Forgetting to ask who someone is:** every route has to declare its access.
- **Reading or changing other people's data:** a table that points to a person, or to something that belongs to one, says whose its rows are, or that they are nobody's. It also says who else may read, change, add or delete them, or only some of their columns. That can be everyone, accounts of some kind, the person in a column, whoever is in a list, whoever may do that with what the row belongs to, or whoever knows a code that nobody can guess.
  - A query `for user` can only do what that allows. The database gets it as a part of the same query, so nothing can happen in between. Without `for` it must limit itself to what is theirs, or say `any_owner`.
  - Adding a row to something, or moving it there, takes a right to that as well. So does letting a row point to anything that not everyone may see, when its id comes from a visitor.
  - What a query finds by following a link is `none` where they may not see it. It does not compile when it would give them more of an account than a line lets them see.
  - A calculation can go wrong, and that would say something about a row that they may not see. So the database only calculates with a row after it has found that they may.
- **A mistake of the compiler itself:** before anything is built, a small second part (`compiler/src/second.rs`, about 600 lines) goes through the finished queries of all routes, functions and jobs that read, change or delete rows. Each one on a table that says who may do what has to ask for whom it is: with the account of whoever is signed in, a row that was loaded before, a code that nobody can guess, or a condition from a line of that table, compared in the same way with the same value. A line without a condition only counts for the columns that it names. It only gets the finished text, and nothing that the rest of the compiler has worked out. It does not know whether a query asks the right thing, only that it asks. It does not look at a query that only adds a row. And what it does not know, like code that belongs to no route, function or job, or a query that it cannot take apart, it leaves out without saying so. An `if` before it counts when it asks the account for something that a line of that table goes by, and an `any_owner` counts for the queries that do the same to that table. It does not look at the rights to rows of other tables that a query brings along, like `.author.name`. Its own tests damage finished queries in many ways, and it has to notice each time.
- **People who make themselves an admin:** a route where people set a column of their own account to anything, like `role`, does not compile when an access rule or a line in a table goes by that column.
- **People who give others, or themselves, more than they have:** who is in a list is up to whoever has the thing that it is for. When a line lets others decide that too, or change what an account is like, the compiler looks for people who could give more than they have. It tries every value that makes a difference for the conditions of that line, and refuses it if there can be any. People cannot choose there what they may do themselves, unless a line says how far that goes, and nobody can both add themselves and say yes to it. A line that lets people read a code gives them what the code opens, so that counts as well. What routes and functions ask of such a row or account is compared in the same way with what the lines let people give, and `explain` says it at the route: the route that changes the role may refuse some of it, and that is not looked at. A name that nothing is known about counts as such a row, so there can be one note too many.
- **A column that is empty:** `not (.until < time.now())` is true where there is no time at all. A line that is true because an optional column is empty, and would not be for some value there, does not compile until it says what it means for `none`.
- **Someone who looks at what an AI made:** `oplang explain` lists all of this, and marks each line with which people let themselves in, or change who may do what. It also lists each column that pages show to people without an account, and what everyone with an account gets out of tables that do not say whose their rows are. That comes from what the compiler loads for each page, so it can name one too many, such as a column that a page only compares with something, but leaves out none that is in an answer. What a route saves in a cookie or sends by mail is in other parts.

### Accounts

- **Guessing passwords:** 10 tries per address and account in 5 minutes, then status 429. Every try takes as long as the hardest one that is there, also without such an account.
- **Passwords that another program stored:** one is only checked if that takes at most 128 MB, a quarter of the memory, and 13 times the work of our own, or for bcrypt a cost of 14, and for PBKDF2 5 million rounds. So nobody who can write a hash can use up the server.
- **Signing up with the address of someone else:** an address counts for nothing until the person has shown that they read its mail.
  - When a program lets people sign up, an access rule, a condition or a query that goes by the address, like `user.email == settings.owner`, has to ask for that too, or it does not compile. Neither does a route for signing up that makes someone an admin because of their address.
  - A token from a mail shows that someone reads it, and not that they made the account, because whoever signed up with that address knows the password. So a route that confirms an address, or gives an account another one, has to ask who is signed in, or for the password. One that only makes the account then has to ask for a new password. And one that lets someone in with a link has to take away a password that nobody has confirmed.
- **Taking over an account by mail:** a token has 256 random bits, works once and for one thing, and ends after a time, and when the password or the address changes, whoever changes them. The database only has its hash.
  - It can only be made for a person whom a query has found, and only go out by mail. One that lets someone in, or sets a password, does not compile when it is mailed to another address than that of its account.
  - What it is for can have a value in it, so one that went to a new address cannot confirm another.
  - A GET route cannot use one, because mail programs open links. Asking for more of them does not end it.
- **A login that stays behind on a computer that others use:** it ends when the browser closes, and after 16 hours at most. Only when the program asks for more, as it should after someone has ticked a box for that, it stays for 30 days. An account has at most 100 sessions that end the same day and 100 that stay longer, so neither kind pushes out the other. Each ends with the password that it was started with, also if that changes at the same moment.
- **A login that nobody can end any more:** when someone signs in, the login that this browser had until then ends in the database too. Its cookie is gone after that, so nobody could sign it out.
- **Finding out who has an account, or filling a mailbox:** a route that sends mail for anyone takes the same time with and without an account, and waits for the disk in both cases. It works 10 times in 5 minutes for each visitor, and each address gets at most 10 messages in that time. Someone who is signed in cannot send more than that to one address either, and nobody can send more than 100 in all, except for people that someone picked, such as an admin. Mail from a job counts for whoever started it, also when one job starts the next.

### What comes in and what goes out

- **SQL injection and cross-site scripting:** queries and HTML are their own types. Raw text cannot become either. Browsers are also told to run no script at all, or on a page with `live` only the one that OPlang brings, which they know by its fingerprint. The same goes for the one that keeps a page for when there is no connection.
- **Scripts of others:** they get at nothing of the page, its cookies or its storage, cannot send anything as the visitor, move the page, open windows, or use the camera, and one that runs without end does not stop the page. In the tests, a script tries all of that in Chrome and in Firefox. It hears which site it is on, and not at which address, because that can have something secret in it. One with an address of its own can keep things there, open windows and send forms, and is refused at the address of the site.
- **Frames of other sites:** only five are possible, and none of them can move the page. `oplang explain` names them.
- **Text that becomes a header**, in an answer or in mail: a subject is one line, an address is checked, and cookies are encoded. In a call to a service, a value with a line break in it ends the request.
- **Forged requests from other sites:** refused by the server. GET routes cannot change anything.
- **Links that lead people astray:** `redirect` cannot leave the site. Leaving it is another function, with the site written in place or a checked `Url`, and `oplang explain` lists every one. No value in a path changes where it goes: an empty one, `.` or `..` becomes `%00`, which is never found. Browsers get a list of the sites that a form may end up at.
- **Links and requests that someone made up:** a signature needs the key (HMAC-SHA256). What it is for is part of it, and so is where each value begins and ends, so none can be used for something else. It is made with a key that comes from the one in the settings, so it never is what a service with the same key would send. Comparing takes as long for a wrong one that is almost right.
- **Messages that only look like they are from a service:** `signed_by` checks the signature before anything in the message is read. What was signed more than 5 minutes ago is refused, if the way of signing has a time. For services with headers of their own, that can be named too. The id, the time and the signature of `standard` come from headers of one family: when a message has some of both, `webhook-` and `svix-`, they all have to say the same.
- **Making the server call an address that a visitor chose:** a program can only call the services that it declares. Where a call goes is settled before the first request, values in a path are encoded, and a redirect is not followed. Keys only go into the headers of a service, over HTTPS and after checking who is at the other end.
- **A made-up name for the server:** whole addresses, as in feeds, start with the setting `OP_URL`, and never with what a request says. While someone writes a program, with `oplang run` or `demo`, it only answers to names of this computer, to numbers, and to the name in `OP_URL`. So a page of another site cannot read it through a name of its own that leads there. Online, the proxy in front decides which names get through.
- **Harmful files from visitors:** nobody can send one before the access rule has let them in. What it is comes from the file itself, and never from its name. Browsers only show pictures, video and sound, where no script can run, and save all others.
- **Files that should not be public:** only what is in `public` when the program is built. Links to elsewhere, parts of the program and hidden files stay out. Scripts in drawings and in web pages from there do not run.

### Using up the server

- **Requests that run away:** there is no recursion and no `while`, and there are limits on loops, memory, rows, time and body size. A loop is stopped after 100 million turns, or after 5 seconds without a pause. Numbers from visitors have limits, and so do lists that they can add to.
- **Asking too often:** any route can have a limit, like `limit 5 per hour`, for each account where people have to be signed in, and otherwise for each address, also of people who are signed in. What a page of another site loads, like an image, is counted apart, so nobody can use up what someone else may. The browser says that it is one, and a script can say so too. So a script gets a limit twice: once as each of the two. It is in the memory of one server. When that has room for 200,000 of them and all of it is taken, the next one gets in: who comes from so many addresses is not stopped by a limit, and everyone else would be.
- **Slow queries:** one passes over at most 100,000 rows. One that reads a whole table because an index is missing does not compile, and only `contains` and `all` have none that could help. Nor does one that sorts a table of MySQL by a column that can be `none`, because no index there has that at the end.
- **Slow or vanishing visitors:** whoever takes their answer too slowly is dropped, sooner when memory runs short. Whoever sends a form or a file may be as slow as a phone on a weak network, 8 kB a second. Less than that runs out of time, with status 408.
- **One visitor, or a crowd, taking everything:** connections, waiting answers and uploads, pages being made, and password hashing each get a fixed share of the memory. A request that does not fit is told "busy", at once or after 5 seconds.
  - What someone sends takes room when it arrives, and not when it is announced. Password hashing is capped even when the client hangs up.
  - One address gets at most a quarter of the connections, of the line for hashing, of the calls to other services, of the room for files on their way and for large answers, and of the places for requests that wait for something in the middle of saving. Of the connections that a thread has to a MySQL database, it gets at most half.
  - Whoever waits for a service in the middle of saving leaves room for people who only save something. When all places for that are taken, the next one is told so before it calls the service.
  - When there is no room for all files on their way, the one that has come furthest goes first, and the others wait up to 30 seconds.

### Keys and code

- **Leaked secrets:** what people type as a password (`Secret`) and the keys of a server (`SecretKey`) cannot be logged, shown, stored or sent. A header that is for a key has to take it from a `SecretKey`, also in a single call. That is a setting, or what a service answered, and never what a visitor sent. A private key (`PrivateKey`) can only sign tokens, which are a `SecretKey` themselves and good for less than an hour, and `oplang explain` lists which code uses which key. What is said about a wrong setting never has its value in it. A secret or a token cannot be in the path of a link, because paths are written to the log when a request fails.
- **Keys in the code:** the compiler knows private keys, and the keys of 17 well-known services, by their looks. It refuses them anywhere in the code, also in a comment, and in the files of `public`, and does not repeat what it finds.
- **A program that looks different from what it does:** characters that nobody can see, or that show others in another order, are refused, also in texts and comments. Emoji and some languages are written with three kinds of them (U+200C, U+200D and those that pick how a character is drawn). Those pass only directly after a visible character that English is not written with, so never after a name like `admin`. What `oplang explain` shows of the code is on one line and without comments, so that nothing in it can pass for an answer.
- **A folder from someone else that decides how it is built:** checking and building a program runs nothing that came with its folder.
  - Cargo and the Rust compiler are started somewhere else, so a `.cargo/config.toml` or a `rust-toolchain.toml` there names no other programs to build with.
  - Only the Rust that oplang wrote is built. Whatever else is in `.oplang`, such as a `build.rs`, is removed first.
  - No `.opl` file is read or fixed through a link that leaves the folder, and nothing of the build is written through one. `.oplang` itself can only be a link into the folder that `CARGO_TARGET_DIR` names, which no program's folder can set, and there only to a folder that is empty or that oplang built in before.
  - `./oplang` lets cargo keep its work outside of the folder, in a Docker volume for this folder alone, and removes a `target` that is in `.oplang`. A ready-made build could have come with the folder, and cargo takes that for its own work when the dates fit. Whoever runs the compiler without `./oplang` and without `CARGO_TARGET_DIR` builds in `.oplang/target`, and has to know where the folder came from.
  - An installed `oplang` checks and explains a program without Docker, so it could read other files of yours. It only reads and writes what is in the folder of the program, as above. git only gets old versions out of a repository, and starts none of the programs that a repository can name, also at a terminal.
  - `oplang changes` stops when what it should compare with is not clear: when a tag or a branch has the name of what looks like the number of a commit, or when several things with the same name are not the same commit.
  - Names of files, commits and what a server says can be from anyone, and an AI may read them. What nobody can see in there, or what changes the order of the rest, is shown as `?` or as its number, by one list everywhere.
  - A `HOST` in the `.env` of a folder does not let others in the network in, and the database of `oplang demo` has a new password each time.
  - The containers get no rights of root that they do not need. What only checks and explains gets no network, no settings, and a folder that it cannot write to.
- **An `oplang` that someone has changed on its way to you:** the installer and `oplang update` only use HTTPS, compare a checksum, and try the new file before it takes the place of the old one. The file names the Docker image that it takes by its content, so no other one can pass for it. A release is built on GitHub from what is on `main`, and GitHub signs what it built and from what. The jobs that can put something out never run for a pull request, and what is out is never replaced. The packages and the parts of Rust in the image have fixed checksums, and new versions of what others make wait for a week. Where GitHub's tool `gh` is new enough, the installer also asks that the file was built from `main`. The database for tests and demos is one exact build of it too, and once a week GitHub looks whether a newer one closes a hole.
- **An AI that does more than it was asked:** effects are declared on every function, route and job, and `oplang explain` lists them. `oplang changes` compares two versions, and says in plain words what the new one can do that the old one could not: who gets in, what it reads and saves, whom it sends mail to, and which rights changed. It also names every part whose code is different, because plain words do not say all of it. It does not stop anything by itself.
- **Programs that a visitor should not start:** a visitor cannot run code, unless the app starts a program that does. Then these rules hold.
  - The path is written in place or comes from the server, and so does all of its environment, or a function of the app gets a key for it from a service. There is no shell, and arguments are a list. What a visitor typed cannot become an option: it has to come after a fixed `--`, or behind the name of an option. A program that does not know `--` can still take it for one, and the compiler does not know that.
  - Only a job can start one, with an effect of its own, and no `public` route can lead to it. `oplang explain` says for each program where it is, what it gets, and who can cause it to start, and `oplang changes` when any of that is new.
  - It runs as the user of the app, and can do all that this user can, like reading its files. It cannot read the memory or the environment of the app, which has the address of the database and the other keys, unless it runs as `root`. That also holds while someone runs `migrate` or `check` there. Its arguments are in the list of processes.
  - It has limits for its time, its silence, its output, and how many run at once. Everything that it starts ends with it: a small process around it adopts what loses its parent, asks it to end, and ends it by force after 5 seconds. It does the same when the whole service is told to stop at once, as systemd does. That process also sees when the worker is gone. If something ends that process by force too, the worker ends what is left in the first group of processes, removes the folder, and says that something may still run. A run that waits for a day, of a program that the app does not have any more, ends with an error. Not sooner, because the worker of an older version can meet runs of a newer one.
  - The values of the keys that it gets are replaced in its output before that is saved, also where one is cut in two. Not when the program writes them in another way, such as in base64.
- **Poisoned packages:** there are no packages yet. When there are: no install scripts, and no access unless granted.
- **Memory bugs:** there is no unsafe code in the language.

### The database

- **Someone on the way to it:** outside of a network of its own, the connection is encrypted unless the address itself says `sslmode=disable`, or `ssl-mode=disabled` for MySQL, and there is no setting that takes any certificate. One that nobody known has signed is only enough for Postgres together with a long password: it shows that it knows that password, and that it is at the other end of this same connection. Whoever only passes things on has another certificate. For MySQL, the certificate has to be known, and for Postgres too when the address names one or says `verify-ca` or `verify-full`. A certificate that may not sign others only counts for the names and the time in it.
- **A database that asks for the password itself:** without encryption it does not get it, and the program ends with what to do. Only `send_password=yes` in the address, or `send-password=yes` for MySQL, allows it. Ways to sign in that only prove who knows the password go on working. When MySQL lets a program in because it still remembers the password, the log says that it will not after a restart.
- **One that does not answer:** a visitor waits at most 30 seconds, and a program that starts or runs `migrate` gives up too.
- **An answer to a save that gets lost**, also when a pool of connections in between only says that the database is gone: the program asks over another connection what became of it, for up to 10 seconds, so whoever saved something hears whether it is there. Only when that gives no answer either, or none that is certain, as after some crashes, they hear that nobody knows.
- **Tables that another program fills:** nothing in there is trusted. A value that its type cannot have ends the request, and the page does not say what it was.
  - For MySQL, `A` and `a` are the same text, and often `á` too. So every `==` there also compares the bytes, next to what an index can do. Only one that goes on after a row, in the order of that text, does not. Otherwise an order could be refunded once for each way to write its id.
  - MySQL 8.4 can answer a right query wrongly: where one follows a link, like `.seat.board`, and may only do so for some people, it can forget for whom. It happens when it turns that `EXISTS` in a `LEFT JOIN` into a join of its own (semijoin). So those queries tell it not to (`NO_SEMIJOIN`). MariaDB does not have the mistake. `tests/rights.py` found it.
  - No code opens anything with fewer than 16 characters, in there or in a table of our own, where an older version can have put one.
  - `migrate` lets the program try each of its queries before it goes online. It refuses two names for one table, because the lines of one would not count for the other, and links that take `A` and `a` for the same where the ids do not.

### On a server

- **A server that only looks as if it runs:** when a thread that answers visitors breaks down, and not just one request, the server finishes what it is doing and ends with an error. Then systemd starts it again.
- **Trouble during updates:** with `deploy`, the old version goes on until the front page of the new one works.
  - A server that is told to stop answers the requests that have arrived and finishes what it is doing, within 8 seconds. Only for requests that have told a service to do something it takes longer, at most 70 seconds more. A new one refuses to start when the database does not fit the program.
  - `migrate` first makes the indexes on columns that are there. On a table of 16 MB or more, people go on saving meanwhile. Then it changes the tables as a whole or not at all, and never waits long for one, because that would hold up everyone else. Others can read and save while it compares the rows with a new rule, or fills in what an older version did not have.
  - When that fails for another reason than a busy table, the indexes go again, so that a new `unique` does not refuse what the version that runs saves.
  - Until the new version has the visitors, the database keeps what the old one needs to start again: `migrate add` only adds, and what is left over goes after that. When the new one does not work, the old one's own `migrate` takes its rules out again, and empties what the new one had filled in for it.
- **Losing everything with the server:** `deploy` sets up a daily backup in another place, once the settings say where. It is locked before it leaves the server, with a key that also has to be kept somewhere else. The first one is made right away, so that a mistake shows, and a later `deploy` says so when the last one is older than two days. One that breaks off halfway does not count. The program knows nothing of them: another user makes them.
- **A backup that someone has changed:** putting one back tries the program with it next to the site. It ends all logins, because a stolen one could be in there, and all links that work once, because they could have been used.
  - `psql` is told to take nothing from it but what is for the database. Should it ever do so all the same, it can start no program there, and gets at no files and nowhere else. A `psql` from before August 2025 cannot be told that, so `restore` stops there, and says how to get a newer one.
  - What the site had up to that moment only goes when all of it has arrived on the computer of whoever asked for this.
- **One program on a server harming the others:** `deploy` gives each users and a database of its own, without any rights, and systemd shows it little else.
  - Its settings are out of its own reach as well: systemd reads them and hands them over.
  - The old and the new version are two users, so whoever breaks into the old one during an update cannot look into the new one, or stop it. Nor can the old one stay: 80 seconds after it has been told to stop, it is gone.
  - It cannot change what Caddy does, which normally every program on the server can. Nor can it get past Caddy to another one, or take its place while that starts again: visitors come through a socket that systemd holds, and only Caddy can use it.
  - The database gives it at most three quarters of the connections, and it closes them when nobody has visited for a minute.
- **Moving away from a server that someone broke into:** that one can run nothing at the new server, and nothing at the computer of whoever moves it. Only data, settings and a certificate go along, but those can have been changed.
- **A server that someone broke into, against whoever looks after it:** `deploy` and the others give it nothing of this computer, such as its keys, and use none of its answers before they have the right form. The rest of what it says is only shown, with its name in front of every line, so that nobody takes it for something that this computer says, and neither does an AI that reads along. Nothing in there can move the cursor, hide something, or change the order of what is seen.

## Known gaps

Nobody outside the project has reviewed any of this. What we know of ourselves:

**What the compiler does not see**

- It follows an address that nobody has confirmed through names, functions, lists and records, and a value that is loaded, changed and saved through names and functions. A program can take detours that it does not see. So those rules find mistakes, and do not stop someone who wants to get around them.
- A row that is locked before counting has to be one that everyone needs who counts the same. Sometimes the compiler takes a lock as enough that is not: where a value that was worked out picks the row, where a loop or only the second half of an `and`, `or` or `??` locks it, or where a function gives `none` before it gets to that.
- That two requests do twice what may only happen once is refused where a flag, a status or the row itself decides about it, and not where a total does that. We thought about running such a route so that Postgres itself refuses two at once (SERIALIZABLE), and decided against it. On a small table it was up to ten times slower with a gift code and 16 requests at a time, a few gave up after 100 tries, and it would be the slowest just where many people want the same thing. The compiler would also have to say in which routes, and those are the ones that it does not recognize. A proof that a program is safe without it, as in the papers of Vandevoort and others, is still possible later.
- Who may read a row is only known for tables that say so. One that points to no person, and to nothing that belongs to one, does not have to: a list of patients without accounts, or a copy of a private note. A page can show all of it to everyone, and only `explain` says so.
- Whoever can set a column of their own account that a line goes by, such as `role`, gives themselves what the line gives. The same goes for whoever may change a column of a row that decides who reads it. The compiler refuses the plain cases, where a column of their own account takes what they send, also through a name, a function or a comparison: for columns with `Bool`, a choice or a `Text` that a line or a route goes by, and for an `Int` that a line goes by. It also sees what they send when it is only tidied up, like `form.role.trim()` or `"{form.role}"`, but not through more than four names or functions. It accepts `if form.admin { true } else { false }`, because someone wrote down there that it is meant, and it does not see it in two steps or through another table. `explain` says it, like `which anyone can get with POST /me`. A route goes by it when it is for `when user.admin`, or answers `forbidden()` or `not_found()` to the others. One that sends them to another page, or only shows more to some, is accepted, because that is also how people get to a form that they have to fill in first. There, `explain` says `everyone chooses their own .admin here, and GET /all asks for it`.

**Accounts, keys and mail**

- Passwords are not wiped from memory after use, and the keys of a server stay there.
- A signature has no end of its own, and only a new key takes it back, together with all others.
- Mail that waits for its mail server is in the database as it will be sent, with the tokens in it. When the line to the mail server breaks just after it took a message, it gets that one again.
- A token in a text message is as safe as the service that sends it and the number that it goes to. Someone who gets that number later, or takes it over at the phone company, gets what is sent there. The compiler knows to which column a message goes, and not what the service does with the rest of what it gets. And who decides by a number, like `user.phone == settings.owner_phone`, has to ask themselves whether it is confirmed: the compiler asks for that only where someone signs in, and for mail addresses.
- Files from visitors stay as they are: nothing looks for viruses, and a photo can still say where it was taken.
- Pages are compressed by Caddy, so someone who watches the network could try to guess a secret on a page from its size (BREACH). For each guess the visitor would have to click on something, because other sites cannot open a page in their name in any other way. A page with `live` is different: it is loaded again whenever something in its tables is saved. So nobody has to click when the one who guesses can save something that shows up there, as in a chat. Do not put a secret on such a page.

**The database**

- Inside a network of your own, the connection to it is not encrypted, unless its address asks for that.
- A request that saves in two databases can end with only one of them saved, when the server or the line breaks between the two. The visitor then hears that nobody knows, and the log says it, but nothing repairs it.
- In a table of another program, nothing checks that the row is there which a new one points to, or keeps out what does not fit.
- A read that comes within 20 ms after another one can share its connection, and waits for it when that one turns out to be slow. After those 20 ms, the server knows and takes another connection, or opens one, unless there are as many as there may be.
- The rules for time zones are as old as the build, so an app has to be built again when a country changes its clocks. `.date_in(zone)` in a query goes by the rules that Postgres has, which can be older or newer. `.without(zone)` on a stored list does not find an older name for the same zone that another program wrote.

**Answers that are kept**

- A change that no OPlang program made, like one by hand, shows up after 10 seconds at the latest (`OP_KEEP_SECONDS`). One that another server made takes a moment, normally less than a tenth of a second.
- What is kept goes when a column changes that it reads, in a row that it can have. That is only known for rows that a query picks with `==`. A list of the newest of everything goes with each new row. And a change that only names the `.id` of a row can be about every page that picks its rows by something else.
- Behind several servers, whoever saves something and then gets a page from another one can see what was there before, for that same moment. A page that changes by itself does not: when our script asks, it says from which server it heard of the change, and only that one gives it an answer that is kept. Any other one makes it anew. So behind several servers, thousands who have the same page open can be as many questions for the database.
- An answer that is kept comes sooner than one that is not. So whoever measures that can tell whether someone else has just asked for the same address.

**Pages that change by themselves**

- They notice what OPlang programs save, not what another program changes in the tables, nor that time goes by.
- Whoever has such a page open can tell when something changes in one of its tables, also when that is a row they may not see. They do not hear what, or whose.
- Every change to a table lets everyone who has a page with it open ask for that page again, also when nothing on theirs is different. With thousands of them and a change every second, that is most of what the server does.
- The script for them is tested in Chrome and in Firefox, and not in Safari.
- `LISTEN` does not work through a connection pooler that gives each transaction another connection. There, changes by other servers do not show up.

**Scripts of others**

- What a cage gets can get out. In Chrome, a script can send it away through WebRTC, although the policy forbids that, and taking that part of the browser away did not hold. So whatever goes in counts as given to whoever wrote the script, and `oplang explain` says so.
- A script can show whatever it wants inside of its frame, also something that looks like a form for a password. What someone types there goes to the script.
- Those with an address of their own share it, so they can get at what the others keep there.
- `limit` on a route counts on each server by itself, and starts from nothing with every start and every update. People who share an address, like in an office, share the limit too.
- `work` on a route slows down programs that fill in forms, and does not stop one that is made for it: a fast computer needs far less time than a browser. With several servers for one database, the same work counts once on each.
- Visits can be made up by anyone who sends requests. For each day, only the first 500 sites that led somewhere are told apart.

**On a server**

- The program speaks plain HTTP and needs a proxy for HTTPS, which `deploy` sets up. Elsewhere, `OP_PROXIES` has to say so, or the login limit sees every visitor as one address, and an attacker could briefly lock someone out.
- Caddy does not limit how many connections one visitor has, as the program itself does.
- The sites on one server share its disk, its processors and Postgres. One that is taken over can still fill those up, and then the others are slow or stand still.
- Whoever takes over the whole server can also remove its backups, unless the place where they are keeps for a while what is removed.

**On your own computer**

- The checksum of `oplang` is in the same place as `oplang` itself. So whoever can put out a release in our name can change both. Only the signature of GitHub says more, and `oplang update` only looks at that where GitHub's tool `gh` is there and signed in.
- Nothing says when a release closes a security hole. `oplang` only says that there is a newer one, and only to a person at a terminal. For that it asks GitHub at most once a day, which then sees the address of that computer. `OPLANG_NO_UPDATES=1` switches it off.
- Whoever can start containers on your computer can do everything there, unless Docker runs without root. That is how Docker is, and `oplang` needs it to build.

**Not covered at all:** wrong business rules, stolen passwords, bugs in the operating system, Rust or Postgres, and mistakes in our own compiler. No language can promise "secure against everything."

## Left out so far

Scripts of your own in the page itself, messages that arrive when a page is closed (web push), packages, mobile and desktop apps, a program's own tables in another database than Postgres, and calling Rust libraries.

## The test

Does AI really write better sites with this? To find out, it builds the same app several times in OPlang and in TypeScript, with the same models, the same task, and the same hidden checks. Rust comes later.

| Measure | Target | December 2026 |
| --- | --- | --- |
| Works | Hidden-test pass rate at least equal to TypeScript | Met: 6 of 6 programs passed everything, with TypeScript 3 of 6 |
| Security | Fewer holes than both, using the same attack suite | Not shown: no attack reached someone else's data in any program |
| Speed | Within 10% of the hand-written Rust version | Met, see the README |
| AI cost | Fewer total tokens than Rust | Not measured |

If it misses on security or speed, the design changes before we add features.

**What was done.** The app was a site where people keep contracts and receipts: accounts, a list with amounts and a search, files, sharing a paper with someone who may read or change it, and a public link that can be withdrawn. Claude wrote it twelve times: three times in each language with Sonnet 5.6, and three times with Haiku 5.5. For OPlang it got `GUIDE.md`, for TypeScript any packages that it wanted. Then came 77 hidden checks: 35 for what was asked, 33 attacks, and 9 for a second line of defense, such as the flags of a cookie. All of it is in [bench/ai/](bench/ai/README.md), to do it again. Except for the checks, the numbers below are averages.

| | OPlang | TypeScript |
| --- | --- | --- |
| Checks passed, Sonnet | 77, 77, 77 | 77, 77, 77 |
| Checks passed, Haiku | 77, 77, 77 | 74, 70, 76 |
| Lines of code, without empty ones | 445 | 946 |
| Minutes to write it, Sonnet and Haiku | 4.8 and 9.9 | 3.8 and 7.5 |
| Tokens written, Sonnet and Haiku | 21,000 and 74,000 | 33,000 and 83,000 |
| New tokens read, Sonnet and Haiku | 89,000 and 141,000 | 60,000 and 113,000 |
| Pages per second with 2 processors, a list and a paper (Sonnet) | 5,900 and 10,000 | 2,000 and 2,000 |
| Planted mistakes that went online | 10 of 34 | 34 of 34 |

What went wrong in the three TypeScript programs by Haiku: two answered odd text with status 500, one of those also spoiled file names with other letters and refused a file of exactly the largest size, and in all three a stranger could lock someone out by guessing passwords.

The planted mistakes were the same in both languages, one for each attack, put into one program one at a time. In OPlang, the compiler refused 11. Another 13 cannot be made, because the runtime does that part. The hidden checks noticed every one that went online.

**What it showed about OPlang.**

- Of the 10 that went online, 5 were about who may see or change a shared paper. The compiler checked the owner of a row, but sharing switched that off: 121 of the 221 queries said `any_owner`.
- A query could not look for any number of words. Sonnet wrote them out one by one. Haiku loaded all papers to look through them, which ended in an error from 64 MB on.

**The same again, after both were in the language.** Now lines in a table say who may do what, and `all(... for w in words)` looks for any number of words. Haiku wrote the site three more times and Sonnet once, with the same task and the same checks. TypeScript did not change, so it was not written again.

| OPlang | Before | After |
| --- | --- | --- |
| Checks passed | 77 of 77, six times | 77 of 77, four times |
| Queries that say `any_owner` | 121 of 221 | 21 of 150 |
| Lines of code, without empty ones | 445 | 394 |
| Minutes to write it, Sonnet and Haiku | 4.8 and 9.9 | 4.1 and 6.9 |
| Tokens written, Sonnet and Haiku | 21,000 and 74,000 | 18,000 and 73,000 |
| New tokens read, Sonnet and Haiku | 89,000 and 141,000 | 94,000 and 141,000 |
| Computing time for the list and for one paper, server and database together (Sonnet) | 0.83 and 0.48 ms | 0.59 and 0.62 ms |
| Planted mistakes that went online | 10 of 34 | 9 of 34, and 2 of those change nothing |

All four wrote the same lines about sharing into their tables. Of the 21 queries that still say `any_owner`, 14 look up an account, and the others are for the public link. Two of the mistakes about sharing went online. One takes the `where .can_edit` out of a line in a table, and then readers can change a paper. No compiler can know that this is wrong, but `oplang explain` lists the line. The other one shows papers that someone shared among one's own. The two that change nothing leave out checks that the table makes anyway. The other five went online before as well: saving over what someone else has just saved, three about the public link, and the limit of five files. The hidden checks noticed all 7 that do something.

The page with one paper became slower, for two reasons. The database now checks in four queries whether this person may see the paper, which takes 0.10 ms. The rest comes from the program: this time Sonnet gave the public link a table of its own, and that takes one more query.

Another AI, told to break the new rules, found eight ways around them and one correct query that did not compile. Among them were a list that anyone could join, an account that counted as part of a team, and a calculation that gave away an amount in a hidden row. All of that is fixed, and has a test.

**Read this with care.** The author of the language wrote the task and the checks. It is one app, of a kind that OPlang was made for, written a few times by each model, and both sides knew that it would be attacked. After the changes to the language, Sonnet wrote it only once.
