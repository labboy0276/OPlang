# OPlang guide

Everything needed to write OPlang. It is written for an AI with no earlier knowledge of the language. The compiler is strict on purpose: when it refuses something, change the program, do not look for a way around it.

Workflow: write `.opl` files in one folder, run `oplang check --json`, fix every problem, repeat until `"ok":true`, then `oplang test`. `oplang run` starts the app, and starts it again after every change to a file, which open pages then show by themselves. It needs a Postgres address in `DATABASE_URL`, and what its `settings` ask for. `oplang demo` does the same with a throwaway database of its own. `oplang stop` stops either of them. Both only answer to `localhost`, to a number like `192.168.1.5`, and to the name in `OP_URL`.

If you cannot run the compiler, say so: hand over the code as unchecked, and ask for the output of `oplang check`. If something is not in this guide, OPlang does not have it. Say that instead of inventing syntax.

## A complete program

```
table User {
  email: Email unique
  password: Password
}

table Task owned by owner {
  owner: Id<User> cascade
  title: Text max 200
  done: Bool = false
  created: Time = now
}

route GET "/tasks" access signed_in(user) uses db.read {
  let tasks = db.all(Task for user order .created desc limit 100)
  return page("Tasks", <main>
    <h1>Tasks</h1>
    <ul>
      {for t in tasks {
        <li class={if t.done { "done" } else { "open" }}>{t.title} <small>{t.created.date()}</small></li>
      }}
    </ul>
    <form method="post" action="/tasks">
      <label>New task <input name="title" required/></label>
      <button>Add</button>
    </form>
  </main>)
}

route POST "/tasks"
  access signed_in(user)
  form { title: Text min 1 max 200 }
  uses db.write
{
  db.insert(Task { owner: user.id, title: form.title })
  return redirect("/tasks")
}
```

(It also needs `/login` routes, shown under Accounts.)

## Files

- All `.opl` files in the folder are one program. There are no imports. Names are global. Every file is whole on its own: nothing starts in one file and ends in the next. A file that is a link to somewhere outside the folder is refused.
- Pictures and other fixed files go in the folder `public` next to them, see Files for everyone.
- Top-level items: `table`, `type`, `enum`, `settings`, `database`, `service`, `program`, `guest`, `visits`, `fn`, `route`, `job`, `style`, `test`, `first_rows`, and `drop table`. Order does not matter.
- Types and enum choices start uppercase, everything else lowercase. Comments are `// ...`. No semicolons.
- Characters that nobody can see are refused, also in texts and comments, because with them a program can look different from what it does. Where a page needs one, write it like `&shy;` or `&#8203;`. Emoji and languages that are written with a joiner (U+200C, U+200D) or a variation selector stay as they are, because there it follows a character that English is not written with: `"❤️"` is fine, and a joiner after `admin` is not.

## Types

| Type | Notes |
| --- | --- |
| `Int` `Float` `Bool` `Text` | No automatic conversion. `n.to_float()`, `f.round()`, `t.to_int()` (gives `Int?`), `"{n}"` |
| `Email` | An address that mail can go to. What a visitor types in capitals is kept in small letters, so it is always written in one way. It can have plain letters, digits and signs like `.` `+` `-` `_` `'`, which every mail server takes. After the `@`, letters of all languages are fine, and are kept the way that mail servers write them: `info@bücher.example` becomes `info@xn--bcher-kva.example`. Usable wherever Text is, and `[Email]` where `[Text]` is, but not the other way around |
| `Decimal<2>` | An exact number with 2 decimals (0 to 12 are possible). For money, because a Float is not exact |
| `Time` | A moment. `time.now()`. Not a form field, so ask for a `Date` and a `TimeOfDay` |
| `Date` | A calendar day, like a birthday or a due date. Shown and read as `2026-01-31` |
| `TimeOfDay` | What a clock shows: `14:30`, or `14:30:15` |
| `Zone` | A time zone, shown and read as `Europe/Paris` |
| `Language` | A language that people read, shown and read as `nl` or `en-GB` |
| `Id<Table>` | Every table has `id` automatically: a number, and a later row has a higher one. Ids of different tables do not mix. For other kinds of ids, see Tables |
| `T?` | Optional. The empty value is `none` |
| `[T]` | List |
| `Map<K, V>` | Lookup table, with one value for each key |
| `Html` `Xml` `Reply` | Markup, XML, and what a route returns |
| `Url` | An address, from `url.to("/tasks")` for a page of this site, or from `url.parse(text)`, which gives a `Url?`: `none` unless it starts with `https://`, `http://` or one `/` |
| `Secret` | A password or a key that someone sends. Can only go to `password.hash`, `auth.login` or `equals` of a `SecretKey` |
| `Password` | A stored hash. Cannot be shown, compared or sent |
| `SecretKey` | A key that only the server knows, see Settings and secret keys. Also one that a service gives, see Other services |
| `PrivateKey` | A private RSA key in `settings`, which can only sign tokens, see Other services |
| `SignedIn` | The user from an `access` line or from `auth.redeem`. Has all User fields |
| `Image` `Upload` `File` | A picture or any file in a form, and a file that a column keeps, see Files from visitors |
| `HttpAnswer` | What another service answers, see Other services |
| `Ended` | How a program of the server ended that a job has started, see Programs of the server |

`type Card { title: Text, note: Text? }` declares a record. Make one with `Card { title: "x" }` (optional fields may be left out).
When others call a field something else, or something that cannot be a name here, say so: `kind: Text max 50 as "type"`. JSON, forms and addresses then have `type`, and the program has `kind`. This is for `type`, `form`, `query` and `body`, and not for a `type` that a column keeps. In a table, `as` says what the database calls a column, see Tables that are in use.
`enum Status { Open, Done }` declares choices, written `Status.Open`. `Status.all()` is the list of all of them. Everywhere outside the code (pages, `"{s}"`, JSON, form values, addresses, the database) a choice is its exact name, `Open`, or another text: `enum Status { Open as "open", Done as "it is done" }`. Form and query fields can be enums, so do not parse them from Text. For a column that changes later, an enum also says which choice may follow which, see Database.

## Statements

```
let a = 1                      // never changes
var n = 0                      // can be assigned: n = n + 1
let t: Text? = none            // give a type when the value does not show it
if a > 0 { ... } else if b { ... } else { ... }
if let x = optional { ... } else { ... }
for x in list { ... }
for i in range(0, 10) { ... }  // 0 to 9
for key, value in table { ... }
return value
```

- Values never change. Only a `var` can be assigned, and only as a whole. There is no `while` and no recursion. A request whose loops run for 5 seconds is stopped.
- Names cannot be reused while the first is still in scope.
- An expression whose value goes nowhere is an error: `n + 1` on a line of its own does nothing.

## Expressions

- `+ - * / %`, `== != < <= > >=`, `and or not`. Integer `/` drops the remainder. Nothing can be divided by 0, so `a / b` and `a % b` are optional: write `total / n ?? 0`, or `if let each = total / n { ... } else { ... }`. In a longer sum, that goes in parentheses: `1 + (total / n ?? 0)`. Only with a fixed number, like `n / 2`, there always is a result. One that is too large ends the request with status 500, or with 400 when a query works it out (`set .n = .n * form.a`), so give numbers in input a `max` that your sums can take. That goes for a Float too: there is no `Infinity` and no `NaN`, not in a program and not in the database, and `f.round()` ends the request when the result does not fit an Int. `==` compares whole values, also lists, records and lookup tables (unless a `Password` or `Html` is in them).
- Text: `"Hello {name}, {n + 1}"`. Escapes: `\n \t \" \\ \{ \}`.
- Between three quotes, text is exactly what is written, without escapes or values: `"""\d{4} "x" {y}"""`. If it starts on a new line, that line break and the indentation are left out.
- Fixed days, times, zones and languages: `date("2026-01-31")`, `time_of_day("14:30")`, `zone("Europe/Paris")`, `language("nl")`. The compiler checks that they exist.
- `text contains part` (exact case), `item in list`
- Optionals: `x ?? default`, and `a ?? b ?? default` for the first one that is there. `x?` gives the value or stops: in a route it answers 404, in a function returning an optional it returns `none`. `x?` alone on a line is a guard. There is no `a?.b ?? c` as in other languages, because without an `a` it stops at the `?`.
- `if c { a } else if d { b } else { c }` and `match s { Status.Open => 1, else => 2 }` are values. A match must cover every choice, each of them once, with `else` last.
- `[f(x) for x in list if cond]` builds a list. `[1, 2]` is a list.
- `[l.sku for o in orders for l in o.lines]` goes through lists in lists. Build long lists this way, not with `concat` in a loop, because that copies the whole list every time.
- `all(x > 0 for x in list)` says whether that is true for each of them, and `any(x > 0 for x in list)` whether it is for one at least. Without anything to go through, `all` is true and `any` is false. Both work in queries too, see Searching.
- `[x for x in list order x.age desc, x.name]` builds a sorted list. Sort by any number, text, date, time or `Bool`. Capital letters sort before small ones, so use `x.name.lower()` for names. `none` comes last, and first with `desc`. Queries sort in the same way.
- `{"a": 1, "b": 2}` is a lookup table, and `{u.id: u.name for u in users if cond}` builds one. When a key comes twice, the last value counts, but the same key cannot be written out twice. `[x for x in list order x.name group x.kind]` builds one with a list for each kind.
- `key in table`, `table.get(key)` (optional). A lookup table keeps the order in which its keys were added. A key can be a choice, an id, a text, a date and so on, but not a Float.

Methods:
- Text: `len() is_empty() trim() lower() upper() starts_with(t) ends_with(t) replace(a, b) first(n) split(t)`, and `to_int() to_decimal(2) to_date() to_time_of_day() to_zone() to_language() to_id(Note)`, which give optionals. For patterns, see below.
- List: `len() is_empty() first() last() get(i) take(n) concat(list) without(value)`, `has_any(list) has_all(list)` (whether some or all of those values are in it), `join(t)` on `[Text]`, `sum()` on numbers, `min() max()` on numbers, text, dates and times. `first`, `last`, `get`, `min` and `max` give optionals. There is no `list[i]`.
- Map: `get(key) len() is_empty() keys() values()`.
- Int: `to_float() to_decimal(2) with_commas()` (`1,234,567`), `min(n) max(n)`. Float: `round() to_decimal(2) min(n) max(n)`. Optional: `is_some() is_none()`.
- Decimal: `round(2) divide(b, 2)` (optional, like `/`) `to_float() with_commas() min(n) max(n)`, and `round(0).to_int()`.
- Date: `year() month() day() weekday()` (Monday is 1, Sunday is 7), `month_name() weekday_name()` (in English), `plus_days(n) plus_months(n)` (January 31 plus one month is the last day of February), `days_until(date)` (below 0 for an earlier one), `at(time, zone)` (the Time when clocks there show this), `start()` (its first moment in UTC).
- TimeOfDay: `hour() minute() am_pm()` (`2:30 PM`), `plus_minutes(n)` (after midnight it goes on at 00:00), `minutes_until(t)` (below 0 for an earlier one).
- Time: `date_in(zone) time_in(zone) plus_days(n) plus_seconds(n) seconds_until(time)`. In UTC: `date() time() hour() minute() iso() rfc2822()` (`Wed, 23 Dec 2026 14:30:00 +0000`, for feeds).
- Compare dates and times with `<`, `==` and so on. They cannot be subtracted: use `days_until` or `seconds_until`.
- Dates and times stay within the years 1 to 9999. When `plus_days`, `plus_months`, `plus_seconds`, `at` or `date_in` would leave them, the request ends with status 500, like for a number that is too large. In New York, `9999-12-31` at 23:00 is such a moment.
- Url: `full()` is the whole address as Text, for places outside of this site: `url.to("/posts/{id}").full()`. For pages of this site it starts with what the server has in `OP_URL`, like `https://example.com`. Without that, it only works on the server itself.

