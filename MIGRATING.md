# Moving an app to OPlang

How to rewrite an app that was made with another language or framework, and what to watch out for. The plan, the order of work and the comparing are the same for all of them. What takes the place of what is there for [Laravel](#laravel), [Node](#node) and [Vue](#vue) so far, and others can get a part of their own next to those.

Most of it comes from one real move: a dashboard made with Laravel 12, Inertia, Vue 3 and Tailwind, written again in OPlang by AI. It has 11 pages, most of them with filters and figures, and jobs that fetch rows from two other services. So far it runs on one computer, and not on a server.

That dashboard has no accounts, uploads, mail or payments. So what this page says about those comes from [GUIDE.md](GUIDE.md) or from a small trial, and says so. If you move an app that has them, please tell us what was different.

The part about [Node](#node), and the one about [files](#from-files-and-sqlite), come from a second move that is still going on: a server in TypeScript with Hono and Vue. It has accounts, asks other services every minute, starts an agent for the command line, and keeps what it knows in JSON files, SQLite and memory. All its pages and jobs are there now in OPlang 0.4.0. It runs on one computer and not on a server, the old one still does the work, and the two have not been compared yet.

[BEST_PRACTICES.md](BEST_PRACTICES.md#if-you-have-the-app-already-in-another-language-or-framework) says how to decide whether an app fits, and [GUIDE.md](GUIDE.md) has the language.

## The short version

1. **It is a rewrite, page by page.** Nothing translates the old code. The old app is the description of what you want.
2. **Write the plan down first,** in a file next to the program: what each page shows, what each figure means, what is left out, and what is different on purpose. An AI that starts again tomorrow reads that file, and so do you.
3. **Keep the old app and its database** until the new one has shown the same figures for the same days.
4. **Compare numbers, and not only pages.** That is what finds the mistakes, also those of the old app.

## Laravel

| There | Here |
| --- | --- |
| A migration, a model, `$casts`, `$fillable` | One `table`. `migrate` makes and changes it, and `oplang run` does that by itself. There is no `down()` |
| A seeder for what every site needs, like `RolesSeeder` | `first_rows`. Made-up rows from a factory belong in a test |
| `belongsTo`, `with('author')` | `Id<User>`, and `.author.name` in the query. A query inside a loop is refused |
| `Order::where(...)->paginate()` | `db.all(Order where ... order ... limit 50)`. Every list has a limit |
| `selectRaw`, `groupBy`, `DB::raw` | `db.count`, `db.sum` and `db.group`. For a figure that these cannot make, work it out when the row is saved, and keep it in a column |
| `routes/web.php` and a controller | A `route`, with its query, its rules and its page in one place |
| `Route::patch`, `Route::delete` for a form | `route POST "/orders/{id: Id<Order>}/delete"`. A form on a page only knows `get` and `post` |
| `FormRequest`, `$request->validate()` | The types behind `form` and `query`, such as `Text min 1 max 255` |
| `auth` middleware, policies, gates | `access` on the route, and `owned by` or `read by` in the table |
| A service class | Functions. Those without `uses` can be tested by themselves |
| `Http::withToken(...)` | A `service`, with a `type` for the answer |
| A queued job, `$tries`, Horizon, Redis | A `job`, `jobs.start(...)` and `try_later(...)`. They wait in Postgres, so there is nothing else to run |
| `Schedule`, cron | `job clean_up every day at time_of_day("03:00") in zone("Europe/Paris")` |
| An artisan command | There are none. A button and a `POST` route, or a job with `every` |
| `Cache::remember` for a page or a list | Nothing to write. The server keeps what is the same for everyone, until something in its tables changes |
| `Cache::put` for how far a job is | A small table, and `live` on the part of the page that shows it |
| `DB::transaction` | Nothing to write. A route that is not a `GET` is one transaction, and so is a job |
| `config()`, `.env` | `settings`. `RATES_URL` becomes `APP_RATES_URL` |
| Factories, `RefreshDatabase` | `db.insert` in a `test`. Each one starts with an empty database |
| A package from Composer | What OPlang has, a call to another service, or your own functions |

**What Eloquent does without being asked does not come along.** Go through the models for soft deletes, global scopes, observers, `$appends`, accessors and encrypted casts. In OPlang, each of them is something that you write down: a condition in the query, a line in the table, or a step in the route.

### One page, there and here

In Laravel, this takes a migration, a model, a controller, two routes and a Vue component. Shortened:

```php
public function index(Request $request)
{
    return Inertia::render('Orders', [
        'orders' => $request->user()->orders()
            ->where('title', 'ilike', '%'.$request->q.'%')
            ->latest()->limit(50)->get(),
        'q' => $request->q,
    ]);
}

public function store(Request $request)
{
    $request->user()->orders()->create($request->validate([
        'title' => 'required|string|max:255',
        'total' => 'required|decimal:0,2|min:0|max:100000',
    ]));

    return to_route('orders');
}
```

```vue
<script setup>
const props = defineProps({ orders: Array, q: String })
const q = ref(props.q ?? '')
watch(q, debounce(v => router.get('/orders', { q: v }, { preserveState: true }), 300))
const form = useForm({ title: '', total: '' })
</script>
```

Here it is all of this:

```
enum State { Open, Paid, Cancelled }
table Order owned by user {
  user: Id<User> cascade
  title: Text max 255
  state: State = State.Open
  total: Decimal<2>
  created: Time = now
  index .user, .created desc
}

route GET "/orders" access signed_in(user) query { q: Text? max 100 } uses db.read {
  let q = query.q ?? ""
  let orders = db.all(Order for user where .title contains q order .created desc limit 50)
  return page("Orders", <main>
    <h1>Orders</h1>
    <form action="/orders" live><label>Search <input name="q" value={q}/></label></form>
    <ul id="orders" live>{for o in orders { order_line(o) }}</ul>
    <form method="post" action="/orders" live>
      <label>Title <input name="title" required maxlength="255"/></label>
      <label>Total <input name="total" type="number" step="0.01" required/></label>
      <button>Add</button>
    </form>
  </main>)
}
fn order_line(o: Order) -> Html { return <li id="o{o.id}">{o.title}: {o.total}</li> }

route POST "/orders"
  access signed_in(user)
  form { title: Text min 1 max 255, total: Decimal<2> min 0 max 100_000 }
  uses db.write
{
  db.insert(Order { user: user.id, title: form.title, total: form.total })
  return redirect("/orders")
}
```

`for user` takes the place of `$request->user()->orders()`. Whoever leaves it out gets an error, and not the orders of everyone. (It also needs `table User` and the `/login` routes from the guide.)

### A job that asks another service

```
settings { rates_url: Text rates_key: SecretKey }
service rates settings.rates_url { "authorization": "Bearer {settings.rates_key}" }

type RateAnswer { code: Text, value: Float }
table Rate { code: Text max 3 unique value: Float seen: Time }

job fetch_rates every day at time_of_day("03:00") in zone("Europe/Paris") uses jobs {
  for code in ["EUR", "GBP"] { jobs.start(fetch_rate(code)) }
}
job fetch_rate(code: Text) uses db.write, http.read, clock {
  let answer = rates.get("/rates/{code}")
  if let r = answer.read(RateAnswer) {
    if db.update(Rate where .code == code set .value = r.value, .seen = time.now()) == 0 {
      if db.insert(Rate { code: code, value: r.value, seen: time.now() }).is_none() { return try_later("someone else added it") }
    }
    return
  }
  return try_later("the rates did not come")
}
```

**One call in each job.** In Laravel, one long job can walk through a thousand pages. Here, a job makes one call, saves what came out of it, and starts the next one. Then an error only repeats one step, people can see how far it is, and the work can be stopped in between.

## Node

All of this is from an app that runs now, on one computer. Its jobs look for work every minute, but have not worked through a busy week yet.

| There | Here |
| --- | --- |
| Express, Hono or Fastify, and its middleware | A `route`, with `access`, its fields and its page in one place |
| `zod` or `joi` | The types behind `form`, `query` and `body` |
| A session in a JWT, with `jose` or `jsonwebtoken` | `auth.login`. The session is a row in the database, so it can be ended at once, and there is no key to sign with |
| `bcrypt.compare` | `password: Password bcrypt`, and the old hashes stay good. We tried it with cost 12 |
| `if (!user.active)` in a middleware | `read by User where .active` in each table, and a look before `auth.login`. So someone who is switched off also sees nothing with a session that is still open |
| `process.env`, `dotenv` | `settings`. The program does not start without what it needs |
| `setInterval` that looks for work | `job look every minute`. That is the shortest time there is |
| A `Set` or a `Map` in memory for what is going on | Rows with a state, `unique` and `lock`. Then it is also right after a restart |
| A queue with a limit in memory | Count the rows that are under way, after taking a `lock` on the one row with the limit |
| Server sent events, WebSocket, asking every few seconds | `live` and an `id` on the part that changes |
| `fetch` | A `service`. It gives up after 10 seconds, also where the old code would have waited for minutes |
| `child_process.spawn` | A `program`, see below |
| Reading and writing files, `fs` | There is none of that. What the app knows goes into tables, and uploads into a column with a `File`. What has to work with files stays in a script that a `program` starts. It can get a file from a column, and give one back with `gives` |
| A package from npm | What OPlang has, a call to another service, your own functions, or a script that a `program` starts |

### What starts programs, or needs files

**Look for `child_process` and `fs` before you plan anything else.** They decide how much of the app can move. In ours, it was about 5,800 lines that work with git, files and an agent for the command line. Those stay scripts in Node, which do one thing and then end. All that decides something, and all that is kept, moves.

Shortened, this is how the two meet. The script is started by the worker, gets its work as arguments, and prints lines:

```
settings { session_path: Text, session_key: SecretKey, home: Text }
program session settings.session_path { "SESSION_KEY": "{settings.session_key}", "HOME": "{settings.home}", "PATH": "/usr/local/bin:/usr/bin:/bin" } max 60 minutes silent 30 minutes

enum RunState { Queued then Running, Running then Done or Failed, Done, Failed }
table Run {
  branch: Text max 250
  state: RunState = RunState.Queued
  read by User where .active
}
table Output { run: Id<Run> cascade part: Int lines: [Text] unique .run, .part read by User where .active }

route POST "/runs" access signed_in(user) when user.active and user.admin form { branch: Text min 1 max 250 } uses db.write, jobs {
  let r = db.insert(Run { branch: form.branch })
  jobs.start(begin(r.id))
  return redirect("/")
}
job begin(id: Id<Run>) uses db.read, db.write, programs {
  let r = db.one(Run any_owner where .id == id)?
  session.start(r.id, ["--branch={r.branch}"], heard, ended)
  db.update(Run any_owner where .id == id and .state == RunState.Queued set .state = RunState.Running)
}
job heard(id: Id<Run>, part: Int, lines: [Text]) uses db.write {
  db.insert(Output any_owner { run: id, part: part, lines: lines })?
}
job ended(id: Id<Run>, how: Ended) uses db.write {
  let state = if how.ok() { RunState.Done } else { RunState.Failed }
  db.update(Run any_owner where .id == id and .state == RunState.Running set .state = state)
}
```

(It also needs `table User` with `active` and `admin`, and the `/login` routes from the guide.)

- **Decide about accounts first.** Our plan was an app without any, because it only runs on one computer. But a `public` route cannot start, stop or answer a program (`OP510`), also not through a job. We found that out after the plan was done, and it changes every route and every table. So an app that starts programs has accounts from its first day, and one is enough.
- **The script gets nothing by itself.** Its environment is only what stands in the braces, and it starts in an empty folder of its own, which is removed when it ends. The agent needed `HOME` and `PATH`. What has to stay, like a checkout, goes to a fixed place outside of that folder.
- **Let the script check what it gets** as if a stranger had sent it: names of repositories against a list of its own, and no paths. And start other programs from it with `execFile` and a list, never with a line for a shell.
- **Print short lines** that say what they are, such as `tool Read` or `say Done`, and not the raw JSON of an agent. After 10 MB or 200,000 lines, a run is ended.
- **Say whether a lost run may go on.** When the worker is gone, `ended` comes with `how.lost()`, for us after about a minute. OPlang starts nothing twice by itself, because it cannot know whether that is safe. If it is, write `again 2 times` behind the `program`, and begin `ended` with `if session.again(how, id, ["--resume={id}"], heard, ended) { return }`. That job then also needs `uses programs`, and the script has to know what it has done already. The guide has [more about it](GUIDE.md#going-on-after-a-server-that-stopped). We first did this ourselves, with a new row for each try, and took that out again: now it stays one run, with its output in order.
- **A token that is good for an hour comes from a function.** Write its name in the environment, like `"GH_TOKEN": hub_token`, and the worker calls it just before each start. The guide has [an example with an app of GitHub](GUIDE.md#a-token-for-each-start). A `PrivateKey` itself never goes to a program (`OP302`), but that function can sign with it.
- **Let the script use the old modules.** Ours is a small file that reads the arguments and calls what was there for git and the agent. Look at what those modules do as soon as they are loaded: ours made folders and wrote to the old files. A switch in the environment turns that off.
- **Pass on the signal to stop.** `session.stop(id)` ends the script, and the script has to end what it started. Ours listens for `SIGTERM`, ends the agent, and leaves about two seconds later.
- **Give results a word of their own.** Ours prints `meta cost 0.12` or `meta outcome waiting` between its other lines. `heard` puts those into columns of the run, and only the other lines are kept as output.
- **`ended` can come before the last `heard`.** So do not decide in `ended` what comes next. Keep `how.parts()`, and let a job that looks again every 2 seconds wait until that many parts are there, with a limit.
- **Make a new row for a run that goes on after an answer, or for one more try,** with a link to the one before, instead of setting the old row back. Then each has its own output, time and cost. A run whose worker was lost stays the same row, with `again`. We killed the worker in the middle of one, and it went on by itself about a minute later.
- **Look at what the agent counts.** For a session that goes on from another, ours gave the cost since the start of the first one. Added up, that counts the first part twice. When a lost run goes on with `again`, it is the other way around: counting from the second start leaves out the first part. So ours prints at its first start what was used until then, `heard` saves that, and `again` hands it back as an argument.
- **With Docker Desktop, `oplang run --programs` does not see the scripts on your computer.** It says so at its start. `oplang build -o app`, and then `./app migrate`, `./app serve` and `./app work` next to each other, do. The file cannot be replaced while it runs, so build under another name and then move it.
- **The pages can be updated while a program runs.** We ended `serve` with `kill -9` in the middle of a run, and none of its 100 lines was missing. `work` is what has to go on.
- **Tests can play the script.** `as session say ["meta outcome waiting"]` and then `as session end 0` go through `heard` and `ended` without starting anything. So the whole way, from the button to what follows after the run, has tests that take no agent and cost nothing. What they do not show is whether the script really prints those lines, so start it for real a few times too.

### Jobs that ask, decide and write

- **One table for all that is written to other services,** and one job that sends it. Pages and jobs only add a row. That job is the one place that looks at a setting like `dry_run`, and then it notes what it would have sent. So the whole app can run on real data before it changes anything.
- **Decide in functions without effects,** which get all that they need and give back the reason why something is left alone, or `none`. Tests can go through all the cases there, which is much harder in a job that also asks another service. Keep the order of the checks, since the first reason is the one that people read.
- **Give those functions a `type` of their own, and not the row.** A test cannot make up a row: `Run { ... }` outside of `db.insert` is an error (`OP403`). With `type Facts { ... }`, each case is one line.
- **Keep the newest reason for each thing** in a table with a page. The old app had it in its log, and nobody looked there.
- **Look before a second try.** A job that failed is tried again, and so can write the same comment twice. Ours first reads the comments that are there, and takes "it was there already" for done.
- **An empty list of filters takes nothing, and not everything.** Someone who has not filled in the settings yet does not want the app to start on all that there is. Check it before asking, and again on each answer.
- **A query in a loop is an error** (`OP402`), also when it is in a function that the loop calls. Load what the function needs before the loop and hand it over.
- **An `x?` in the middle of a job ends it without an error that anyone sees on a page.** We wrote `person(t.assignee)?.name.first(200)` in a list, and the job ended at the first ticket without a person. Use `if let` for what may be missing, and keep `?` for what has to be there.
- **GraphQL answers with holes.** Where a token may not read something, GitHub gives status 200 and a `null` in a list. Then `answer.read` gives nothing at all. Ask again without that part, with `@include(if: $checks)`.
- **Ask for less at a time.** A call ends after 10 seconds, and a large question to GraphQL can take longer. 20 pull requests with all their comments took 7, so we ask for 10 and then for the next page.
- **Say when the other service did not answer.** With `?` on an answer, a page says "not found" when the service is only down. Look at `status()`, and show why.
- **Figures over more than 10,000 rows** are for `db.sum`, `db.count` and `db.group`. `db.all` never gives more than that, so a sum over its list would be too small without saying so.

## Vue

The guide has [a table with what takes the place of what](GUIDE.md#coming-from-react-vue-or-plain-javascript). This is what we learned on top of that:

| There | What we did |
| --- | --- |
| Filters, tabs and sorting in `ref`s | All of it is in the address, so a view can be sent to someone as a link. The filters are in a `<form live>`. Sorting and tabs are links that carry the filters along |
| Endless scrolling with `IntersectionObserver` | A link "Show more", which raises a number in the address, up to a limit |
| Panels that open when the mouse is over something | A button with `popovertarget`. They open on a click, which also works on a phone and with a keyboard. A short hint can stay on hover, with CSS alone |
| A select with a search field | A `popover` with a `<form live>` and a list of links. Or an `<input list="...">` with a `<datalist>` |
| Asking every two seconds how far a job is | `live` and an `id` on the list. What a job saves shows up by itself |
| Dragging cards between columns | `sortable="cards"` on each list, all in one `<form live>`. The route gets one long list, so each column starts with a hidden input that names it. The route then knows where each card is now, and takes only names that it knows |
| `navigator.clipboard` behind a button, "running for 3:12", `toLocaleString()` | `copy` on a button, and `<time since={...}>` and `<time local={...}>` |
| One form with many buttons, where Vue called a function for each | Enter in a field presses the first button of the form. For us that was the one that deletes a row. So the first button is now a hidden one that saves, or one that the route answers by doing nothing |
| Icons of `lucide-vue-next` | A function that returns the `<svg>`, with `currentColor`. Its license comes along when you copy it |
| Chart.js | First try `/_op/chart.js`, which comes with OPlang. To keep the exact look of the old charts, we put the file of Chart.js into `public`, with its license, and wrote a small script for a `guest` |
| Whether a browser remembers the theme | A cookie that a `POST` route sets |

A script in a `guest` is not a module, so it has no `import` and no `await` outside of a function: `op.load("/chart.js").then(() => op.start(draw))`.

## CSS

- **Tailwind does not come along, and neither does a build step.** Styles are plain CSS in a `style` block, and there are no `style` attributes. Look up what the classes in use stand for, and write those values. That was less than it seemed: about 200 lines for the whole dashboard.
- **To keep the exact look, Tailwind can stay as a tool.** In a second app the pages had to look the same as before, so we kept the class names. A small Node script runs Tailwind over the `.opl` files and writes the result as a `style` block into a file of its own, which is committed. Run it again after using a class that no page had before. It was about 50 kB.
- **Tabs, pills and "Read more" need no script.** A hidden radio button or checkbox keeps the state, and `has-[:checked]`, `group-has-[...]` and `peer-checked` of Tailwind, or `:has(:checked)` in plain CSS, show what belongs to it.
- **Make the colors variables** at the top: `--page`, `--line`, `--text`, `--brand`. A dark theme is then one more list of values. Put `color-scheme` next to them, because the fields of the browser and the chart of OPlang go by that.
- **Nothing keeps a style inside of its component.** With Tailwind or `<style scoped>`, you never had to think about that. Our rule for `nav`, meant for the menu at the side, also made the tabs on another page as tall as the window. So begin each rule with where it belongs: `.app > nav`, and not `nav`.

## What people have saved

Decide this early, because it decides what the tables look like.

| Way | When it fits |
| --- | --- |
| **Fetch it again** from where it came from | The rows are a copy of another service. We did this for most of ours |
| **Leave it in the tables of Laravel**, with `table Order existing "orders"` | Both apps run next to each other for a while, or something else uses that database too |
| **Copy it once** into new tables | The new tables are different. We did this for what people had entered by hand |

**Before you count on fetching it again, look whether it is all still there.** For us, some of the rows had moved to another system in the meantime, without their history. Only the old database still had that.

**For the second way,** `./oplang tables <folder>` prints the tables that are in the database already as OPlang, and changes nothing. Take over what the program needs, and add who may read and change what. It leaves out columns that sound like a secret.

**The second way,** tried with OPlang 0.2.1-preview.10 on a small Postgres 17 database with the usual tables of Laravel:

```
table User existing "users" {
  name: Text max 255
  email: Email unique
  password: Password bcrypt
}
table Order existing "orders" owned by user {
  user: Id<User> as "user_id"
  title: Text max 255
  state: State = State.Open
  total: Decimal<2>
  created: Time? as "created_at"
  updated: Time? as "updated_at"
  index .user
}
enum State { Open as "open", Paid as "paid", Cancelled as "cancelled" }
```

People sign in with the password that they have, because `bcrypt` is what Laravel uses. They have to sign in once more, since the sessions are not shared. OPlang adds a table `op_session` for its own, and leaves those of Laravel as they are. Know these three things:

- `created_at` and `updated_at` can be empty in Laravel, so they are `Time?`. Nothing fills them in by itself, so give them a value in each insert and update.
- A row with `deleted_at` is still a row. If the model has `SoftDeletes`, add `deleted: Time? as "deleted_at"`, and ask for `.deleted == none` in every query.
- Make a backup first, and try it with a copy.

### From files and SQLite

A program in OPlang reads no files, so a script in the old language brings the rows over, while it still has the functions that read them. Run `migrate` first, and let the script write into the tables that it has made.

**What the tables look like from outside:** names are in small letters, with `_` between the words. A choice is text, the way that it is written outside of the code. A list of texts or numbers is an array of Postgres, a `type` or a list of them is `jsonb`, a link is the number of the other row, and `User` is `"user"`, in quotes. Defaults are only for rows that the program adds, so give every column a value.

- **Keep the old id** in a column of its own, like `old_code: Text? max 100 unique`, and use `on conflict (old_code) do update`. Then the script can run again on the day of the switch, and old links can still be followed.
- **All of it in one transaction,** which ends with a comparison: how many rows of each kind, and the sum of what is money. If that is not right, nothing was changed.
- **Say what was left out, and why.** Ours lists each kind of row with how many it read and wrote.
- **Stop at a damaged file.** The old app took one for an empty one. A script that uses its functions does the same, and brings over nothing without saying so.
- **Let what runs by itself arrive switched off,** whatever the old settings say. Otherwise both apps do the same work.
- **Look for keys.** Settings in a file often have one in them, and so does the output of programs. They do not belong in a table.
- Write addresses for signing in with small letters, or nobody finds that account. Take the character NUL out of texts, because Postgres refuses it. Send money as text with a fixed number of decimals.
- Open pages do not notice what a script writes, so load them again.

## The order that we would take again

Each step ended with `oplang check`, `oplang test`, and a look at `oplang explain`.

| Step | Done when |
| --- | --- |
| 1. The plan: pages, figures, rules, what is left out | A person has read it |
| 2. Settings, tables, the frame of the pages, the theme | `migrate` runs on an empty database |
| 3. Jobs that bring the rows in, and a page that shows how far they are | A small part comes in twice, and the second time only brings what is new |
| 4. The pages on which people enter something | It is saved, and someone who may not do it is refused |
| 5. The pages that show figures, one at a time | The figures are those of the old app |
| 6. The look, page by page | Both are open next to each other, in light and dark, wide and narrow |
| 7. The whole of the real data | The counts are those of the source |

## Comparing the figures

- **Give both the same rows.** Run the queries of the old app on the data of the new one, or let both fetch the same made up data. Otherwise you compare two different days.
- **Compare every figure for several periods,** with a script. We had 223 of them on the pages of one part, in each of three periods. Looking at a few by eye would not have found the ones that were off.
- **Expect to find mistakes in the old app.** We found six. These are the kinds to look for:
  - A sum over a `join`, which counts a row once for each row that hangs on it
  - A range that ends on a day at 00:00, and so leaves out that whole day
  - A comparison with `NULL` in SQL, which is neither true nor false, so the row silently drops out
  - The same figure on two pages, with two different rules
  - A filter that one of the figures on a page does not follow
- **Let a person decide for each one** whether to keep it or repair it, and write that into the plan. Otherwise someone finds a different number later, and nobody knows which one is right.

## What went wrong for us

| What happened | What to do |
| --- | --- |
| Rows came in before the row that they belong to, and stayed without it, because both were on the same page of an answer | Save all of them first, and link them after that. Test it with both orders |
| The other service stopped answering while two copies of our program were reading from it. We do not know whether that was because of us | Try it against a small made up service first. Read the real one with few jobs at a time, and `OP_JOBS` sets how many run at once |
| Reading page after page took very long, because each page says where the next one begins | If the service allows it, list only the ids first, which is quick. Then several jobs can fetch the details at the same time. That was about seven times as fast for our largest list |
| A page was only checked for status 200, and looked broken | Open every page in a browser, in a wide and a narrow window, each time that you change a style that several pages share |
| The plan said that nobody signs in, and the compiler refused that for the part that starts programs | Write the riskiest part first, as a small program with the real access rules, and only then the plan. Ours was tried with a signed route, which is allowed, so the trial did not show it |
| A form that should appear when a run asks something only came after loading the page again | Put `live` and the `id` on an element that is always there, and the `{if ...}` inside of it |
| Pages with `live` asked again all the time while a job was saving thousands of rows | Put `live` on small parts, with cheap queries. Keep how far a job is in a small table of its own |

## Before you switch the old one off

- [ ] Every page and every command of the old app is in the plan, as done, as left out, or as different on purpose.
- [ ] The figures were compared, and each difference has a reason that is written down.
- [ ] Every rule about who may do what has a test that tries it as someone who may not.
- [ ] A person has read `oplang explain`.
- [ ] Jobs that run by themselves have run at their hour, and only in one of the two apps.
- [ ] There is a backup of the old database, and someone has decided how long it is kept.

As long as the [README](README.md) calls OPlang an early preview, that also goes for an app that you move: do not put real people's data online with it yet.