Time zones: a `Time` has none, so it is shown for a zone, and made from what someone types with `form.day.at(form.time, zone)`. Changes of the clocks are taken care of. A server cannot see which zone a visitor is in. `<time local={...}>` lets the browser write a moment in that zone ([Pages that change by themselves](#pages-that-change-by-themselves)). For anything else, keep a `zone: Zone` in the User table, and let people choose: `<select name="zone" aria-label="Time zone">{for z in time.zones() { <option selected={z == user.zone}>{z}</option> }}</select>`.

Languages: dates and numbers are written differently in each. These methods take a `Language`:

| With `let l = language("nl")` | |
| --- | --- |
| `d.full(l)` `d.long(l)` `d.short(l)` | `woensdag 23 december 2026`, `23 december 2026`, `23-12-2026` |
| `d.month_name(l)` `d.weekday_name(l)` | `december`, `woensdag` |
| `t.short(l)`, for a TimeOfDay | `14:30`, and `2:30 PM` for `en` |
| `n.format(l)` `n.money("EUR", l)`, for an Int or a Decimal | `1.234,50`, `€ 1.234,50` |
| `l.name()` | `Nederlands`, the name in that language itself |

An amount keeps the decimals of its number, so an Int has none. All of this is written as browsers do it, so some of the spaces in there are ones where a line cannot break. In a test, compare with `n.money("EUR", l).replace_matches("""\s""", " ")`.

Digits are always 0 to 9 and years are like 2026, also in languages where browsers show others, such as `fa`, `bn` and `th`.

There are 94 languages. A country only stays where it makes a difference: `"nl-NL".to_language()` gives `nl`, and `"nl-BE"` stays `nl-BE`. Give the page its language too, with `PageInfo`. The words on your pages are not translated for you. To let people choose, name the ones that you have: `{for l in [language("en"), language("nl")] { <option value={l} selected={l == user.lang}>{l.name()}</option> }}`.

Patterns (regular expressions) are written in place, best between three quotes:

```
fn is_code(t: Text) -> Bool { return t.matches("""[A-Z]{2}-[0-9]{4}""") }           // the whole text has to fit
fn first_number(t: Text) -> Text? { return t.find("[0-9]+") }                       // the first part that fits
fn hashtags(t: Text) -> [Text] { return t.find_all("""#\w+""") }                    // all of them
fn year_and_month(t: Text) -> [Text]? { return t.groups("([0-9]+)-([0-9]+)") }      // what is in the parentheses, in the first place that fits
fn one_space(t: Text) -> Text { return t.replace_matches("""\s+""", " ") }          // the new text is plain, so `$1` means nothing
```

- There is no looking ahead or back, and no `\1`, because such patterns can run forever. `(?i)` at the start ignores upper and lower case.
- `\d`, `\w` and `\s` stand for the digits, letters and spaces of all languages. For codes and addresses, write `[0-9]` and `[a-z0-9_]`.
- For a fixed text, use `contains`, `starts_with`, `split` or `replace`.
- The size of the pattern times the length of the text has a limit, and going over it ends the request with status 500. Short patterns can take hundreds of thousands of letters. Give the field a `max`, or check `text.len()` first.

Exact numbers: a number in the code is a Decimal where one is needed (`price * 1.21`, `price > 0`, `Item { price: 9.90 }`), and an Int can multiply one (`price * count`). Where nothing asks for one, `5.00` is a Float: write `let price: Decimal<2> = 5.00`.

- `+ - *` lose nothing, so a product has the decimals of both sides: `Decimal<2>` times `Decimal<4>` gives `Decimal<6>`. Where fewer are expected, round: `(price * rate).round(2)`. Halves go away from zero.
- There is no `/`, because the result may never end. `a.divide(b, 2)` says how many decimals to keep. It is optional unless `b` is a fixed number: `total.divide(n, 2) ?? 0`.
- With other Ints and Floats, convert first: `n.to_decimal(2)`. A Float is rounded as it reads, like the database does: `1.005.to_decimal(2)` is `1.01`.

## Functions and effects

```
fn label(t: Task) -> Text { return if t.done { "done" } else { "open" } }
fn open_count(user: SignedIn) -> Int uses db.read { return db.count(Task for user where .done == false) }
```

`uses` lists exactly the effects used, including those of functions it calls. Too many is also an error.

| Effect | Needed for |
| --- | --- |
| `db.read` | `db.one` `db.all` `db.count` `db.sum` `db.avg` `db.min` `db.max` `db.group` |
| `db.write` | `db.insert` `db.update` `db.delete` |
| `auth` | `auth.login` `auth.sign_in` `auth.logout` `auth.token` `auth.redeem` `password.hash` `password.none` |
| `secrets` | Reading a `SecretKey` from `settings` |
| `clock` `random` `log` | `time.now()`, `random.token()`, which gives 32 letters and digits that nobody can guess, `log.info(text)` |
| `request` | `request.header` `request.bearer` `request.language` `cookie.get` |
| `cookies` | `cookie.set` `cookie.remove` |
| `http.read` | `get` of a service |
| `http.write` | `post` `post_form` `put` `patch` `delete` of a service |
| `mail` | `mail.send` |
| `jobs` | `jobs.start`, see Jobs. What the job itself does counts there, and not here |
| `programs` | `start` and `stop` of a `program`, only in a job, see Programs of the server |

## Tables

```
table Post owned by author {
  author: Id<User> cascade        // deleted together with the user
  slug: Text max 80 unique
  body: Text max 10_000
  status: Status = Status.Open    // default, may be left out of an insert
  parent: Id<Post>?               // optional
  read by everyone where .status == Status.Open
}
```

Field words: `max n`, `min n`, `unique`, `cascade`, `in any order` (see "Which choice may follow which"), `= default` (a fixed value like `0`, `"x"`, `[]`, `Status.Open`, `time_of_day("09:00")`, `date("2027-01-31")`, `zone("UTC")` or `language("en")`, `now` for Time, `today` for Date in UTC). Only columns and settings have defaults. A changed default counts for new rows, and rows that are there stay as they are. Without `cascade`, a row cannot be deleted while another one refers to it: that ends in an error.

A column can also hold a list, a `type`, or a list of a `type`, which is stored as JSON: `tags: [Text max 20] max 9 = []`, `address: Address?`, `lines: [Line] max 50`. They are loaded as a whole, but an update can change one value in there (see Database). A list that something is added to needs a `max`, because without one it grows until the row is too large to load. Ids do not go in there, so use a table with a row for each link. When a `type` that is already stored gets another field, make it optional, or `migrate` refuses the rows that lack it.

`index .author, .status, .id desc` on a line of its own inside the table makes queries that filter and sort by those columns fast. `unique` and `Id<...>` columns already have an index. The compiler asks for one where a query would read the whole table to find its rows, and says which. With `or`, each side needs one, and so does a value between two others, also when the list is sorted by something else. `contains` cannot use an index. `index .tags` makes looking in a list fast. All text in one `index` or `unique` together can have at most 2600 letters, so give those columns a `max`.

`unique .post, .user` on a line of its own allows each combination once, such as one vote per person per post. A row where one of these columns is `none` never counts as taken. The line is also an index for queries on its first columns. `migrate` refuses to add it while the table holds duplicates.

Do not declare `id`, unless it should be something else than a number: `id: Uuid` gives every row one that nobody can guess, and says nothing about how many there are. With `id: Text max 40`, whoever adds a row gives it one, like the code of a country: `if let c = db.insert(Country { id: form.code, name: form.name }) { ... }`, because there can be one like it already.

### Tables that are in use

`migrate` changes the tables to what the program says, also when people have saved things in there already. By itself it takes nothing away, and when something does not fit, it says so and changes nothing.

```
table Paper as "document" owned by owner {     // was `table Document`
  owner: Id<User> cascade
  heading: Text max 120 as "title"             // was `title`
  state: State = State.Draft
  drop .old_notes                              // was a column, and goes with all that is in it
}
enum State { Draft, Finished as "Done" }       // was `Done`
drop table Visitor                             // was a table
```

- **A new column** needs a default or a `?`, unless the table is still empty. Rows that are there get the default. So do the empty ones, when you take away a `?`, and `migrate` says how many.
- **Another name:** write the new one, and with `as` the one that the database has. Nothing moves there, so everything goes on while the program is updated, and an older version still works. The database calls a table like the program does, but in small letters, with `_` between the words: `user_note` for `UserNote`. Without `as`, `migrate` finds something new next to something that nobody uses, and asks whether that is the same.
- **What the program does not mention any more** stays in the database, also the files in such a column, and `migrate` says so. `drop .old_notes` in a table, or `drop table Visitor`, takes it out with everything that is in it. Here you write the name that the database has: for a column that was `heading: Text as "title"`, that is `drop .title`. For a name that cannot be written like that, `drop .notes as "Old Notes"`. Nothing but a backup brings it back, so only write `drop` after asking the person.
- **The type** of a column that is there stays. For another one, make a new column, and let a route fill it for the rows that are there.
- `migrate` builds an index while people go on saving, however large the table is.

### What a new site starts with

Rows that have to be there before anyone comes, like the first pages, the kinds of products, or the account of the owner, go in `first_rows`. `migrate` adds them, so `oplang run`, `demo` and `deploy` do too:

```
settings { owner: Email }
first_rows {
  let ann = db.insert(User { email: settings.owner, password: password.none(), name: "Ann", admin: true })?
  for title in ["About", "Contact"] { db.insert(Page { by: ann.id, title: title, path: title.lower() })? }
}
```

- **It happens once**, and all of it or nothing. When one of the tables that it fills has rows already, `migrate` says so and adds nothing, now and later. Rows that someone removes do not come back, and what is changed here later changes nothing in a database that has them. So for an app that people use already, this is not the way to add more: make a page for that.
- A program has one `first_rows`. What works in there is what works before a page in a test: `let`, `var`, `if`, `for`, `db.insert` without `for` or `any_owner`, and calls. Nobody visits the site yet, so there is no mail, no job and no session. It can read settings, and then `migrate` needs those too. It cannot hold files: put those in `public`.
- **Never a password.** It would be the same wherever the program runs, and everyone who sees the program knows it. So `password.hash` is refused there. Give the account `password.none()`, and an address of a setting. That person then asks for a new password, and only who reads that mail can choose it.
- It is for what belongs to the site. Made-up people and orders, to see how a page looks, belong in a test.
- A test starts with an empty database. One that begins with the line `first_rows` has these rows.

### Tables of other programs

A program can also work with a database that is there already, like the one of a shop or a forum. That other program goes on taking care of its tables. Say what they are called there, and name just the columns that you need:

```
table Customer existing "customers" {
  id: Int as "customer_no"
  name: Text max 80 as "full_name"
  phone: Text?
  kind: Kind
  index .name
}
table Invoice existing "billing.invoices" {    // in the schema `billing`
  id: Uuid
  customer: Id<Customer> as "customer_id"
  total: Decimal<2>
  paid: Bool = false
}
table Visit existing "visits" {                // its rows have no id
  id: none
  customer: Id<Customer>
  at: Time = now
  index .at
}
enum Kind { Person as "person", Company as "legal entity" }
```

- **`oplang tables <folder>` writes them down for you.** It looks into the databases that the settings in the `.env` there name, changes nothing, and prints a `table` for each one that the program does not have yet, with its columns, links, choices and indexes. Take what you need, and leave out the rest. It cannot know who may see what, so the compiler still asks for `owned by` or lines. What it leaves out stands there as a comment: columns of a type that OPlang does not have, and those that sound like a secret.
- **`migrate` changes nothing in such a table.** It compares it with the program, and says what does not fit and what to write in its place: a column that can be empty is a `Text?`, another number has other decimals. So run it early. `index` and `unique` only say what the database has already, and `migrate` says what is missing. When an insert leaves out a column that the database wants, it says that too.
- Without a line for `id`, the ids are numbers in a column `id`. A table that points to people needs `owned by` or lines, like any other one.
- What is in there can be anything, and the program does not start to trust it: a row with something that its type cannot have, like a choice that the `enum` does not know, ends the request with status 500, and the log says which column.
- Text is compared and sorted there by the rules of that database. A text that is too long for its column ends in 400.
- A link may lead to a row that is gone. So what `.customer.name` finds is always a `Text?`. And when your own table points to one of theirs, nothing checks that the row is there: load it first. Only with `cascade` does the database check it, and then it deletes yours together with theirs.
- `User` can be such a table too, see Accounts.

Tables of another program can also be in MySQL or MariaDB:

```
settings { shop_db: SecretKey }                // APP_SHOP_DB on the server: mysql://user:password@host:3306/name
database shop mysql settings.shop_db
table Customer existing "customers" in shop { name: Text max 80 as "full_name" email: Email unique }
table Pin { customer: Id<Customer> text: Text max 99 index .customer }
```

- Your own tables, and `User`, are always in Postgres. A program that has neither needs no Postgres.
- The address can end in options, like `?ssl-mode=required`, which encrypts also inside your own network. Outside of it, that is always so. `ssl-ca=` and the name of a file is a certificate to trust for this database.
- Without encryption, the server never sends the password itself, because anyone in between could read it. MySQL 8 asks for it when it does not remember that user, such as after a restart. Then the error says what to do: `ssl-mode=required`, or `send-password=yes` when nobody else can get in between.
- **One query looks at one database.** An id of a row there can be saved here, but no dot leads from one to the other: load both. Lines like `read by .customer` do not get there either. To save the id of a row that not everyone may see, load that row first, with `for user`.
- **A route can save in both, but not as one thing.** What goes there is saved first, and what is here right after that. If the connection breaks in between, the visitor hears that the server does not know whether it was saved, and the log says which of them has its part.
- In there, a query cannot look inside lists, work out the day in a time zone, change a list or a record in its place, or change rows while it looks at others of the same table. Load the row with `lock`, and set the whole column. The compiler says so where it matters.
- `==`, `!=` and `in` mean the same there as everywhere: `ann` is not `Ann`, and only in an `Email` capitals do not matter. The rest goes by the rules of that database, and to those, `Ann`, `ann` and often `änn` are the same: `<`, `order`, `contains`, `unique`, and what `db.group` puts together. So does the `==` in `.name > last or .name == last and .id > id`, which goes on after a row in the order of `.name`.
- A link leads to a row only if it is written like the id of that row. Saving it in other letters ends in 400.
- No index there has `none` at the end. To sort many rows by a column that can be `none`, leave those out: `where .seen != none order .seen desc`. And an index has to have all that a query is sorted by, except for `.id` at the end: `index .name` helps with `order .name, .id` and with `order .name desc, .id desc`.
- One query takes at most 65,535 values, and each text in a list counts twice. With more, the request ends in 400.
- A `datetime` says nothing about its time zone, and counts as UTC.
- A `float` there keeps about 7 digits, and a `Float` has more. So `.score == 0.1` finds no row in such a column, not even one that shows `0.1`. Compare with `>=` and `<=`, or make the column a `double`.
- A day of zeros, `0000-00-00`, is `none`. So there, a `Time?` or a `Date?` also fits a column that is never empty, but then nothing can save `none` in it.

## Who may do what

The table says it, once, and then no page can forget it. `owned by owner` names the column with the person that a row belongs to. The owner may do everything with it. Others may do nothing, unless a line in the table lets them:

```
table Paper owned by owner {
  owner: Id<User> cascade
  title: Text max 120
  text: Text max 10_000
  public: Bool = false
  read by everyone where .public                          // also who has no account
  read by Share.person                                    // who is in Share for this paper
  change .title, .text by Share.person where .can_edit    // .can_edit is a column of Share
}
table Share owned by paper {                              // whoever has the paper has its shares
  paper: Id<Paper> cascade
  person: Id<User> cascade
  can_edit: Bool = false
  unique .paper, .person
  read, delete by .person                                 // the person in that column
}
table Remark owned by author {
  paper: Id<Paper> cascade
  author: Id<User> cascade
  body: Text max 500
  read by .paper                                          // whoever may read the paper
  delete by .paper                                        // whoever may change the paper
}
```

Every query on such a table says for whom it is, right after the name of the table:

```
db.all(Paper for user order .id desc limit 100)                    // all that this person may read
db.all(Paper where .owner == user.id order .id desc limit 100)     // only their own
db.all(Paper for everyone order .id desc limit 50)                 // what anyone may read, also without an account
db.one(Paper for user where .id == id)?                            // 404 if they may not read it
db.one(Paper for user to change where .id == id)?                  // 404 if they may not change it, for the page with the form. Also `to delete`
db.update(Paper for user where .id == id set .text = form.text)    // 0 if they may not
db.delete(Remark for user where .id == id)                         // 0 if they may not
db.insert(Paper { owner: user.id, title: form.title, text: "" })   // a new one of their own
let s = db.insert(Share for user { paper: id, person: friend.id }) // ends in 404 if they may not
```

- A line has `read`, `change .a, .b`, `add` or `delete`, or several of them, like `read, add, delete by .paper`. After `by` comes who: `everyone`, `signed_in` for everyone with an account, `User where .admin` for some of the accounts, a column, or a column of a table that lists people. Whoever may change or delete a row may read it too.
- A column after `by` or `owned by` has a person, or a row of another table that says who may do what. In `by .paper`, `read` is for whoever may read that paper, and `change`, `add` and `delete` for whoever may change something in it. When people may only read or change some columns there, or everyone may change something like `.likes`, say what it takes: `read by .paper to read .title`, `add by .paper to change .text`, or just `to read` for all of it.
- `by Share.person` is whoever has a row in `Share` for the same thing. The compiler finds out how the two belong together: here by `Share.paper`, and for a table that has a `paper` itself, by both of those. The list has to be `owned by` the column with the thing that it is for. Otherwise people could let themselves in.
- **Nobody can let others do more than they may do themselves.** Whoever adds a row to `Share`, or changes one, decides what the person in it may do. So a line there has to keep out what the people that it is about may not do: `add by .paper to read where not .can_edit` for whoever may read the paper, and `add, change .can_edit by Share.person where .can_edit` for whoever may change it. People who add themselves choose nothing either: not `add by .person`, but `add by .person where not .can_edit`. With `change .accepted by .person where not .accepted`, someone accepts an invitation, and then no line may let them invite themselves. Whoever leaves a list and joins again has a new row, with nothing in it that others decided. So with a `.banned` in there, write `delete by .person where not .banned`, and `unique .paper, .person`. The same goes for accounts: with `change .is_staff by User where .is_admin`, what staff may do has to be open to admins too, like `read by User where .is_staff or .is_admin`.
- **Whoever may change a column that a line goes by can move the row.** With `read, change .title, .project by .project` and `read .title by .helper`, a line `change .project by .helper` lets a helper move the task to a project of their own, and then read and change all of it. The compiler does not refuse that, because sometimes it is meant. `explain` says `So they can change who may do what`. Give only those people such a column who may read the whole row anyway.
- `where` compares columns with fixed values: `where .role == Role.Editor and .until > time.now()`. After `by Share.person` these are columns of `Share`, in the row of whoever asks. Otherwise they are columns of the table itself: for `add` in the new row, and for `change` in the row as it was before.
- **A line says what it means where a column is empty.** `not (.until < time.now())`, `.state != State.Hidden` and `.a == .b` are also true when there is nothing in there, and that would open rows nobody thought of. So with a column that can be `none`, write `.until == none or not (.until < time.now())` if those are meant, or `.until != none and ...` if not. `.until > time.now()` and `.state == State.Open` are never true for `none`, so they need nothing. In a line with a dozen conditions or more, they can need it too. After `by User where`, a `<` or `>` with such a column takes a value for nothing first: `(.level ?? 0) > 2`.
- **What a route asks for is a right too.** With `change .role by Member.person where .role == Role.Admin or .role == Role.Owner`, an admin can make someone an owner, also themselves. When no line makes a difference between the two, but a route does, with `if member.role != Role.Owner { return forbidden() }`, `explain` says `people can give that who may not have it themselves` at that route. Then let only owners change it, or let the route that changes a role refuse what that person may not give.
- **Whoever adds a row may also add what hangs on it, in the same request.** That is how the first place in a list comes about. It goes for every list of that new row, also where someone else owns what the row itself hangs on. So a route that adds a topic to the forum of someone else should only add helpers to it if whoever starts a topic may choose those.
- **A value that is taken shows that it exists.** Whoever may add or change a `unique` column finds out with each try whether some row has that value, also when they may not read the column. In the same way, a step of an enum that is refused with 409 says something about where the row was. `explain` says it for `unique` columns, for `unique` over more than one column, and for an `id` that is a `Text`, also in a table without lines, where people only add rows of their own. Use a value that nobody can guess, or let them read it.
- `for` takes the name from `signed_in(user)` or `public(visitor)`, a parameter like `who: SignedIn?`, or `everyone`. A visitor without an account may do what `everyone` may do.
- A row that someone adds with `for user` has to be theirs, by `owner: user.id` or because they own what it hangs on, or a line with `add` has to let them. And they have to be able to read what it hangs on: nobody adds a remark to a paper that they cannot see. `add by .author` lets everyone add what has them in `author`.
- A table without an owner needs a line with `add`, like `add by .sender` for a message that has a `sender` and a `to`. Only something without people in it that belongs to nothing else can be added without one, like a new team.
- A group has no owner, but lines. Whoever starts it gets the first place in its list:

```
table Team {
  name: Text max 80
  read by Member.person
  change .name by Member.person where .admin
}
table Member owned by team {
  team: Id<Team> cascade
  person: Id<User> cascade
  admin: Bool = false
  unique .team, .person
  read by Member.person
  add, delete by Member.person where .admin
}
route POST "/teams" access signed_in(user) form { name: Text min 1 max 80 } uses db.write {
  let team = db.insert(Team { name: form.name })
  db.insert(Member { team: team.id, person: user.id, admin: true })?
  return redirect("/teams")
}
```

- `any_owner` in the place of `for user` asks nothing. It is for what the app does itself, like `db.update(Paper any_owner where .id == id set .views = .views + 1)`. Then the route has to look who may do it. It also asks nothing about the rows that such a query gets to with a dot. People review every `any_owner`, so do not write it where a line in the table can say the same.
- A table says whose its rows are when it has an `Id<User>`, or points to a table that says it: remarks on a paper are `owned by paper`, or have a line like `read by .paper`. `owned by nobody` leaves it to each route who may see its rows, and people review that too.
- A table without any of that is open to every route. That is right for the products of a shop, and wrong for people who fill in a form without an account, or for a copy of something private. `explain` lists under `ANYONE CAN SEE` which columns pages show without an account, and under `EVERY ACCOUNT CAN SEE` what everyone who signs up gets out of such tables.

Lines can also be about some columns, some accounts, or whoever has a secret link:

```
enum Role { Reader, Editor }
table User {
  email: Email unique
  password: Password
  name: Text max 80
  role: Role = Role.Reader
  read .name by signed_in                                 // of everyone, but only this
}
table Event owned by host {
  host: Id<User> cascade
  title: Text max 120
  budget: Decimal<2> max 1_000_000 = 0
  code: Text max 40 unique
  read .title, .host by signed_in                         // not the budget
  read, delete by User where .role == Role.Editor         // accounts like that, and all of it
  read .title by .code                                    // whoever knows what is in there
}
table Guest owned by event {
  event: Id<Event> cascade
  name: Text max 80
  read by .event to read .title
}
type Listed { id: Id<Event>, title: Text, host: Text? }

route GET "/events" access signed_in(user) uses db.read {
  let events = db.all(Event for user into Listed { id: .id, title: .title, host: .host.name } order .id desc limit 50)
  return page("Events", <ul>{for e in events { <li>{e.title}, by {e.host ?? "someone"}</li> }}</ul>)
}
route POST "/events" access signed_in(user) form { title: Text max 120 } uses db.write, random {
  let e = db.insert(Event { host: user.id, title: form.title, code: random.token() })?
  return page("Made", <a href="/come?code={e.code}">Send this link to your guests</a>)
}
route GET "/come" access public query { code: Text max 40 } uses db.read {
  let e = db.one(Event with query.code into Listed { id: .id, title: .title, host: none } where .code == query.code)?
  let guests = db.all(Guest with query.code where .event == e.id order .id limit 100)
  return page(e.title, <main><h1>{e.title}</h1><ul>{for g in guests { <li>{g.name}</li> }}</ul></main>)
}
```

- **Some columns:** once a line has columns after `read`, nobody but the owner reads more of a row than the lines say, also not who may change or delete it. Then a query has to load just those, with `into`. Only `id` is always free. Without `into`, a query asks for the whole row, and finds the rows of which someone may read everything.
- **Some accounts:** `by User where` compares columns of `User` with fixed values. Whoever can set such a column in their own account gives themselves that right. So a route that puts there just what they sent, like `.role = form.role`, is refused, also when only a route goes by it, with `when user.role == Role.Admin` or `if not user.admin { return forbidden() }`. What they sent is a field of a form, a part of the path, a header or a cookie, also when it is only compared with something that is written there, like `.admin = form.years > 3`. A number is different: `.level = form.level` is only refused when a line of a table goes by `.level`, and not when only a route does, like `when user.level > 2`, because an age or a score is often what people say themselves. If people may choose it, write down which ones they may, as the error says. For `.confirmed`, a right that people get by themselves is what you want. Look at what `explain` says there: with a route that gives it to everyone, it is a right `which anyone can get with POST /...`.
- **A secret link:** in `by .code`, the column has a text that nobody can guess. So a program only ever fills it with `random.token()`, or with `none` to end the link, and it is `unique`. Whoever may read that column has what it opens, so other lines name the columns without it. The one who asks brings it along: `Event with query.code` without an account, `Event for user with query.code` for what either of the two lets them do. It also opens what goes by that row, like the guests here. For a link that people can also write with, take a second code: `change .title by .edit_code`. In a table of another program, that one can fill it. Then you have to know that it makes them by chance: a name or a number there would let anybody in. A code with fewer than 16 characters never opens anything.
- **Accounts:** a line in `User` is about the accounts of others, for `User for user`. Everyone works with their own by `.id == user.id`, without `for`. `User any_owner` looks up anyone, for what the app does itself. `db.insert(User { ... })` needs neither.
- **Ids that a visitor sends:** a row can only point to what someone may see. Where a column gets an id from a form or an address, like `folder: form.folder`, and `Folder` says who may see its rows, the compiler asks for `for user` in that insert or update. Then it only happens when they may read something of that folder. Where a line goes by that column, like `change .text, .folder by .folder`, moving a row takes the same right in the new folder.

## Database

Columns are written with a leading dot, everything else is an ordinary value:

```
db.one(Post for everyone where .slug == slug)                     // Post?
db.all(Post for user where not (.body contains "x")
       order .created desc, .id limit 50 offset 100)              // [Post]
db.count(Post for user where .status == Status.Open)              // Int
db.insert(Post { author: user.id, slug: s, body: b })             // Post, or Post? if the table has anything unique
db.update(Post for user where .id == id set .body = b, .edits = .edits + 1)  // Int, rows changed
db.delete(Post for user where .id == id)                          // Int, rows deleted
```

- In `where`: comparisons, `and or not`, `.col contains text`, `.col in list`, `value in .tags`, `.col == none`. An optional value that is `none` finds the rows where the column is empty, so take a code or key out first: `.code == query.code?`. With a column that is never empty, the compiler asks for that. When a field of a search can stay empty, every row has to fit then: `(term == "" or .title contains term)`, and for a choice `.kind in kinds`, after `let kinds = if let k = query.kind { [k] } else { Kind.all() }`. In a query, `contains` ignores upper and lower case. Queries cannot look inside JSON: give what you search or sort by a column of its own.
- The only functions on a column are `.created.date()` (the day in UTC), `.created.date_in(zone)`, `.price.round(2)`, also as `(.price * 1.055).round(2)`, and for lists `.tags.has_any(list)` and `.tags.has_all(list)`.
- `limit` is required on `db.all`, and never gives more than 10_000 rows. `where` is required on one, update and delete.
- For pages, use `offset`. The database reads all rows that it passes over, so if that is not a fixed number, say how far it goes, at most `100_000`: `limit 50 offset (query.page - 1) * 50 max 5_000`. After that, the list is empty. In a longer list, go on after the last row that someone has seen: `where .id < query.before order .id desc limit 50`.
- In a query, `/` and `%` are optional too: `set .each = .cents / .amount ?? 0`. There is no `%` for a Float there.
- To find a day in a Time column, compare with its start: `.created >= d.start() and .created < d.plus_days(1).start()`. No index helps with `.created.date() == d`, so the compiler only takes that when something else finds the rows. For a zone, the start is `d.at(time_of_day("00:00"), zone)`.
- **What a row points to** is a dot away: `.author.name`, and `.post.author.name`. That works everywhere in a query: `where .author.name == name`, `order .folder.title, .id`, `sum(.shop.price)`, `set .title = .folder.title`, and in what `into` fills in:

```
type Line { id: Id<Post>, body: Text, author: Text }

let lines = db.all(Post for user into Line { id: .id, body: .body, author: .author.name }
                   where .status == Status.Open order .created desc limit 50)    // [Line]
```

  A field needs a `?` where there can be nothing: when the link is optional, and when someone may see the row, but not that of what it points to. Then the value is `none`, and the row is still there. `into` works with `db.one` too. One query gets to 16 rows of other tables at most. For what points to a row, use a second query: `where .post in [p.id for p in posts]`.
- A query only loads the columns that the route does something with. So do not leave any out to make it faster.
- An `or` over columns of different tables reads all of the rows, because no index knows both. The compiler says so. First load the ids of what fits there, and look for those: `.title == t or .folder in ids`.
- Reading inside a loop is refused. Load everything first, then loop. Writing in a loop is allowed, but slow: keep it short.
- An insert into a table with a `unique` column or line gives `none` if the value or combination is taken: `if let p = db.insert(...) { ... }`. An update that hits a taken value is undone and answered with 409; there is no need to look first.
- A value outside the `min` or `max` of its column is not saved, and answered with 400, also when it is one too many for a stored list. Give the form the same limits, so that the message says what is wrong.
- Setting a `Password` with `db.update` signs that person out everywhere. To keep them signed in, call `auth.login` afterwards.
- Everything a non-GET route does is one transaction. It is undone if the route crashes or answers with an error.
- **Two people at once:** do not load a value, change it and save it, because what someone else saved in between gets lost. The compiler refuses that where it sees it. Let the update itself do it:

```
db.update(Post for user where .id == id set .edits = .edits + 1)
db.update(Post for user where .id == id set .tags = .tags.concat([tag]))                   // adds to a list
db.update(Post for user where .id == id set .tags = .tags.without(tag))                    // takes out every value like this
db.update(Post for user where .id == id set .address.city = city, .address.note = none)    // fields inside a stored `type`
```

  The other fields stay as they are. Where the record around a field is `none`, nothing changes. In a list of records, one record cannot be reached like this.
- When a new value needs more than that, load the row with `lock`, the last word in the query: `let p = db.one(Post for user to change where .id == id lock)?`. Then calculate and save. Until this request is done, others wait before they change or lock that row. It works on `db.one` and `db.all`, and needs `uses db.read, db.write`. Use it in every route that calculates this value. The compiler asks for it where a row is saved with something that was worked out from what it had, also when functions lie in between, and when it is only the next state: `if task.state == State.Open { State.Busy } else { State.Done }`. When a route locks several rows, load them with one `db.all` that has an `order`. Two requests that wait for each other's rows cannot both go on, and one of them is answered with 409.
- Looking first and then saving has the same problem: two people can both see that there is one place left, and both take it. So load the row that they share with `lock` before you look: `let course = db.one(Course where .id == id lock)?`, then `if db.count(Booking where .course == id) >= course.places { return bad_request("Full.") }`, and then `db.insert(...)`. What was loaded before the lock can be old by then, so look again at the row that has it. The same goes for spending what is left, and for a new number, like `db.max(Invoice .number)` plus 1. An update can also ask for it itself: `db.update(Course where .id == id and .taken < .places set .taken = .taken + 1)` gives 0 when it is full. Where there can only be one, `unique` in the table is enough. The compiler asks for one of these.
- **Lock the row that everyone needs who looks at the same:** the course whose bookings you count, or the account of whoever asks when you add up what is theirs, `db.one(User where .id == user.id lock)?`. A lock on anything else keeps nobody out, like one on a gift that the same form also names, or on their own account when you count what all have. Neither does one that only one way through an `if` takes, or one on a row that is not there. So write `?` after a query that also looks at something else than the id, like `where .id == id and .open lock)?`. The compiler refuses the others. What a route has locked is free again when a job runs that it started, so there the job locks the row and looks again.
- What may only happen once has the same problem too, like a code that is worth something, an order for all that is in the cart, or a like that is counted: two requests both see that it is not `.used`, and both go on. Load it with `lock` before you look. Or let the change say whether this was the first one: `if db.update(Gift where .id == gift.id and not .used set .used = true) == 0 { return bad_request("Used already.") }`, `if db.delete(Gift where .id == gift.id) == 0 { return not_found() }`, or, for what each person may do once, `db.insert(Like { who: user.id, post: id })?` in a table with `unique .who, .post`. The error undoes what this request has saved before. The way on has to end whenever it gives 0, so `== 0 and form.sure` is not enough. The compiler asks for one of these as well.
- While someone has a form open, nothing can be locked. Give the table `version: Int = 1`, send that along in the form, and count it up: `db.update(Page where .id == id and .version == form.version set .text = form.text, .version = .version + 1)` gives 0 if someone else was faster. A `Bool` or an enum cannot do that, because it can be the same again.

### Which choice may follow which

```
enum Stage { Draft then Sent, Sent then Paid or Draft, Paid }
enum Size in any order { Small, Large }
table Bill owned by owner { owner: Id<User> cascade, title: Text max 99, stage: Stage = Stage.Draft, size: Size = Size.Small }

route POST "/bills/{id: Id<Bill>}/paid" access signed_in(user) uses db.write {
  if db.update(Bill for user where .id == id set .stage = Stage.Paid) == 0 { return not_found() }
  return redirect("/bills")
}
```

- As soon as a `db.update` changes a column with an enum in it, that enum has to say which choice may follow which. A choice without `then` is an end. Where people may go from each to every other one, like for a size or a color, write `in any order`. Ask yourself first what goes wrong when something that is paid becomes a draft again, or goes out twice.
- `set .stage = Stage.Paid` is always a step: a row that is not in a choice which leads there ends the request with 409, and nothing is saved. That goes for a bill that is paid already too, unless you write `Paid then Paid`. So when two people press that button, only one of them pays. To answer that yourself, put the choice into the `where`, like `and .stage == Stage.Sent`. Then the update gives 0.
- With a value that is only known later, like `form.stage`, a row may also keep the choice that it has. So when two people press the same button, the update gives 1 for both. If a mail or a job goes with that, add `and .stage != form.stage`. Then it gives 0 for the second one.
- A new row starts with the default, or with a choice that is written in the insert. In an optional column, that also goes for the first choice after `none`, and nothing goes back to `none`.
- `bill.stage.next()` is the list of all choices that may follow, for the buttons of a page: `{for s in bill.stage.next() { <button name="stage" value={s}>{s}</button> }}`.
- A column that only notes something, like what was there before, says so: `before: Stage? in any order`. Then nothing of this counts for it. `set .before = .stage, .stage = form.stage` notes what was there until now.
- Nothing looks at the choices inside of a `type` that a column keeps. So give a status a column of its own. Where an update changes a choice in there, it says `in any order` too, for the whole enum or only in the `type`.

### Searching, and one condition for several queries

```
route GET "/search" access signed_in(user) query { q: Text? max 100, page: Int? min 1 max 500 } uses db.read {
  let words = [w for w in (query.q ?? "").split(" ") if w != ""]
  let found = Paper for user where all(.title contains w or .text contains w for w in words)
  let papers = db.all(found order .id desc limit 20 offset ((query.page ?? 1) - 1) * 20 max 10_000)
  return page("{db.count(found)} papers", <main><ul>{for p in papers { <li>{p.title}</li> }}</ul></main>)
}
```

- `all(... for w in words)` finds the rows where this is true for every word, and `any(...)` those where it is for one at least. So without words, `all` finds every row. It can end with an `if`: `for w in words if w.len() > 1`.
- In a query, this goes through a list of plain values, or through a column that is a list: `any(t contains part for t in .tags)`. Nothing can be done with a value there but comparing it, so make the list ready before the query.
- `let found = Paper for user where ...` loads nothing. It is a name for these rows, and every query that uses it has all of this in it: `db.all(found order .id desc limit 20)`, `db.count(found)`, `db.sum(found .price)`, `db.group(found into ...)`, `db.one(found)`, `db.update(found set ...)` and `db.delete(found)`. A query can ask for more: `db.count(found where .public)`, and so can another name: `let open = found where .public`. So the rows on a page, how many there are and what they add up to always go by the same condition.
- Search in the database, and not in a list with all rows. That works until there are more rows than fit in it.

### Totals

```
db.sum(Sale for user .cents where .shop == id)              // the type of the column, 0 if there are no rows
db.sum(Sale for user .cents * .amount where .shop == id)    // columns can be calculated with
db.avg(Sale for user .cents where .shop == id)              // Float?, none if there are no rows
db.min(Sale for user .day)   db.max(Sale for user .day)     // none if there are no rows
```

For totals per something, or several at once, declare a `type` and fill it with `db.group`:

```
type PerDay { day: Date, n: Int, cents: Int }

db.group(Sale for user into PerDay { day: .created.date(), n: count(), cents: sum(.cents) }
         where .shop == id order .day desc limit 31)                      // [PerDay]
```

- Each field is a column to group by (`.status`, `.created.date()`, or `.created.date_in(zone)`), or a total: `count()`, `sum(.x)`, `avg(.x)`, `min(.x)`, `max(.x)`. `order` uses the field names of the type.
- Without a column to group by there is exactly one row, and no `limit` is needed. Then `avg`, `min` and `max` can be `none`, so declare those fields optional.
- Do not load rows only to count or add them up.

## Routes

```
route POST "/posts/{id: Id<Post>}/edit"
  access signed_in(user) when user.admin
  form { body: Text max 10_000, pin: Bool, tag: Text? max 20 }
  uses db.write
{ ... }
```

- When routes take the same fields, declare them once as a `type`, and write its name instead: `form PostInput`, and also `query` and `body`. Then `form` is a `PostInput`, so a function can check it. A table does not work there, because people could fill in every column.

```
type PostInput { title: Text min 1 max 200, body: Text max 10_000 }
fn problem(p: PostInput) -> Text? { return if p.title.lower() contains "spam" { "No spam." } else { none } }
route POST "/posts" access signed_in(user) form PostInput uses db.write { ... }
route POST "/posts/{id: Id<Post>}/edit" access signed_in(user) form PostInput uses db.write { ... }
```

- For a day, use a `Date` field and `<input type="date" name="due"/>`. For a time, `TimeOfDay` and `type="time"`. For money, `Decimal<2>` and `type="number" step="0.01"`.
- For several choices, use a list: `colors: [Color] max 3`, or `tags: [Text max 20] min 1 max 5`. It takes every input with that name, like `{for c in Color.all() { <label><input type="checkbox" name="colors" value={c} checked={c in chosen}/> {c}</label> }}` or a `<select name="colors" multiple>`. Empty ones are left out, and nothing chosen gives an empty list.
- Text of several lines comes from `<textarea name="body">{post.body}</textarea>`. A page shows its line breaks where the style says `white-space: pre-wrap`.
- Path parameters are `Id<Table>`, `Int` or `Text`, and fill a whole segment, which is never empty. An Id or an Int only fits a number, written in the usual way (`7` or `-7`, but not `+7` or `007`), and an Int only one within its limits, which it needs: `"/weeks/{n: Int min 1 max 53}"`. What nobody else may see, like a token, does not go in a path, but in `query` or `form`: paths are written to the log when a request fails. A last one of type `[Text]` takes all the rest of the path, at least one segment: `route GET "/docs/{path: [Text]}"`. A link to it can have a list too: `href="/docs/{path}"`. When several routes fit, fixed text wins from a parameter, and a parameter from the rest.
- **Against programs that fill in forms:** `route POST "/join" access public work form { ... }`. The computer of whoever sends it then has to work for about half a second, once for every time, which the script of a `live` form does by itself. It keeps out programs that run no scripts, and slows down the others. It asks nothing of people, and needs no other service. Every form for that route has to be `live`, and other programs cannot send to it.
- **How often:** `route POST "/join" access public limit 5 per hour form { ... }`, with `minute`, `hour` or `day`. Whoever asks more often gets status 429. With `signed_in` that counts for each account, and otherwise for each visitor, by their address, also with `public(visitor)`: a school or an office can share one, so do not make it too small. A script can get twice as many, because what pages of other sites load is counted apart. Every request counts, also one that is refused after that, and one that a page with `live` makes by itself. Each server counts for itself, and starts from nothing when it starts. Signing in and mail have a limit already.
- `access` is required: `public`, `public(visitor)`, `signed_in(user)`, `signed_in(user) when condition`, or `signed_by(...)`, see What other services send.
- With `public(visitor)` anyone may come in, and `visitor` is `SignedIn?`. Use `if let user = visitor { ... }` for things like a menu or owner controls.
- Input is one of `query { }` (GET), `form { }` or `body { }` (JSON). Read it as `query.x`, `form.x`, `body.x`. Text needs a `max`, and a number both a `min` and a `max`. Otherwise someone orders -5 pieces, or so many that nothing can add them up. Bad input is answered with 400 before your code runs. An unchecked checkbox is `false`. A Bool also takes `true`, `yes`, `1`, `false`, `no` and `0`. An optional field that is missing or empty (`?q=`, `<option value="">`) is `none`, and so is an `Upload?` when no file was chosen. **Every field has to be used.** One that nothing looks at is refused, because whoever fills it in thinks that it does something.
- JSON can be nested: `type Line { sku: Text max 20, count: Int min 1 max 99 }` and `body { lines: [Line] min 1 max 50 }`. Every number, Text and list in it needs its limits. A field that is not optional must be there, with the right kind of value. Fields that are not declared are ignored.
- In JSON, an Id is a number, a Time is a number (whole seconds since 1970, only the key of a lookup table keeps its fraction), and a Decimal is sent as text (`"19.99"`), because many programs read numbers as Float. What comes in can have an Id and a Decimal as a number or as text. Dates, choices and languages look as they do everywhere.
- GET routes cannot use `db.write`, `auth`, `cookies`, `http.write`, `mail` or `jobs`, because browsers and mail programs open links by themselves. Use a POST route and a form. A form needs no secret token, because the server refuses what other sites make a browser send. Other programs can post to the same routes.
- Every way through a route ends in a reply:

| Reply | |
| --- | --- |
| `page(title, html)` | A web page. It can have a third value, see Pages for search engines |
| `json(value)` | Not for rows that contain a `Password`. Build a `type` with the fields to send |
| `plain_text(text)` | For `/robots.txt` and such |
| `xml(<urlset>...</urlset>)` | See XML |
| `redirect("/posts/{id}")` | To a page of this site, such as after a form |
| `moved("/new/{id}")` | The same, for a page that has another address from now on. Can also be a whole address, `https://...` |
| `redirect_outside("https://pay.example.com/{id}")` | To another site. The part before the first single `/` is written in place, or it is a `Url`. With a `Url` that a visitor gave, your site sends people anywhere, so only do that if it is the point |
| `file(photo.file)` | A file that a column keeps, see Files from visitors |
| `not_found()` `forbidden()` `bad_request(text)` | 404, 403 and 400 |
| `with_status(201, json(post))` | Any of these with another status, except the redirects. 204 sends no content. For an error, the status has to be 400 or more |

- An error is a status with a short message: 400 for bad input, 401 signed out, 403 not allowed, 404 not found, 409 taken, 500 for a mistake in the program. Browsers get a page. Programs that do not ask for `text/html` get JSON: `{"error":"Not found.","status":404}`.
- To give that page the look of your site, write this function. It is used by itself for every error, so do not call it. Only 503, when the server is too busy, always gets a short page. It cannot have `uses`, and does not know who is signed in.

```
fn error_page(status: Int, message: Text) -> Reply {
  return page("Error {status}", <main><h1>{message}</h1><a href="/tasks">Back to your tasks</a></main>)
}
```

## HTML

Written in place, like JSX. `<>...</>` groups elements.

```
<ul class="list {extra}">
  {for p in posts { <li><a href="/posts/{p.id}">{p.title}</a></li> }}
  {if posts.is_empty() { <li>None yet</li> } else { <li>That is all</li> }}
  {if let n = note { <li>{n}</li> }}
  {for p in posts { if p.pinned { <li>{p.title}</li> } else { "-" } }}
</ul>
```

- Directly inside a block, another `for`, `if` or value takes no braces of its own, like in the last line. To put a value next to something else there, group them: `<>{n} <b>x</b></>`.

- `{value}` takes Text, numbers, an Id, Date, TimeOfDay, Zone, Language, an enum or Html. It is always escaped.
- A true or false attribute: `checked={is_on}`, or just `required`. Others, like `aria-hidden={is_on}`, get the text `true` or `false`. Close empty elements: `<br/>`, `<input name="q"/>`.
- An attribute, and a part of an address, need a value. For one that can be missing, say what to write then: `value={note ?? ""}` for a Text, and `value={if let d = due { "{d}" } else { "" }}` for others. Only directly in a page, an `if` needs no `else`.
- Addresses start with a fixed path, and the route or file must exist: `href="/posts/{p.id}"`. Outside links are written in full, or come from `url.parse`: `if let u = url.parse(text) { <a href={u}>link</a> }`.
- Every `{value}` inside an address is encoded for you, also after `?`: `href="/?q={search}&page={n}"` is right for any text. A list is repeated: `href="/items?tag={tags}"` becomes `/items?tag=a&tag=b`, and an empty one is read as empty. Only names in that route's `query` can be used, and the required ones must be there. Do not encode or replace anything yourself. In a path, a value that is empty, `.` or `..` becomes `%00`, which is never found, so no value can lead to another page or site than the one you wrote. The address must be written where it is used: a `Text` variable or parameter cannot be an `href`, `action` or `redirect`. A `Url` can be an `href`, `src` or `cite`. To share form fields between pages, put the inputs in a function and write each `<form>` in place.
- A form's inputs must match the fields of the route it submits to, and only a list takes more than one value. A `<button name="to" value={x}>` counts as one too. Inputs that a function makes are not checked, so look at those yourself. A `Secret` needs `type="password"`, and an `Image` or `Upload` `type="file"`. Browsers do not send an input that is `disabled`, so use `readonly`. In a form without `method="post"` they drop what comes after `?` in the `action`, so use a hidden input.
- **People who cannot see the page** have it read to them, and that needs words. So every field has a label, `<label>Title <input name="title"/></label>`, or `<label for="t">Title</label>` and the `id="t"` on the field. A label is only for the first field in it. Where there is no room for one, use `aria-label="Search"`. A `placeholder` is not enough. Every button and link has text in it, or an `aria-label`. Every `<img>` has an `alt` that says what it shows, and `alt=""` if it is only there for its looks.
- Pictures in sizes: `<img src="/small.jpg" srcset="/small.jpg 480w, /large.jpg 1200w" sizes="100vw" alt="A tree"/>`. Video and sound: `<video controls src="/intro.mp4" poster="/intro.jpg"></video>` and `<audio controls src="/song.mp3"></audio>`, with `<source src="..." type="..."/>` and `<track src="..." kind="captions" srclang="en"/>` inside if needed.
- **Suggestions while someone types**: `<input name="city" list="cities"/>`, and on the same page `<datalist id="cities">{for c in cities { <option value={c}/> }}</datalist>`. They can type something else too, so check it in the route. For a long list, put `live` on the form and on the `datalist`, and load only what fits what they have typed so far.
- **Small drawings**, like icons: `<svg viewBox="0 0 24 24" class="icon" fill="none" stroke="currentColor" stroke-width="2"><path d="M18 6 6 18"/></svg>`. `currentColor` is the color of the text around it. An `<svg>` can have `g`, `path`, `circle`, `ellipse`, `line`, `polyline`, `polygon`, `rect`, `text`, `tspan`, `title` and `desc`, with `{for ...}` and `{if ...}`. Leave out `xmlns`. To use one more often, let a function return the whole `<svg>`. For gradients and pictures in it, put the file in `public` and show it with an `<img>`.
- One without words is hidden from people who cannot see the page. So a button or link with only an icon needs an `aria-label`, and a drawing that says something needs one itself: `<svg aria-label="Sales went up" ...>`. `fill={label.color}` takes a color from a Text. What could be more than a color, like `url(...)`, gives `fill=""`, and the shape is drawn as if it had no `fill`. A `Text?` is refused there: write `fill={label.color ?? "none"}`.
- Pages have no scripts of their own. The next two parts say what there is for that. Also not available: `on...` attributes, `style` attributes, and frames of any site that is not on the list below. Put CSS in a top-level block: `style """ .list { margin: 0 } """`. It is plain CSS, so braces there mean nothing special.
- A shared layout is a function: `fn layout(title: Text, body: Html) -> Reply { return page(title, <main>{body}</main>) }`.

### Pages that change by themselves

```
route GET "/room/{id: Id<Room>}" access signed_in(user) query { q: Text? max 40 } uses db.read {
  let q = query.q ?? ""
  let all = db.all(Message for user where .room == id and .text contains q order .id desc limit 50)
  return page("Room", <main>
    <form action="/room/{id}" live><label>Search <input name="q" value={q}/></label></form>
    <ul id="messages" live>{for m in all { <li id="m{m.id}">{m.text}</li> }}</ul>
    <form method="post" action="/room/{id}/say" live><label>Message <input name="text" required/></label> <button>Send</button></form>
  </main>)
}
```

You only write the word `live`. OPlang brings the one script that this takes, and the browser runs no other.

- **`live` on an element with an `id`:** when something changes that the page reads, everyone who has it open sees the new content of that element, a moment later. What someone types, selects or has open in it stays. Every id is there once on a page, so inside a `for` it has something of the item in it. Give the items of a list an `id` too when they can move or go. Only put it on what changes, and not on the whole page.
- It is the same route that makes the new content, for the same person and with the same access rule. So nothing shows up that they could not see by loading the page again, and there is nothing else to write.
- It goes by the columns that the page reads, and by the rows where a query asks for them with `==`: in a page with `db.all(Message where .room == id ...)`, a message in another room asks nobody again. When a route changes or deletes a row and only says its `.id`, nobody knows its room, so then the pages of all rooms ask again. Writing `where .id == id and .room == room` avoids that.
- It notices what this program saves, on every server with the same database. It does not notice what another program changes in the tables, what another service would answer now, or that time goes by.
- **`live` on a form with `method="post"`:** it is sent without loading a new page. The route stays as it is. `return redirect(...)` to the page where they are empties the form and brings the `live` parts up to date, and one to another page goes there. The message of `bad_request("...")` appears in the form, and what they typed stays.
- **`live` on another form:** the `live` parts change while someone types, and the address goes along. The `action` has to be the page itself. For another page, leave out `live`. Half a word can be something that the route refuses. Then the page stays as it is until they type on. Give a field the `min`, `max` or `required` that the route has, and the browser says what it wants.
- **`sortable="tasks"`** on a list lets people drag its items, or move them with Alt and the arrow keys. It goes inside a `live` form with `method="post"`, which is sent after every move. The route takes a list with that name, in the new order: `form { tasks: [Id<Task>] max 200 }`. Each item is directly in the list, and has its own value directly in it:

```
<form method="post" action="/order" live>
  <ol id="tasks" live sortable="tasks">{for t in all { <li id="t{t.id}">{t.title}<input type="hidden" name="tasks" value={t.id}/></li> }}</ol>
</form>
```

  With several lists in the same form, items can go from one to another. The route gets ids from the browser, so check whose they are, as everywhere.
- **Without any script:** `<details><summary>More</summary>...</details>` opens and closes, and with the same `name` on several, only one is open. `<button popovertarget="menu">Menu</button> <div id="menu" popover="auto">...</div>` is a menu. `<button commandfor="sure" command="show-modal">Delete</button> <dialog id="sure">...</dialog>` asks something first, and `command="close"` closes it.
- **Where someone is:** `<button type="button" locate="We could not find out where you are.">Near me</button>` in a form fills in its inputs `lat` and `lng`, once the visitor says yes to the browser. The text is what they read when it does not work. The form needs both inputs, like `<input type="hidden" name="lat"/>`. On a form with `live` and without `method="post"`, the page changes at once.
- **Copying:** `<code id="key">{key}</code> <button type="button" copy="key" copied="Copied">Copy</button>` copies the text of what has that id, or what is in it if that is a field. `copied` is what the button says for two seconds then.
- **Times:** `<time local={r.starts}>{r.starts.date()} {r.starts.time()} UTC</time>` becomes that moment in the time zone and the language of the page where the visitor is, like `Dec 31, 2026, 3:04 PM`. `<time since={r.started}>{r.started.time()} UTC</time>` counts up by itself: `3:12`, and after an hour `1:03:12`. Take it out of a `live` part when it is over, as in `{if r.state == RunState.Working { <time since={r.started}>...</time> }}`. What you write in the element is for browsers without scripts.
- **The camera** needs no script: `<input type="file" name="photo" accept="image/*" capture="environment"/>` opens it on a phone.
- **Without a connection:** if there is a `route GET "/offline" access public`, browsers keep that page, with its styles and pictures, and show it when they cannot reach the site. It is fetched without cookies, so it is the same for everyone. Nothing else works then, and nothing that someone fills in is kept for later.
- In a browser without scripts, forms load the next page. Sorting, `locate`, `copy`, `guest` and forms to a route with `work` do not work there.
- Each open page is a connection, and every change that it hears of makes it ask for the page again, at most about four times a second. A page that is the same for everyone is then made once for all who have it open on the same server, and any other one for each of them. Keep such pages cheap: few queries, with a `limit`.

### Pages that are kept

The server keeps what is the same for everyone, and gives it to the next one who asks the same, until something changes that it came from: a column that it reads, in a row that it can have. There is no word for it, so do not look for one, and do not build your own with a table. That is so for a `GET` with `access public` that uses nothing but `db.read`. With `public(visitor)`, it is so for people who are not signed in. `oplang explain` says it for each page: `kept:  for everyone who asks the same, until something in Post changes`, or why not.

- `clock`, `random`, `request`, `log`, `secrets` and `http.read` end that, because then two people can get something different. So for a page that many people open, write the date, and not "3 minutes ago". A rule of a table that looks at the time, like `read by everyone where .until > time.now()`, ends it too.
- `limit 5 per hour` and `visits` count every request, also one that gets what is kept.
- A browser or a search engine that has the page already only hears that it is still the same (`ETag` and status 304). There is nothing to write for that either.
- A change by hand in the database, or by another program, shows up after 10 seconds at the latest. A page that reads a table of another program is never kept.

### Maps, charts, editors and scripts of others

A script that is not OPlang's runs in a cage: a frame that gets at nothing of the page, of the visitor's account, or of the site. A program says what it gets, and which sites it may reach. It also hears the name of the site that it is on, and not the address of the page.

```
type Shop { name: Text, lat: Float, lng: Float }
guest map "/_op/map.js" takes [Shop] reaches "https://tile.openstreetmap.org"

route GET "/shops" access public query { shop: Text? max 40 } uses db.read {
  let all = [Shop { name: s.name, lat: s.lat, lng: s.lng } for s in db.all(Store order .id limit 200)]
  return page("Shops", <form action="/shops" live>
    <guest is="map" class="map" title="Map of our shops" takes={all} name="shop" value={query.shop ?? ""}/>
    <p id="chosen" live>{query.shop ?? "Choose a shop"}</p>
  </form>)
}
style """ .map { width: 100%; height: 400px } """
```

- `is` and `title` are required, and `takes` if the guest takes something. It has the type that stands behind `takes`, and can hold what `json(...)` can. Also possible: `id`, `class`, `hidden`, `width`, `height`. Give it a size in a `style`.
- **What comes back** is the value of one field: `name` puts that field into the form around it, and `value` is what it has at first. In a `live` form without `method="post"`, the page changes at once. In one that posts, nothing is sent until the visitor does so. It comes from the browser, so check it in the route like everything else.
- With `live` and an `id`, or inside of a part that has them, a guest gets the new data when something changes.
- **Whatever a guest gets counts as given to whoever wrote its script.** `reaches` stops the usual ways out, but Chrome has one that no site can close (WebRTC). So never give it what the visitor may not see, and leave out what it does not need.

Three come with OPlang, and need no file:

| | `takes` | Gives back |
| --- | --- | --- |
| `"/_op/map.js"` | A list of a type with `name: Text`, `lat: Float`, `lng: Float`. The first site after `reaches` has the pictures, at `/zoom/x/y.png`. For a busy site, rent one: OpenStreetMap only allows light use | The `name` that someone clicks on |
| `"/_op/chart.js"` | A list of a type with `label: Text` and `value: Int`, `Float` or a Decimal: bars. With `line: Text` too: a line for each | The `label` that someone clicks on |
| `"/_op/editor.js"` | `Html`, which is the text so far with `.markup()` | The text, with markup |

```
guest editor "/_op/editor.js" takes Html
<form method="post" action="/posts"><guest is="editor" title="Text" takes={post.body.markup()} name="body" value={post.body}/><button>Save</button></form>
<article>{post.body.markup()}</article>
```

**On a dark page**, the chart and the editor are dark too, if its CSS says so with `color-scheme`, next to its own dark colors: `:root { color-scheme: light dark }` to go by the visitor's computer, or `.dark { color-scheme: dark }` for the part with that class, when the visitor chooses. A map is always light. Any other script is on white, so that its dark letters can be read. One that has colors for both says so where it is declared, like `guest board "/board.js" light and dark takes [Move]`, and uses `light-dark(#333, #ddd)` in its CSS. Do not set `colorScheme` in the script for that: the frame would be white until it runs.

`text.markup()` makes `Html` of a Text with `# heading` (also `##` and `###`), `**strong**`, `*other*`, `` `code` ``, `[a link](https://example.com)`, `- item`, `1. item`, `> quote`, lines of code between two lines of three backticks, and tables: a line `| Name | Price |`, then `|---|---|`, then a line like the first for each row. Nothing else can come out of it, whoever wrote the text. It also works without the editor, with a `<textarea>`.

**A script of your own, or of others**, is a file in `public`, like `guest board "/board.js" takes [Move]`. Never load the script of a service from its own site if there is a file that you can keep. In a cage there is an empty page and `op`:

```js
op.start((data, value) => { ... });   // now, and each time that they change. `value` is that of the field
op.give("x");                         // fills in the field
await op.load("/leaflet.js");         // another file of `public`, or of a site behind `reaches`
```

It has no cookies and no `localStorage`. One that does not run without those, like the ones of many services, gets an address of its own: `guest pay "/pay.js" own address takes Int reaches "https://js.example.com"`. Such a script can also open windows and send forms to those sites. The server then needs the setting `OP_GUESTS`, and SERVER.md says how. All guests with `own address` share that address, so they can get at each other. For payments, the page of the service itself is better: `redirect_outside(...)`.

**Something that another site shows** needs no script: `<iframe src="https://www.youtube-nocookie.com/embed/{film.code}" title="How to fold it" width="560" height="315"/>`. The address begins with one of these, and that site then sees who looks: `https://www.youtube-nocookie.com/embed/`, `https://player.vimeo.com/video/`, `https://www.google.com/maps/embed` (from "Share", "Embed a map", which needs no key), `https://www.openstreetmap.org/export/embed.html` and `https://open.spotify.com/embed/`.

### Counting visits

```
table Opened { day: Date, page: Text max 200, site: Text max 100, device: Text max 10, count: Int, unique .day, .page, .site, .device }
visits Opened keep 90 days
```

The table needs exactly these columns, under a name that you choose. The server adds to it once a minute: `page` is the path of the route, like `/posts/{id}`, `site` is the name of the site with the link that led there or `""`, and `device` is `phone`, `tablet` or `computer`. The days are in UTC. It sets no cookie, and keeps nothing about who it was, so it cannot say how many different people came. Programs that say what they are do not count. Read it with ordinary queries, in a route that not everyone can open. Google Analytics is not possible.

### Pages for search engines

```
return page(post.title, <article>...</article>, PageInfo {
  description: post.summary,                  // under a search result, and next to a shared link
  image: url.to("/photos/{post.photo}.jpg"),  // next to a shared link
  language: language("nl"),                   // of this page. Without it, `en`
  address: url.to("/posts/{post.slug}"),      // the main one, if the page has several
  feed: url.to("/feed.xml"),                  // RSS
  hidden: post.draft                          // `true` keeps search engines away (`noindex`)
})
```

Leave out what you do not need. For values that every page shares, make the `PageInfo` in your layout function.

### XML

Inside `xml(...)`, in a function that returns `Xml` and after `let x: Xml =`, elements are XML. Every name is fine, also `<media:title>`, and every element is closed. There is one element around everything. Values are escaped, and `Html` in there becomes text. Feeds want that for the text of an item, because their readers take it for HTML. It has to come from a function that returns `Html`: an element written inside `xml(...)` is XML, also between braces.

```
type Listed { slug: Text }
route GET "/sitemap.xml" access public uses db.read {
  let posts = db.group(Post for everyone into Listed { slug: .slug } order .slug limit 10_000)
  return xml(<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">
    {for p in posts { <url><loc>{url.to("/posts/{p.slug}").full()}</loc></url> }}
  </urlset>)
}
```

For the times, RSS wants `.rfc2822()`, and sitemaps and Atom want `.iso()`.

## Files for everyone

Everything in the folder `public` becomes part of the program, and anyone can open it: `public/img/logo.png` is at `/img/logo.png`.

- Use it like any address: `<img src="/img/logo.png" alt="Logo"/>`, `href="/manual.pdf"`, `url.to("/img/logo.png")`, or `url("/img/back.jpg")` in a style. The compiler checks that the file exists. Browsers keep it until it changes.
- An address can have a value in it, like `src="/flags/{country.code}.svg"`, as long as some file fits. A file wins from a route with a parameter.
- `favicon.svg`, `favicon.png` or `favicon.ico`, directly in `public`, is the icon of every page.
- A `.css` file in there is not part of any page, and no page can link to one: styles go in a `style` block.
- Nothing in there is secret, so never put a key in one of these files.
- Names have letters without accents, digits, `-`, `_` and `.`, and no spaces. Files and folders that start with a dot are left out, except a folder `.well-known`. All files together can be 100 MB.
- Pictures, video and sound can also have an `https://` address. Styles and fonts cannot, so put a font in `public`: `@font-face { font-family: "Inter"; src: url("/inter.woff2") }`.

## Files from visitors

```
table Photo owned by owner { owner: Id<User> cascade title: Text max 80 file: File }
route GET "/photos/new" access signed_in(user) {
  return page("New photo", <form method="post" action="/photos">
    <label>Title <input name="title"/></label>
    <label>Picture <input name="picture" type="file" accept="image/*"/></label>
    <button>Send</button>
  </form>)
}
route POST "/photos" access signed_in(user) form { title: Text max 80, picture: Image max 5_000_000 } uses db.write {
  let p = db.insert(Photo { owner: user.id, title: form.title, file: form.picture })
  return redirect("/photos/{p.id}")
}
route GET "/photos/{id: Id<Photo>}" access signed_in(user) uses db.read {
  let p = db.one(Photo for user where .id == id)?
  return page(p.title, <main><img src="/photos/{p.id}/file" alt={p.title}/></main>)
}
route GET "/photos/{id: Id<Photo>}/file" access signed_in(user) uses db.read {
  return file(db.one(Photo for user where .id == id)?.file)
}
```

- `Image` takes a PNG, JPEG, GIF, WebP or AVIF, and looks inside the file for that. `Upload` takes any file. Both need a `max` in bytes, of at most `25_000_000`. Several files are a list, `papers: [Upload max 1_000_000] max 5`, with `<input type="file" name="papers" multiple/>`. All files of one form together can be 100 MB. The form gets its `enctype` by itself.
- A column keeps a `File`. Give it the `Image` or `Upload` of a form, or the `File` of another row. The files are in the database, so a backup has them too. One that no row has any more is removed by itself, within two hours.
- `file(p.file)` sends one. That route decides who gets it, so look up its row like on any other page. Browsers ask each time whether it is still the same, so a new picture can have the address of the old one. Browsers show pictures, video and sound. Everything else is saved, because the file of a stranger could have a script in it.
- What a form has can also be asked: `form.picture.name()`, `.kind()`, like `image/png` or `application/pdf`, which comes from what is in the file and not from what the browser says, `.size()` in bytes, and `.text()`, a `Text?` that is there if the file is text, such as a CSV file.
- Files stay as they are. A photo from a phone often says where it was taken, so tell people when others can open it.

## Headers and cookies

```
fn languages() -> [Language] { return [language("en"), language("nl")] }
fn speaks() -> Language uses request {
  if let picked = (cookie.get("language") ?? "").to_language() {
    if picked in languages() { return picked }
  }
  return request.language(languages())
}
route POST "/language" access public form { to: Language } uses cookies {
  cookie.set("language", "{form.to}", 365)
  return redirect("/login")
}
```

- `request.language([...])` gives the one of these languages that the visitor's browser likes best, or else the first. Someone who asks for `nl-BE` gets `nl`.
- `request.header("user-agent")` is a `Text?`, and `request.bearer()` a `Secret?`: the key in `Authorization: Bearer ...`, to check with `settings.api_key.equals(key)`. A visitor can send any header, so none of the others says who someone is.
- `cookie.set(name, text, days)` keeps up to 3500 bytes for up to 400 days, `cookie.get(name)` is a `Text?`, and there is `cookie.remove(name)`. The bytes are counted as they are written in the cookie: a letter of English, a digit and `-` `_` `.` `~` count once, and every other byte three times. So a space counts 3, an `é` 6, and a text that is longer gets status 400. Only this site gets them. People can change what is in them, so what they must not change belongs in the database. An answer that is an error sets no cookies. `oplang explain` lists every cookie and how long it stays.
- The names of headers and cookies are written in place, in small letters.

## Accounts

Signing in needs `table User` with `email: Email unique` and `password: Password`. Who is not signed in is sent to `/login`, if that route exists, when opening a page in a browser, and gets 401 otherwise. A program signs in like a browser: it posts the login form and keeps the cookie. `auth.login` already limits guessing, to 10 tries per visitor and account in 5 minutes. After that the answer is status 429.

**Accounts of another program:** `table User existing "users" { ... }` lets its people sign in here too. There, `email` can also be an `Email?`. Whoever has capitals in their address there cannot sign in, because the program looks for small letters. `migrate` says how many those are. The passwords can be Argon2 hashes that take at most 128 MB to check, and at most a quarter of the server's memory. Most programs keep them in another way: `password: Password bcrypt as "encrypted_password"` for Rails, Laravel, Phoenix, Supabase and most programs in Node, or `Password pbkdf2` for Django. New ones are then made like that as well, so that the other program can go on reading them. In a table that you have taken over with `as`, the same words let people keep their passwords, and new ones are Argon2.

```
route GET "/login" access public {
  return page("Sign in", <form method="post" action="/login">
    <label>Email <input name="email" type="email"/></label>
    <label>Password <input name="password" type="password"/></label>
    <label><input name="remember" type="checkbox"/> Keep me signed in on this device</label>
    <button>Sign in</button>
  </form>)
}
route POST "/login" access public form { email: Email, password: Secret, remember: Bool } uses auth {
  if auth.login(form.email, form.password, form.remember) { return redirect("/tasks") }
  return bad_request("The email or password is wrong.")
}
route POST "/register" access public form { email: Email, password: Secret min 10 } uses db.write, auth {
  let hash = password.hash(form.password)
  if let u = db.insert(User { email: form.email, password: hash }) {
    if auth.login(u.email, form.password) { return redirect("/tasks") }
  }
  return bad_request("That email is already in use.")
}
route POST "/logout" access signed_in(user) uses auth { auth.logout() return redirect("/login") }
```

Someone stays signed in until the browser closes, and for 16 hours at most. With `true` as the last value of `auth.login`, it is 30 days. That is for them to say, so ask with a box like this one, and do not tick it for them.

A forgotten password needs mail, see Mail:

```
route POST "/forgot" access public form { email: Email } uses db.read, auth, mail {
  if let user = db.one(User any_owner where .email == form.email) {
    let token = auth.token(user.id, "reset password", 60)
    mail.send(user.email, "A new password", <p><a href="/reset?token={token}">Choose a new password</a></p>)
  }
  return page("Sent", <main>If this address has an account, there is mail for it.</main>)
}
route GET "/reset" access public query { token: Text max 100 } {
  return page("New password", <form method="post" action="/reset">
    <input type="hidden" name="token" value={query.token}/>
    <label>New password <input name="password" type="password" minlength="10"/></label>
    <button>Save</button>
  </form>)
}
route POST "/reset" access public form { token: Text max 100, password: Secret min 10 } uses db.write, auth {
  let user = auth.redeem(form.token, "reset password")?
  let hash = password.hash(form.password)
  db.update(User where .id == user.id set .password = hash)
  return redirect("/login")
}
```

In the same way, a link can let someone in without a password:

```
route POST "/link" access public form { email: Email } uses db.read, auth, mail {
  if let user = db.one(User any_owner where .email == form.email) {
    let token = auth.token(user.id, "sign in as {form.email}", 15)
    mail.send(user.email, "Sign in", <p><a href="/enter?token={token}&email={form.email}">Sign in</a></p>)
  }
  return page("Sent", <main>If this address has an account, there is mail for it.</main>)
}
route GET "/enter" access public query { token: Text max 100, email: Email } {
  return page("Sign in", <form method="post" action="/enter">
    <input type="hidden" name="token" value={query.token}/><input type="hidden" name="email" value={query.email}/>
    <label><input name="remember" type="checkbox"/> Keep me signed in on this device</label>
    <button>Sign in as {query.email}</button>
  </form>)
}
route POST "/enter" access public form { token: Text max 100, email: Email, remember: Bool } uses db.write, auth {
  let user = auth.redeem(form.token, "sign in as {form.email}")?
  if not user.confirmed { db.update(User where .id == user.id set .confirmed = true, .password = password.none()) }
  auth.sign_in(user, form.remember)
  return redirect("/tasks")
}
```

- **A token shows that someone reads the mail at an address, and not that the account is theirs.** Anyone can have signed up with that address, and knows the password then. So `/enter` takes the password away when nobody has confirmed the address yet, with `confirmed: Bool = false` in `User`. And a route that confirms an address, changes it, or makes someone an admin is only for who is signed in to that account, like `/email/confirm` below. Only where the token also sets a new password, like in `/reset`, can it confirm that address or make that person an admin as well.
- `auth.sign_in(user, remember)` signs in a `SignedIn`, which only a token gives, or the session that someone already has. The page says as whom, and because the address is part of what the token is for, that is always true. Otherwise someone could send people a link into an account of their own, and read what they write there.
- For accounts that only work with such links, let people join in the same way, with `db.insert(User { email: form.email, password: password.none() })` in the place of `db.one(...)`. No password fits that one.
- `auth.token(user.id, "what it is for", minutes)` makes a token for one person, for at most 30 days. Whoever sends it back got the message that it was in. `auth.redeem(token, "what it is for")` uses it up and gives that person, a `SignedIn?`. A token has 64 letters and digits, works once, and only for the thing in that text, which is written in place and the same on both sides. A new token does not end the ones before it. When a route ends in an error, its token still works.
- Whoever has a token gets into that account. So it can only be written inside `mail.send(...)`, to the address of that account, or in a text message, see below. It cannot go into any other call to a `service`, because nothing shows to whom that passes it on. When the address has changed in the same request, load the account again before you send, or it goes to the old one: the compiler refuses that. And the id has to be the `.id` of a `User`, like the one that `db.one(User any_owner ...)` finds or `db.insert(User { ... })` gives, and not one from a form or another row.
- When a token is about a value, put that in the text, and send it along. Only whoever reads the mail at a new address can then make it theirs:

```
route POST "/email" access signed_in(user) form { email: Email } uses auth, mail {
  let token = auth.token(user.id, "change address to {form.email}", 60)
  mail.send(form.email, "Your new address", <p><a href="/email?token={token}&email={form.email}">Use this address</a></p>)
  return page("Sent", <main>There is mail for {form.email}.</main>)
}
route GET "/email" access signed_in(user) query { token: Text max 100, email: Email } {
  return page("New address", <form method="post" action="/email/confirm">
    <input type="hidden" name="token" value={query.token}/><input type="hidden" name="email" value={query.email}/><button>Use {query.email}</button>
  </form>)
}
route POST "/email/confirm" access signed_in(me) form { token: Text max 100, email: Email } uses db.write, auth {
  let user = auth.redeem(form.token, "change address to {form.email}")?
  if user.id != me.id { return forbidden() }
  db.update(User where .id == user.id set .email = form.email, .confirmed = true)
  return redirect("/tasks")
}
```

- A new password signs that person out everywhere and ends their tokens, also when another program sets it. A new email address ends the tokens too.
- To know that an address is theirs, send a token for `"confirm address"` to `user.email` after signing up, and set `.confirmed = true` in the same way, also after `if user.id != me.id { return forbidden() }`. Let the link open a page with a button, as above, because mail programs open links by themselves. Someone who opens it on another device signs in there first. Or make both routes `public`, and let the page ask for the password too: `if not auth.login(user.email, form.password) { return bad_request("The password is wrong.") }`.
- Until then, anyone can sign up with an address that is not theirs. So where the address says who someone is, ask for both: `when user.confirmed and user.email == settings.owner`, or `if user.confirmed and user.email.ends_with("@example.com") { ... }`. To send everyone else away, put both in one condition: `if not (user.confirmed and user.email == settings.owner) { return forbidden() }`. A route that changes the address needs a token for the new one, as above, or also sets `.confirmed = .confirmed and .email == form.email`. Do not make someone an admin for their address when they sign up, but in the route that takes the token: `set .confirmed = true, .admin = user.email == settings.owner`. Find an invitation by a code that was sent there, and not by the address: `db.one(Invite where .code == form.code)`, with `random.token()` in `.code`. Anything else that is found by the address needs `if not user.confirmed { return forbidden() }` before it, like `db.all(Order where .email == user.email limit 50)`. The compiler refuses what it sees of this, also through functions, lists and records. It cannot see every detour, so look for these places yourself too.
- Answer the same whether or not there is an account, as `/forgot` does.
- Someone who comes back by a link on another site, such as after paying there, is still signed in.

For admins, add `admin: Bool = false` to `User`, and write `when user.admin` after `access`. Someone has to make the first one in the database: `update "user" set admin = true where email = 'ann@example.com'`. Where nobody can sign up, put the address of the first one into the settings, and add that account in `first_rows`, with `password: password.none(), admin: true`. Then `/forgot` sends the link to it, and only who reads that mail can choose its password.

## Settings and secret keys

What differs from one server to another does not go in the code, and neither does a key that nobody may see. Declare it, and the server has to give it:

```
settings {
  shop_name: Text = "My shop"   // APP_SHOP_NAME on the server
  support: Email                // APP_SUPPORT. The program does not start without it
  notice: Text?                 // `none` if the server does not set it
  link_key: SecretKey
  job_key: SecretKey min 32
}
```

- Read one as `settings.shop_name`, anywhere. It never changes while the program runs.
- The types are `Text`, `Int`, `Float`, `Decimal<2>`, `Bool`, `Email`, `Date`, `TimeOfDay`, `Zone`, `Language`, an enum, `SecretKey` and `PrivateKey`. `min` and `max` work as in a form, but here Text can do without.
- On the server the name is `APP_` and then the name in capitals. An empty value counts as not set. When something is missing or wrong, the program says what, and does not start. So tell the person which names to set, and what they are for.
- `oplang run` also reads them from a file `.env` next to the `.opl` files, with lines like `APP_SUPPORT=ann@example.com`. That file has to stay out of git. `HOST` in there only counts when it is an address of the computer itself. To let others in your network in, say it on the command line: `HOST=0.0.0.0 oplang run`.
- `oplang deploy you@server example.com <folder>` puts a program online, with its database and HTTPS, and later updates it there. Its settings come from a file `.env.example.com`, which also stays out of git. `oplang backup`, `restore`, `move` and `remove` save a site there, put a backup back, take it to another server and take it off. All of these change a real server or hold what people have saved, so only run them when the person asks for it and says which server and domain. `restore` and `remove` want the domain typed before they take anything away: leave that to the person.
- Without `deploy`, `oplang build` makes one program. Run it with `migrate`, which makes and updates the tables and adds the `first_rows`, and then with `serve`. Next to these settings it needs `DATABASE_URL`, where its Postgres is, `OP_URL` when it gives out whole addresses, and for mail what is in Mail. HTTPS comes from a proxy in front of it.
- A test does not see the server, so there a setting has its default. For one without, let the function take the value as a parameter. In a test that opens pages, it has a value that was made up. The address of a `service` is `https://test.invalid` then.

A `SecretKey` has 16 to 200 characters, unless it has a `min` or `max` of its own. A longer one also needs that `max` on the `Secret` field that it is compared with. It cannot be shown, logged, saved or compared with `==`, and it is never optional and has no default. The only place that it can be sent to is a service, in a header, see Other services. Never write a key in the code, not even in a comment, and never ask a person to tell you one: say that they can make it with `openssl rand -hex 32`. A function or route that reads a key needs `uses secrets`. There are three things to do with one there:

```
// Sign something. Only this program can make this link, and anyone who has it can read one note.
route GET "/notes/{id: Id<Note>}/share" access signed_in(user) uses db.read, secrets {
  let note = db.one(Note for user where .id == id)?
  let sig = settings.link_key.sign("read note {note.id}")
  return page("Share", <main><a href="/shared/{note.id}?sig={sig}">The link to give away</a></main>)
}
// Check what was signed.
route GET "/shared/{id: Id<Note>}" access public query { sig: Text max 64 } uses db.read, secrets {
  if not settings.link_key.verify("read note {id}", query.sig) { return forbidden() }
  let note = db.one(Note any_owner where .id == id)?
  return page(note.title, <main><h1>{note.title}</h1></main>)
}
// Let another program in, which has the same key and sends it as a form field.
route POST "/jobs/report" access public form { key: Secret } uses db.read, secrets {
  if not settings.job_key.equals(form.key) { return forbidden() }
  return json(db.count(Note any_owner))
}
```

- The text to sign is written in place, and the same in `sign` and `verify`: first what it is for, and then every value that nobody may change. Whatever is not in there can be changed by anyone who has the link.
- A signature stays good. To let it end, sign the last day too, as in `"read note {id} until {query.until}"`, and also check `query.until >= time.now().date()`.
- Another key makes all earlier signatures useless, and so do other words in the text.
- Use each key for one thing. A program that sends you a key also knows it, so it could sign links with it.
- Only programs written in OPlang can check a signature of `sign`, and only with the same key. For what other services sign, see below.

**A token in a text message** goes through a `service` that says which field has the receiver: `sends to "to"`. That field has to be a column of the account that the token is for:

```
table User { email: Email unique password: Password phone: Text? max 20 phone_confirmed: Bool = false index .phone }
settings { sms_url: Text sms_key: SecretKey }
service sms settings.sms_url { "authorization": "Bearer {settings.sms_key}" } sends to "to"

route POST "/phone" access signed_in(me) form { phone: Text max 20 } uses db.write, db.read, auth, http.write {
  db.update(User where .id == me.id set .phone = form.phone, .phone_confirmed = false)
  let user = db.one(User where .id == me.id)?
  if let phone = user.phone {
    let sent = sms.post("/messages", {"to": phone, "text": "Is this your number? {url.to("/phone?token={auth.token(user.id, "confirm by text", 15)}").full()}"})
    if not sent.ok() { return bad_request("No message went out. Try again later.") }
  }
  return redirect("/tasks")
}
route GET "/phone" access signed_in(me) query { token: Text max 100 } {
  return page("Your number", <form method="post" action="/phone/confirm"><input type="hidden" name="token" value={query.token}/><button>Yes, {me.email}</button></form>)
}
route POST "/phone/confirm" access signed_in(me) form { token: Text max 100 } uses db.write, auth {
  let user = auth.redeem(form.token, "confirm by text")?
  if user.id != me.id { return forbidden() }
  db.update(User where .id == user.id set .phone_confirmed = true)
  return redirect("/tasks")
}
```

- Every `post` and `post_form` to such a service sends a message, with the receiver in a lookup table that is written in place, as a value with a name: a column, a setting or a field of a form. For its other calls, declare a second `service` with the same address and without `sends to`.
- **A number that is confirmed says nothing about the mail address, and the other way around.** So give each its own column, and say something else in the token, like `"confirm by text"`. `auth.sign_in` with a token from a text message asks for that column first: `if not user.phone_confirmed { return forbidden() }`. Or it sets a new password. Anyone can fill in the number of someone else for an account of their own.
- When the number changes, set its column to `false` in the same query, and load the account again before you send. Tokens that went to the number before are worth nothing then.
- These messages count like mail, see Mail: 10 in 5 minutes to the same number, however someone writes it, 100 in all for each person, and in a `public` route 10 for each visitor. One that is too much is left out, and its `status()` is 0. Each one costs money, so give a `public` route that sends them a `limit` too. Such a route takes a little longer when the number has an account and the service is slow. Where nobody may find that out, start a job that sends it.
- A code with six digits to type over is not there yet. A token only fits into a link.

## Other services

```
settings { github_key: SecretKey }
service github "https://api.github.com" { "authorization": "Bearer {settings.github_key}" }

type Repo { name: Text, about: Text? as "description", stars: Int as "stargazers_count" }

route GET "/repos/{owner: Text}/{name: Text}" access public uses http.read {
  let answer = github.get("/repos/{owner}/{name}")
  if answer.status() == 404 { return not_found() }
  if let repo = answer.read(Repo) {
    return page(repo.name, <main>{repo.about ?? "No description"}, {repo.stars} stars</main>)
  }
  return with_status(503, page("Later", <main>GitHub does not answer. Try again soon.</main>))
}
```

- A program can only call the services that it declares. The address is written in place, or is a setting of the type Text: `service pay settings.pay_url`. It starts with `https://`, except for a server on your own computer or network.
- After it come the headers that every call has. The values are fixed text and settings. Next to the environment of a `program`, a header is the only place where a `SecretKey` goes out. A header for a key, like `authorization`, `x-api-key` or `cookie`, needs a `SecretKey` in it. If what goes there is no secret, let the name of its setting say so, like `public_user`. A service that wants a name and a password gets `"authorization": basic("{settings.pay_name}:{settings.pay_key}")`.
- `github.get(path)` and `github.delete(path)` send nothing else. `github.post(path, value)`, `put` and `patch` send JSON, and `github.post_form(path, {"name": form.name})` sends a form. The path is written in place, and every value in it is encoded.
- An answer has a `status()`, which is 0 if there was none, `ok()` for 200 to 299, and `text()`, a `Text?`. `answer.read(Repo)` reads JSON as a `type`, and `answer.read([Repo])` a list of them. Both give an optional: `none` when the answer is not `ok()`, or does not have what the type says, and then the log says what is missing. `answer.read_error(Problem)` reads what comes with an error. Declare only the fields that you need. A Text in such a type can do without `max`.
- A call takes at most 10 seconds and an answer has at most 5 MB. A redirect is an answer like any other. The visitor waits, so keep what you need often in a table, and renew it in a job that runs `every hour`.
- What a service did stays done when the route fails later. So call it last, and give it an id of your own to recognize the same order twice, in what you send or in a header for one call.
- **A header for one call** goes last in that call, in a lookup table that is written in place: `pay.post("/charges", charge, {"idempotency-key": "order-{order.id}"})`, and `github.get("/user", {"x-request-id": id})`. All functions take it. The names are fixed, and none that the service has in every call. The values can be anything that text can have in it. One with a line break or with letters like `é` ends the request with status 400. In a header for a key, only a `SecretKey` and settings can stand next to fixed text.
- **A key that a service gives**, like one that is good for an hour, is a `SecretKey` in the `type` that reads the answer: `type Access { token: SecretKey as "access_token" }`. It has no `min` or `max`. Like every key it cannot be shown, saved or given to a job, so ask for a new one in each route or job that needs it. A type with such a field cannot come from a visitor.
- **A token that is signed with a private key** (a JWT with RS256), as a GitHub App needs one:

```
settings { app_id: Text app_key: PrivateKey }
service github "https://api.github.com" { "accept": "application/vnd.github+json" }
type Access { token: SecretKey }

fn enter(installation: Int) -> SecretKey? uses http.write, secrets {
  let me = settings.app_key.token({"iss": settings.app_id}, 9)
  return github.post("/app/installations/{installation}/access_tokens", {"permissions": {"issues": "read"}}, {"authorization": "Bearer {me}"}).read(Access)?.token
}
route GET "/issues" access signed_in(user) when user.admin uses http.read, http.write, secrets { ... }
```

  `key.token(claims, minutes)` gives a `SecretKey`, which can only go into a header, and not into a form. The claims are written in place, with values that can be sent as JSON. The minutes are a number from 1 to 59. `iat` and `exp` are added. A `PrivateKey` can do nothing else, is never optional and has no default. On the server it is the text of the `.pem` file. As the setting has to be one line, write `\n` where a line ends, or use the base64 of the file (`base64 -w0 key.pem`), or name the file itself in `APP_APP_KEY_FILE`. It has to be an RSA key of 2048 bits or more, without a password. In a test, a new key is made up.
- After such a call, other than a `get`, the route goes on to its end so that it can save what came out of it, also when the visitor leaves or the server is busy. Then there may be no time or room for a further call. That one is left out, and its `status()` is 0. So save what the first one did before you make the next.
- A row that a route changes stays locked until the route ends, so also during every call after that. When many people change the same row, like the one that says how many of a product are left, they would all wait for each other's calls. So make no further call after changing it, and start a job that does the rest.

## What other services send

```
settings { stripe_hook: SecretKey }
table Order { paid: Bool = false }
type Event { kind: Text max 100 as "type", data: EventData }
type EventData { object: Checkout }
type Checkout { order: Id<Order>? as "client_reference_id" }

route POST "/hooks/stripe" access signed_by(stripe, settings.stripe_hook) body Event uses db.write, log {
  if body.kind == "checkout.session.completed" {
    let order = body.data.object.order?
    if db.update(Order where .id == order and not .paid set .paid = true) == 1 { log.info("Order {order} is paid") }
  }
  return plain_text("ok")
}
```

- `signed_by(way, key)` lets in only what was signed with that key, and nobody else. The key comes from `settings`, and it is the one that the service shows for this, often called a signing secret. It needs no `uses secrets`. Numbers in such a message need no `min` and `max`.
- The ways are `stripe`, `slack` and `standard`, which is what standardwebhooks.com says and many services do. For others, it is the name of the header that has an HMAC-SHA256 of the message, in hex or base64: `signed_by("x-hub-signature-256", settings.github_hook)`. If it signs `<time>.<body>`, with the time in seconds in another header, name that one after it: `signed_by("x-signature", "x-timestamp", settings.hook_key)`.
- With one header of its own, only the body is signed. Someone can send the same body again with something else in every other header, like the id of the message. So tell by something in the body whether it came before. With `standard`, the id is signed too.
- Services send a message again when they are not sure that it arrived. So do everything only once, as above, or keep the id of the message in a `unique` column, and answer a second one with success. Someone who gets hold of a message cannot use it later: after 5 minutes it is refused, except with only one header of its own, which does not say when it was signed.

## Mail

```
settings { office: Email }
route POST "/contact" access public form { from: Email, text: Text max 2000 } uses mail {
  mail.send(settings.office, "A question from {form.from}", <><p>{form.text}</p><p><a href="mailto:{form.from}">Answer</a></p></>)
  return redirect("/login")
}
```

- `mail.send(to, subject, html)` sends to an `Email`. People who do not see markup get the same as plain text. Links to your own pages become whole addresses. There are no styles in mail yet. An address that the program knows is a setting, like `settings.office`.
- Mail goes out when the route has ended well, so an error sends none. When the mail server does not answer, it is tried again for two days. After that it is gone, and the log says so.
- The server needs `OP_MAIL=smtps://name:password@smtp.example.com`, `OP_MAIL_FROM="Shop <hello@example.com>"` and `OP_URL`. While trying things out, `OP_MAIL=log` writes mail to the log instead.
- When a `public` route sends mail, the server limits it: 10 times in 5 minutes for each visitor, and 10 messages for each address. Such a route also always takes about the same time, so that nobody can tell from that who has an account. With `signed_in`, each person can send 10 messages in 5 minutes to the same address, and 100 in all. What goes to an address from `settings` does not count for that address or for that person, and neither does what a service asks for with `signed_by`. The limit for each visitor of a `public` route stays: a contact form takes 10 messages in 5 minutes from one visitor. Without `OP_PROXIES`, everyone who comes through a proxy is one visitor.
- When there are too many for one address, that mail is left out and the route goes on. `mail.send` gives `false` then, so `if not mail.send(...) { ... }` can say so. `true` means that it goes out, and not that it arrived. In a `public` route it always gives `true`, because the answer would tell who has an account.
- With more than 100 in all, the whole request ends with status 429, and nothing of it is saved or sent. So a loop over 200 people sends nothing. What it asked for counts all the same, so that person sends no more mail until the 5 minutes are over. A job is undone then too, and tried again later. Only after a call to a service, which nobody can take back, a mail that is too much is left out instead, with `false`.
- Only a route for people that someone picked can write to everyone: `when user.admin` for a `Bool` that is not on from the start, `when user.role == Role.Editor` for a choice that nobody starts with, `when user.confirmed and user.email == settings.owner`, or the same with `user.email.ends_with("@example.com")`. What everyone can get picks nobody: when a `public` route, or one for every signed-in person, sets `.confirmed = true` or makes accounts with `role: Role.Editor`, then `when user.confirmed` and `when user.role == Role.Editor` keep the limit. Such a route may set it after it has asked for someone who was picked, like `if not user.admin { return forbidden() }`. `explain` says which routes send any number of mails.

## Jobs

Work that nobody waits for, and work that happens by itself.

```
table Visit owned by guest { guest: Id<User> cascade, starts: Time, cancelled: Bool = false index .starts }

job remind(id: Id<Visit>) uses db.read, mail {
  let v = db.one(Visit any_owner where .id == id)?
  if v.cancelled { return }
  let guest = db.one(User any_owner where .id == v.guest)?
  mail.send(guest.email, "See you soon", <p>We expect you at {v.starts.time_in(zone("Europe/Paris"))}.</p>)
}
job clean_up every day at time_of_day("03:00") in zone("Europe/Paris") uses db.write, clock {
  db.delete(Visit any_owner where .starts < time.now().plus_days(-365))
}

route POST "/visits" access signed_in(user) form { day: Date, at: TimeOfDay } uses db.write, jobs {
  let v = db.insert(Visit { guest: user.id, starts: form.day.at(form.at, zone("Europe/Paris")) })
  jobs.start(remind(v.id), v.starts.plus_days(-1))
  return redirect("/visits")
}
```

- A job looks like a function, but it is only started: `jobs.start(remind(v.id))` runs it as soon as the request has ended well, and a second value says from when on it may run. A request that fails starts nothing. A job gives nothing back, so save what comes out of it. Functions and jobs can start jobs too, also themselves.
- What it is given waits in the database: ids, numbers, texts, dates, choices, a `type`, and lists of those, but no secrets and no files. Give it the id of a row, not what was in the row, because that can change until then. **A job does not ask again whether that person still may have it started.** The `when` of the route counted when they asked. So a job that waits for long, or starts itself again, looks for itself: load the row that gives the right, and `return` if it is not there any more. With a parameter `me: SignedIn`, a job acts for the person who gets it started: `jobs.start(sum_up(user))`, and in the job `for me`. All other queries on rows of people need `any_owner`, which is right in a job that looks after everyone.
- `every` lets it run by itself: `every minute`, `every 15 minutes`, `every hour`, `every 6 hours`, `every day`, `every weekday` (Monday to Friday), `every monday` or `every month on day 1` (up to 28). Those with days need `at` and `in`, which are written in place, or come from `settings`. Such a job is given nothing. If the server was off at that time, it runs once when it is back.
- All that a job saves is one transaction. `return` ends it well. `return try_later("the bank is closed")` undoes it, and the job runs again: after a minute, and then after longer and longer, for two days. The same happens by itself after a crash or a conflict, and when the server ends in the middle of it. The log says why. One with `every` just waits for its next time at the latest. What has to work one day, however long that takes, starts itself again instead: `jobs.start(label(id), time.now().plus_seconds(3600))`.
- `x?` without a value ends a job for good, because then there is nothing to do. So it does not go after what a service answers. Write `if let made = answer.read(Made) { ... return }`, and after that `return try_later("no answer")`.
- So what a job saves in the tables of the app itself is there once. But if the server breaks off at a bad moment, a service has been called twice, or something is twice in a table in MySQL. Make one call in a job, save what came out of it, and give the service an id that is the same each time.
- A server runs 4 of them at the same time. Everyone who has started some takes turns, so a lot from one person does not hold up the others. Of one person, 1,000 can wait that are due, or that are due before the moment that a new one names, and 10,000 in all. A route or a job that starts more ends with status 429, and starts none of them. That does not count for a route for people that someone picked, see Mail. Each may run for 10 minutes, and its loops for one. For more, take 100 rows at a time, and let the job start itself again when there were 100. To do something for each of many people, start one job for each. Then one that does not work is tried again alone.
- A job has no visitor, so `request`, `cookies` and signing someone in do not work there. Mail from it counts for whoever started it, see Mail. A job with `every` can write to everyone.
- When you give a job another parameter, let that be optional, or what waits from before cannot be read any more.

## Programs of the server

A job can start a program that is on the server, such as an agent for the command line or `ffmpeg`, and gets what it says while it runs. `examples/agent` is a whole app that does this, with a page that shows the output live.

```
settings { agent_key: SecretKey }
program agent "/usr/local/bin/agent" { "AGENT_KEY": "{settings.agent_key}", "PATH": "/usr/bin:/bin" } max 60 minutes silent 10 minutes

job begin(id: Id<Run>) uses db.read, programs {
  let r = db.one(Run any_owner where .id == id)?
  agent.start(r.id, ["--print", "--model={r.model}", "--", r.question], heard, ended)
}
job heard(id: Id<Run>, part: Int, lines: [Text]) uses db.write {
  db.insert(Output any_owner { run: id, part: part, lines: lines })?
}
job ended(id: Id<Run>, how: Ended) uses db.write {
  let state = if how.ok() { RunState.Done } else { RunState.Failed }
  db.update(Run any_owner where .id == id and .state == RunState.Working set .state = state, .why = how.why())
}
job stop(id: Id<Run>) uses programs { agent.stop(id) }
```

- `program` names it, with its whole path in place or from a setting (`program agent settings.agent_path`). In the braces is **all** of its environment, from fixed text, settings and [tokens](#a-token-for-each-start): without `"PATH"` or `"HOME"` it has none. A name for a key, like `AGENT_KEY`, needs a `SecretKey`. `max` is how long it may run (60 minutes if you do not say so, at most 24 hours), and `silent` how long it may say nothing (10 minutes).
- `agent.start(row.id, arguments, heard, ended)` starts it when the job has ended well. The id says what the run is about. Only one of a program runs for the same id at a time: while it does, another `start` fails, and the job is tried again later. Of one person, 100 can wait or run. `agent.stop(row.id)` ends it, and does nothing if none runs. That is also so for a start that is not saved yet, so where a stop can come that early, save it in the row too, and let the job that starts look there first, as `examples/agent` does.
- The arguments are a list that is written in place, with a text, number, choice or id in each. There is no shell, so nothing in them has a special meaning. But a program takes what begins with `-` for an option. So something that a visitor typed has to come after a fixed `"--"`, or behind the name of its option: `"--title={r.title}"`. **Look up whether the program knows `--`**, and whether the option right before it takes a value: in `["--title", "--", r.question]`, `--title` takes the `--`, and the question can be an option again. So write values behind their name, `"--title=..."`. They can be seen in the list of processes of the server, so no key goes in there.
- `heard` and `ended` are jobs of your own with exactly these parameters, named without parentheses. `heard` gets the lines of its output, a few times a second, numbered from 1. Jobs run side by side, so **save the number and sort by it**, and expect that `ended` can come before the last `heard`: `how.parts()` says how many there are. A line longer than 16,000 letters comes in pieces.
- `ended` comes once, however it ended. `how` has `ok()` (it ended by itself, with 0), `code()` (an `Int?`), `stopped()`, `lost()` (the server where it ran has stopped, and nobody starts it again by itself, see [below](#going-on-after-a-server-that-stopped)), `tries()` (1, and one more each time that it went on), `why()` in a few words, `errors()` with the end of what it wrote as errors, and `parts()`. An `ended` that starts a program again has to do that behind an `if`, because otherwise it would never stop.
- Only a job can start one, with `uses programs`. **A route that is `public` cannot lead to one**, also not through a job or a function: let people sign in, best with a `when` and a `limit`. A visitor who may start one can make the server work, and spend money when the program does. What the compiler cannot see is a row: when a `public` route saves one, and a job with `every` starts a program for each new row, anyone can start it after all.
- When a run has ended, everything that it started ends too. Its folder is its own, empty but for the files that you give it, and removed after it. After 10 MB of output, or 200,000 lines, it is ended. A run that waits for a day, of a program that the app does not have any more, ends too. The value of a `SecretKey` that it gets is replaced in its output before that is saved.
- `./app serve` never starts one. That does `./app work`, a second process next to it with the same settings, on the computer that has the program. `./oplang run --programs` and `demo --programs` do that while you write, with the programs of your own computer, and `deploy` sets it up on the server. Without it, runs wait.
- **A program can do all that its user on the server can**, such as reading files there. The compiler does not know what it does. So give that user as little as possible, and tell the person that `STARTS PROGRAMS` in `oplang explain` is worth a look.

What a program can do besides that stands behind it, next to `max` and `silent`, in any order:

```
program agent settings.agent_path { "PATH": "/usr/bin:/bin" } input max 60 minutes
program video "/usr/bin/ffmpeg" memory 2 GB processors 2 gives "out.mp4" max 20_000_000

job answer(id: Id<Run>, line: Text) uses programs { agent.tell(id, line) }
job convert(id: Id<Clip>) uses db.read, programs {
  let c = db.one(Clip any_owner where .id == id)?
  video.start(c.id, ["-nostdin", "-i", "in.mov", "out.mp4"], heard, converted, { "in.mov": c.original })
}
job converted(id: Id<Clip>, how: Ended) uses db.write {
  if let f = how.file("out.mp4") { db.update(Clip any_owner where .id == id set .smaller = f) }
}
```

- `input`: it can read what you tell it. `agent.tell(row.id, text)` gives it one line, and `agent.close(row.id)` says that nothing more comes, which many programs wait for before they end. Both are for a job, also while the run still waits, and do nothing when none runs. A line has at most 100,000 bytes and no line break, and a run gets at most 1,000 lines and 1 MB. Who may answer is up to you: look the row up as the person who asks, before the route starts the job.
- `terminal`: for a program that only works in a terminal, or says more there. It gets one of 200 by 50 characters. What it draws arrives as plain lines, without colors, and its errors are among them, so `how.errors()` is empty. With `input` as well, a line that you tell it is typed there, with at most 4,000 bytes.
- `memory 2 GB` (or `MB`) and `processors 2`: how much one run with all that it starts gets. One that needs more memory is ended, and `how.why()` says so. More processors than that only make it slower. **Only a service of systemd can keep it to that**, like the one that `deploy` makes. Elsewhere `./app work` says at its start that nothing does.
- A file from a column goes to it with the name that you write: `{ "in.mov": c.original }`, as the last argument of `start`. It lies in the folder where the program starts. It has to be there, so write `c.small?` for a column with a `File?`.
- `gives "out.mp4" max 20_000_000` is a file that it leaves in that folder, with its largest size in bytes (at most 25 MB, and 100 MB for all files of one program). `how.file("out.mp4")` is a `File?`: `none` if there was none, or it was larger. Save it in a column, because otherwise it goes after 7 days. What is in it is as little to be trusted as an upload.

### A token for each start

A service can give a token that is only good for an hour, as GitHub does for an app. Name a function in the environment, without parentheses:

```
settings { hub_app: Text, hub_key: PrivateKey }
service hub "https://api.github.com" { "user-agent": "my-app" }
type Access { token: SecretKey }

fn hub_token() -> SecretKey? uses http.write, secrets {
  let pass = settings.hub_key.token({"iss": settings.hub_app}, 9)
  return hub.post("/app/installations/1/access_tokens", {"permissions": {"contents": "read"}}, {"authorization": "Bearer {pass}"}).read(Access)?.token
}
program coder "/usr/local/bin/coder" { "GH_TOKEN": hub_token, "PATH": "/usr/bin:/bin" }
```

- `./app work` calls it just before each start, and the token goes from there into the environment. **It is never saved**, and in what the program says, `[GH_TOKEN]` stands in its place. Only for the token of this start: an older one that the program has kept in a file of its own is not recognized.
- The function takes nothing, or the id that the run is about: `fn hub_token(id: Id<Run>) -> SecretKey?`. It gives a `SecretKey` or a `SecretKey?`, and uses nothing but `db.read`, `secrets`, `clock`, `random`, `log`, `http.read` and `http.write`. It can be called more than once for one start.
- It has a minute. When it gives `none` or goes wrong, it is called again, three times in all. Then the program does not start, and `ended` hears it, with why in `how.errors()`.
- A test never calls it, because it starts no program.
- The program can do with the token all that the token can. So ask for one that can do little, and say so to the person.

### Going on after a server that stopped

Nobody starts a program twice by itself: what it did until then stays done. One that can go on by itself, such as an agent that saves its session, can be started again at the end. `again 2 times` says how often at most:

```
program coder "/usr/local/bin/coder" { "PATH": "/usr/bin:/bin" } again 2 times

job ended(id: Id<Run>, how: Ended) uses db.write, programs {
  if coder.again(how, id, ["--resume={id}"], heard, ended) { return }
  let state = if how.ok() { RunState.Done } else { RunState.Failed }
  db.update(Run any_owner where .id == id and .state == RunState.Working set .state = state, .why = how.why())
}
```

- `coder.again(how, ...)` takes how it ended, and then the same as `start`. It gives `true` when it goes on, and then `ended` comes once more later. It gives `false`, and starts nothing, when the run ended in any other way than `lost()`, or has had its tries. One that someone has stopped is `stopped()`, also when its server was gone before that.
- The numbers of its parts go on where they stopped, so what both tries said stays apart and in order, also with `unique .run, .part`. The last lines before the server stopped can be missing.
- **Only do this with a program that knows what it has done already**, and can take that. Most cannot: one that pays or sends something does it twice.

## Habits from other languages that do not work here

Every line on the left is refused. Write the right side.

| Not this | This |
| --- | --- |
| `let s = "Hi " + form.title` | `let s = "Hi {form.title}"` |
| `let s = 'text'` | `let s = "text"` |
| `let n = notes[0]` | `let n = notes.get(0)` |
| `if user.email contains "@example.com" { return not_found() }` | `if user.email.ends_with("@example.com") { return not_found() }` |
| `let m = {a: 1}` | `let m = {"a": 1}` |
| `let m = {"a": 1} let n = m["a"]` | `let m = {"a": 1} let n = m.get("a")` |
| `var m = {"a": 1} m["b"] = 2` | `let m = {"a": 1, "b": 2}` |
| `let g = notes.group_by(n => n.title)` | `let g = [n for n in notes group n.title]` |
| `let n = notes.length` | `let n = notes.len()` |
| `let t = notes.map(n => n.title)` | `let t = [n.title for n in notes]` |
| `if notes.every(n => n.views > 1) { return not_found() }` | `if all(n.views > 1 for n in notes) { return not_found() }` |
| `let t: Text? = null` | `let t: Text? = none` |
| `let s = form.on ? "a" : "b"` | `let s = if form.on { "a" } else { "b" }` |
| `if form.on && not form.on { return not_found() }` | `if form.on and not form.on { return not_found() }` |
| `if form.title.contains("a") { return not_found() }` | `if form.title contains "a" { return not_found() }` |
| `let n = 0 n = n + 1` | `var n = 0 n = n + 1` |
| `var n = 0 n += 1` | `var n = 0 n = n + 1` |
| `for i in 0..10 { log.info("{i}") }` | `for i in range(0, 10) { log.info("{i}") }` |
| `for i, n in notes { log.info("{i} {n.title}") }` | `for i in range(0, notes.len()) { log.info("{i} {notes.get(i)?.title}") }` |
| `let d: Date = "2026-01-31"` | `let d = date("2026-01-31")` |
| `let each: Int = 100 / notes.len()` | `let each = 100 / notes.len() ?? 0` |
| `let each = 100.to_decimal(2) / 3` | `let each = 100.to_decimal(2).divide(3, 2)` |
| `let s = "{time.now()}"` | `let s = time.now().iso()` |
| `let t = notes.first()?.tag ?? "none"` | `let t = if let n = notes.first() { n.tag ?? "none" } else { "none" }` |
| `let n = db.count(Note where owner == user.id)` | `let n = db.count(Note where .owner == user.id)` |
| `let n = db.all(Note where .owner == user.id)` | `let n = db.all(Note where .owner == user.id limit 100)` |
| `let n = db.one(Note where .owner == user.id).title` | `let n = db.one(Note where .owner == user.id)?.title` |
| `db.insert(Tag { name: "a" })` | `if let t = db.insert(Tag { name: "a" }) { log.info(t.name) }` |
| `let to = "/login" return redirect(to)` | `return redirect("/login")` |
| `return redirect("https://example.com/")` | `return redirect_outside("https://example.com/")` |
| `return json({"error": "Gone"}, 410)` | `return with_status(410, json({"error": "Gone"}))` |
| `if form.title.matches(/a+/) { return not_found() }` | `if form.title.matches("a+") { return not_found() }` |
| `let h = <p className="a">x</p>` | `let h = <p class="a">x</p>` |
| `let h = <button onclick="go()">x</button>` | `let h = <form method="post" action="/save"><button>x</button></form>` |
| `let h = <input name="q" placeholder="Search"/>` | `let h = <input name="q" aria-label="Search"/>` |
| `let h = <p>{form.on}</p>` | `let h = <p>{if form.on { "yes" } else { "no" }}</p>` |
| `fn twice(n) { return n * 2 }` | `fn twice(n: Int) -> Int { return n * 2 }` |
| `let l = notes.sort()` | `let l = [n for n in notes order n.title]` |
| `let l = [1] + [2]` | `let l = [1].concat([2])` |
| `let n = db.count(Note .views)` | `let n = db.sum(Note for user .views)` |
| `let n = db.all(Note limit 5)` | `let n = db.all(Note for user limit 5)` |
| `db.update(Note where .title == "a" set .views = 1)` | `db.update(Note for user where .title == "a" set .views = 1)` |
| `import "notes"` | `// all files are already one program` |
| `let name = process.env.SHOP_NAME` | `let name = settings.shop_name` |

Also: `${x}` is a dollar sign followed by the value, so write `{x}`. There is no `try`, `null`, `class`, `async`, `await`, `while` or `fetch`.

### Coming from React, Vue or plain JavaScript

Nothing of the app runs in the browser. A route reads the database and makes the page, and the state is in the database and in the address. So do not translate an app component by component: write down what each page shows and what people can do there, and make routes of that.

| There | Here |
| --- | --- |
| A component with props | A function that returns `Html`: `fn card(n: Note) -> Html` |
| `items.map(...)` and `open && <p>` in the markup | `{for n in notes { <li>{n.title}</li> }}` and `{if open { <p>x</p> }}` |
| `useState`, `ref` or `data` for a filter, a tab or a page number | A field in `query`, and links or a `<form live>` that set it |
| `useEffect` or `onMounted` with `fetch`, and a spinner | Read it in the route. The page comes with everything in it |
| A handler with `fetch` that saves something | `<form method="post" action="/notes" live>`, and a route that ends with `redirect` |
| A search while someone types | `<form action="/notes" live>`, with the word in `query` |
| WebSocket, polling, or loading again after saving | `live` and an `id` on the part that changes |
| A library to drag items | `sortable` on the list |
| A modal, a menu, an accordion | `<dialog>`, `popover`, `<details>` |
| A map, a chart, an editor for text with markup | `guest` with one of those that come with OPlang |
| A package that draws something, like Leaflet | `guest` with its file in `public`, and a small script that calls it |
| Redux, Pinia, Context, React Query | Nothing. Every page reads what is in the database now |
| A router, and a check there who may see a page | Routes, and their `access`. Hiding a link protects nothing |
| `localStorage` for a choice | A column of the user, or a cookie |
| An API that only its own pages used | Leave it out. `return json(...)` is for other programs |

What has no place here: components and packages that make the pages themselves, working on without a connection, messages that arrive when the page is closed, Google Analytics, ads, and a whole app that has to react without asking the server. A game or a drawing board can be a `guest`, but all that comes back from it is one value. Tell the person that before you begin, and do not build something else in its place unasked.

## Tests

```
test "labels" {
  assert label_for(true) == "done"
}
```

An `assert` can only call functions without effects, so keep logic in such functions. A test can also open pages, as different visitors:

```
test "a note is only for who wrote it" {
  as ann post "/register" { name: "Ann", email: "ann@example.com", password: "a long password" }
  as ann post "/notes" { title: "Secret", body: "Nobody knows", color: Color.Blue }
  assert status == 303
  as ann get leads_to
  assert text contains "Nobody knows"
  as bob get "/notes/1"
  assert leads_to == "/login"
}
```

- `as ann` is a visitor with a name that you make up. Each has a browser of their own, which keeps its cookies until the end of the test.
- Then `get`, `post`, `put`, `patch` or `delete`, an address, and the fields of the form in braces. They have to be those of the route. A list sends each of its values, and `[]` sends nothing. For a `Bool`, `true` sends what a checked box sends, and `false` sends nothing, like a box that is not checked. A `Secret` is written as a text. A name that is a word of the language, or that has other signs in it, goes in quotes: `"type": "paid"`.
- A file is made up with `sample_file("notes.txt", "what is in it")`, or with `sample_image("cat.png")`, which is a picture of one dot: `as ann post "/photos" { title: "Cat", picture: sample_image("cat.png") }`. A list takes several: `papers: [sample_file("a.txt", "a"), sample_file("b.txt", "b")]`. Send a `sample_file` to a field that wants an `Image` to see that it is refused. Both only exist in tests, also for a row: `db.insert(Photo { title: "Cat", file: sample_image("cat.png") })`.
- For a route with `body`, the same braces send JSON. The values are then of the types that the route has: `as shop post "/hooks/stripe" { "type": "paid", data: EventData { object: Checkout { order: order.id } } }`. For a route with `signed_by`, the test signs what it sends, as the service would, with a key that was made up.
- After that, `status` is the number of the answer, `text` is what a person reads on the page, with one space wherever there are some, `html` is all of it, and `leads_to` is where a redirect goes, or `""`. Nothing follows a redirect by itself: `as ann get leads_to`.
- When an `assert` about a page is not true, the test says what the page has instead: `notes.opl:57: status == 303: the answer has status 400, text "Title must be at most 80 characters."` Of a long page that is the part that looks most like the text in the `assert`.
- Every test begins with an empty database, so the first row of a table has the id 1. `oplang test` makes that database, and never uses the one in `DATABASE_URL`. There is no way to other services there, mail is not sent, and jobs do not run by themselves. No program of the server ever starts: see below. In programs with tables of another program, only tests of functions work: a test that opens a page or adds a row fails there and says why.

**What a program of the server says** is made up by the test, after a page has asked for the run:

```
test "an answer is on the page" {
  ...
  as ann post "/runs" { question: "What is new?" }
  as agent say ["Let me see.", "Nothing."]
  as agent end 0
  as ann get "/runs/1"
  assert text contains "Nothing." and text contains "Done"
}
```

`agent` is the name of the program here. `say` gives lines to its `heard`, and `end` with the number that it ends with calls its `ended`, with what it wrote as errors and the files that it `gives`, if you like: `as agent end 1 { errors: "no money left" }` or `as video end 0 { "out.mp4": "as text" }`. `as agent lost` ends it as when its server has stopped, and with `agent.again` in `ended` it then goes on, with parts that are numbered further. Right before that, and after it, the jobs run that are due. Both are about the oldest run of that program that has not ended.

**Rows that no form makes**, like those that a job gets from another service, are added by the test itself, before it opens a page:

```
test "the list only has what is open" {
  let ann = db.insert(User { email: "ann@example.com", password: password.hash("a long password"), name: "Ann" })?
  db.insert(Order { owner: ann.id, title: "Desk" })
  for n in range(1, 30) { db.insert(Order { owner: ann.id, title: "Old {n}", state: State.Paid }) }
  as ann post "/login" { email: "ann@example.com", password: "a long password" }
  as ann get "/orders"
  assert text contains "Desk" and not (text contains "Old 1")
}
```

- Everything from a function works there, except `return`: `let`, `var`, `if`, `for`, and calls. Of the database itself only `db.insert`, because the pages say what is there. A function that it calls can use `db.read`, `db.write`, `auth`, `clock`, `random` and `log`.
- Nobody asks there, so a row can be anyone's and have any status, without `for` or `any_owner`. A password and an email address are written as texts.
- `?` lets the test fail when there is nothing. After an insert into a table with `unique`, it is needed.
- A page has to be opened after them, and more rows can come after that. Nobody is signed in because of a row: they use the form, like `ann` here.
- **Never make a route or a setting for tests.** What is in a test is not in the program that goes online, and all the rest is.
- **Write one for every rule about who may see or change what**, with someone who may and someone who may not.

## Grammar

`{ x }` is any number of x, `[ x ]` is optional, `( a | b )` is a choice, quoted text is literal. `Name` starts uppercase, `name` lowercase. Commas between fields, choices and match arms are optional; in argument lists, `[ ]` lists and `Name { }` values they are required.

```ebnf
program   = { table | type | enum | settings | database | service | server_program | guest | visits | fn | route | job | style | test | first | "drop" "table" Name [ "as" string ] } ;
table     = "table" Name [ "as" string | "existing" string [ "in" name ] ] [ "owned" "by" ( name | "nobody" ) ]
            "{" { id | field | ( "index" | "unique" ) columns | line | "drop" "." name [ "as" string ] { "," "." name [ "as" string ] } } "}" ;
id        = "id" ":" ( "Int" | "Uuid" | "Text" | "none" ) { limit } [ "as" string ] ;    (* only when it is not a number called `id` *)
line      = may { "," may } "by" who [ "where" expr ] ;
who       = "everyone" | "signed_in" | "User" | Name "." name | "." name [ "to" ( "read" [ names ] | "change" [ names ] ) ] ;    (* after "User" there is a "where" *)
may       = "read" [ names ] | "change" names | "add" | "delete" ;
names     = "." name { "," "." name } ;
type      = "type" Name "{" { field } "}" ;
enum      = "enum" Name [ "in" "any" "order" ] "{" { Name [ "as" string ] [ "then" Name { "or" Name } ] } "}" ;
settings  = "settings" "{" { field } "}" ;
database  = "database" name "mysql" "settings" "." name ;
service   = "service" name expr [ "{" { string ":" expr } "}" ] [ "sends" "to" string ] ;    (* expr: a string without values, or settings.name *)
server_program = "program" name expr [ "{" { string ":" expr } "}" ] { "max" time | "silent" time | "input" | "terminal" | "memory" int ( "MB" | "GB" ) | "processors" int | "gives" string "max" int { "," string "max" int } | "again" int ( "time" | "times" ) } ;    (* as in service, a time is `90 minutes` or `2 hours`, and each at most once *)
guest     = "guest" name string [ "own" "address" ] [ "light" "and" "dark" ] [ "takes" kind ] [ "reaches" string { "," string } ] ;
visits    = "visits" Name "keep" int "days" ;
field     = name ":" kind { limit | "unique" | "cascade" | "in" "any" "order" | "=" expr | "as" string | "bcrypt" | "pbkdf2" } ;
limit     = ( "min" | "max" ) [ "-" ] ( int | float ) ;
kind      = ( Name | "Id" "<" Name ">" | "Decimal" "<" int ">" | "Map" "<" kind "," kind ">" | "[" kind { limit } "]" ) [ "?" ] ;
columns   = "." name [ "desc" ] { "," "." name [ "desc" ] } ;
fn        = "fn" name "(" [ name ":" kind { "," name ":" kind } ] ")" [ "->" kind ] [ uses ] block ;
job       = "job" name [ "(" [ name ":" kind { "," name ":" kind } ] ")" ] [ "every" often ] [ uses ] block ;
often     = "minute" | "hour" | int ( "minutes" | "hours" )
          | ( "day" | "weekday" | "monday" | ... | "sunday" | "month" "on" "day" int ) "at" expr "in" expr ;
uses      = "uses" effect { "," effect } ;
route     = "route" METHOD path { access | input | uses | "work" | "limit" int "per" ( "minute" | "hour" | "day" ) } block ;
path      = '"' { "/" ( text | "{" name ":" kind { limit } "}" ) } '"' ;  (* a kind here is Id<Name>, Int or Text, or [Text] at the end *)
access    = "access" ( "public" [ "(" name ")" ] | "signed_in" "(" name ")" [ "when" expr ] | "signed_by" "(" ( name | string [ "," string ] ) "," expr ")" ) ;
input     = ( "query" | "form" | "body" ) ( Name | "{" { field } "}" ) ;
style     = "style" '"""' css '"""' ;
first     = "first_rows" "{" { statement } "}" ;    (* no `return` *)
test      = "test" string "{" [ "first_rows" ] { "assert" expr | statement
            | "as" name ( "get" | "post" | "put" | "patch" | "delete" ) expr [ "{" [ sent { "," sent } ] "}" ]
            | "as" name "say" expr
            | "as" name "end" expr [ "{" sent { "," sent } "}" ]
            | "as" name "lost" } "}" ;    (* the statement is no `return`, and `say`, `end` and `lost` are for a `program` *)
sent      = ( name | string ) ":" expr ;

block     = "{" { statement } "}" ;
statement = ( "let" | "var" ) name [ ":" kind ] "=" expr
          | "let" name "=" ( rows [ "where" expr ] | name "where" expr )  (* a name for rows, which a query then starts with *)
          | name "=" expr
          | "if" cond block { "else" "if" cond block } [ "else" block ]
          | "for" turns block
          | "return" [ expr ]
          | expr ;
turns     = name [ "," name ] "in" expr ;
cond      = expr | "let" name "=" expr ;

(* loosest first *)
expr      = and { "or" and } ;
and       = compare { "and" compare } ;
compare   = "not" compare | default [ ( "==" | "!=" | "<" | "<=" | ">" | ">=" | "in" | "contains" ) default ] ;
default   = sum [ "??" default ] ;
sum       = product { ( "+" | "-" ) product } ;
product   = unary { ( "*" | "/" | "%" ) unary } ;
unary     = "-" unary | value { "." name | "(" [ expr { "," expr } ] ")" | "?" } ;
value     = int | float | string | "true" | "false" | "none" | name | Name "." Name | Name ".all()"
          | "(" expr ")" | "[" [ expr { "," expr } ] "]"
          | "[" expr "for" turns { "for" turns } [ "if" expr ] [ "order" key { "," key } ] [ "group" expr ] "]"
          | "{" [ expr ":" expr { "," expr ":" expr } ] "}" | "{" expr ":" expr "for" turns { "for" turns } [ "if" expr ] "}"
          | ( "all" | "any" ) "(" expr "for" turns { "for" turns } [ "if" expr ] ")"
          | Name "{" [ name ":" expr { "," name ":" expr } ] "}"
          | choice
          | "match" expr "{" { ( Name "." Name | "else" ) "=>" expr } "}"
          | query | html | xml ;
choice    = "if" cond "{" expr "}" "else" ( "{" expr "}" | choice ) ;
key       = expr [ "desc" ] ;
string    = '"' { text | "{" expr "}" } '"' | '"""' text '"""' ;

(* the parts of a query come in this order *)
query     = "db." name "(" ( rows | name ) [ expr ]
            [ [ "into" Name ] "{" name ":" expr { "," name ":" expr } "}" ]
            [ "where" expr ] [ "set" change { "," change } ]
            [ "order" way [ "desc" ] { "," way [ "desc" ] } ] [ "limit" expr ] [ "offset" expr [ "max" int ] ] [ "lock" ] ")" ;
rows      = Name [ "any_owner" | [ "for" ( name | "everyone" ) ] [ "with" expr ] [ "to" ( "change" | "delete" ) ] ] ;
way       = "." name { "." name } ;                                        (* a column, or one of the row that a column points to *)
change    = way "=" expr ;
(* inside where, set, into and totals, a value can also be a way. A total starts with one, a number, `-` or `(` *)

html      = "<" tag { attr } ">" { content } "</" tag ">" | "<" tag { attr } "/>" | "<>" { content } "</>" ;
attr      = attrname [ "=" ( string | "{" expr "}" ) ] ;
content   = text | html | "{" node "}" ;
xml       = html ;     (* inside xml(...), in a function that returns Xml, and after `let x: Xml =`. Names can also have `:`, `.` and `_` *)
node      = "for" turns "{" { html | node } "}"
          | "if" cond "{" { html | node } "}" [ "else" ( "{" { html | node } "}" | node ) ]
          | expr ;
```

## Not in the language yet

Scripts of your own in the page itself (only in a cage), messages that arrive when the page is closed, packages. Tables of its own in another database than Postgres, and other programs' tables anywhere but in Postgres, MySQL and MariaDB.
