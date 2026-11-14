# The app

How the hirejutsu app is put together, and how to add a screen or an API route to it.

`hirejutsu ui` starts a web server on this computer and opens it in a window of its own: Microsoft
Edge or Google Chrome in app mode, with a browser profile of its own in the `app-browser` folder of
the data folder. The server is Python's standard library and the front end is plain HTML, CSS and
JavaScript modules. Nothing is built, installed or loaded from the internet.

## Where things are

| File | What it holds |
|---|---|
| `src/hirejutsu/commands/ui.py` | the `ui` command: starts the server, opens the window, stops with it |
| `src/hirejutsu/ui/server.py` | the server: the security rules, the page and its files, API requests |
| `src/hirejutsu/ui/routes.py` | the route registry: `route`, the `Request` a handler gets, the errors |
| `src/hirejutsu/ui/files.py` | the files the app wrote, by number, which are the only files it opens |
| `src/hirejutsu/ui/api/` | the API, a module for each screen: `today.py`, `jobs.py`, `shell.py` |
| `src/hirejutsu/ui/searches.py` | what a search of the web found, kept for the day |
| `src/hirejutsu/ui/window.py` | finds Edge or Chrome and opens the app window |
| `src/hirejutsu/ui/static/index.html` | the page shell: header, navigation, content |
| `src/hirejutsu/ui/static/app.js` | the list of screens, the navigation, the status area, Quit |
| `src/hirejutsu/ui/static/icons.js` | the line icons, and `enso`, the brushed ring of the seal and the scores |
| `src/hirejutsu/ui/static/palette.js` | Ctrl+K, to go to a screen or search the jobs from anywhere |
| `src/hirejutsu/ui/static/router.js` | shows the screen for the address after the `#` |
| `src/hirejutsu/ui/static/api.js` | `get` and `post`, which send the token and show errors |
| `src/hirejutsu/ui/static/parts.js` | the pieces screens are built from |
| `src/hirejutsu/ui/static/mark.js` | marking a job, the same from every screen |
| `src/hirejutsu/ui/static/screens/` | a module for each screen: `today.js`, `job.js`, `jobs.js` |
| `src/hirejutsu/ui/static/app.css` | the look |
| `src/hirejutsu/yamlfile.py` | changes keys in a YAML file people edit by hand, keeping its comments |

A request goes through `Handler.answer` in `server.py`: the checks below, then either an API route
or a file of the front end. Each request gets an `App` of its own, with its own `Store`, as SQLite
connections can't be shared between threads. The store is closed when the request is answered.

## Add an API route

Put the handler in a module in `src/hirejutsu/ui/api/`. Any module there is picked up, like the
sources.

```python
"""Companies: the career pages hirejutsu reads."""

from ...companies import load_companies
from ..routes import ApiError, Request, route


@route("GET", "/api/companies")
def companies(request: Request) -> dict:
    """The companies hirejutsu reads, for the Companies screen."""
    found = load_companies(request.app.config)
    return {"companies": [{"key": company.key, "name": company.name} for company in found]}


@route("POST", "/api/companies/<key>/star")
def star(request: Request) -> dict:
    """Alert on every new matching job at a company."""
    if not request.text("name").strip():
        raise ApiError("Name the company")
    ...
    return {}
```

- A handler gets a `Request`: `request.app` is the `App` (with `config` and `store`),
  `request.params` has the values in the path (`<int:id>` gives a number, `<key>` text),
  `request.query` the query, `request.body` the JSON object sent, and `request.text(name)` a text
  field of the body, or "" when it is missing.
- Return plain data: dicts, lists, text and numbers. It is sent as JSON. Format dates and amounts
  on the server, with the helpers the reports use, so every screen shows them the same way.
- Build the data from the modules the commands use (`store`, `ranking`, `fit`, `followups`,
  `report`), never from what a command prints. When the logic only exists in a command's printing
  code, add a small data function next to the route.
- For a mistake of the user raise `ApiError("what is wrong")`, or `NotFound` for something that is
  not there. A `HirejutsuError` from the other modules is sent as its message. Anything else is
  answered with "Something went wrong" and its trace goes to the console or log, never to the page.

## The rules a route must follow

The server only listens on 127.0.0.1 and checks every request before a route sees it:

1. The Host header is `127.0.0.1:<port>` or `localhost:<port>`, against DNS rebinding.
2. The request has the session cookie. The token in it is made at each start, comes once in the
   address the window opens, and is then kept in an HttpOnly, SameSite=Strict cookie.
3. A POST also has the token in its `X-Hirejutsu-Token` header and the app itself as its Origin.
4. No answer has CORS headers, and the page loads only the app's own files.

That keeps other sites out only if the routes do their part:

- A GET only reads. Anything that changes the database, a file or the config, or that does
  something on the PC like opening a link, is a POST. Watch for functions that write while they
  read: `followups.make_todo` notes applications that got no reply, so `today.py` calls it in a way
  that notes none.
- Don't add another way in: no route that skips the checks, no CORS headers, no token in an answer.
- Check what a request names before acting on it. `/api/open` opens only http and https links, as
  the system would also run a program given its path. A route must not read or write a file whose
  name comes from the request, and opens only a file the app wrote or chose itself, as below.
- Everything from a job post is text someone else wrote: titles, descriptions, links, reasons.
  Send it as it is and let the front end add it as text, which `h` in `parts.js` always does.
- Keep errors short and free of traces.

## Add a screen

1. Write `src/hirejutsu/ui/static/screens/<name>.js`. It exports `show`, which fills `root`:

```js
// Companies: the career pages hirejutsu reads.
import { get } from "../api.js";
import { empty, fill, head, table } from "../parts.js";

const COLUMNS = [
  ["Company", (company) => company.name],
  ["Key", (company) => company.key],
];

export async function show(root) {
  const data = await get("/api/companies");
  const list = data.companies.length ? table(COLUMNS, data.companies) : empty("No companies yet");
  fill(root, head("Companies", `${data.companies.length} companies`), list);
}
```

2. Add it to `SCREENS` in `app.js`: `["/companies", companies, "Companies", "companies"]`. The third
   part is its name in the navigation and the fourth its icon in `icons.js`. Leave both out for a
   screen that is reached from another one, like `["/jobs/:id", job]`, whose `show` gets
   `{ params: { id }, query }`. A screen in the navigation can also be reached with Ctrl+K.
3. Add its styles at the end of `app.css`, under a comment with its name.

What to know when writing one:

- `parts.js` has the pieces: `h` for elements, `fill`, `head`, `card`, `table`, `badge`, `button`,
  `empty`, `toast`, `ask` for a question in a dialog, `keys`, `linkify` and `outside` for links to
  other sites, `status` for the header, `copy` to put text on the clipboard and say so, `copyable`
  for a short text a click copies, and `draft` for a message to send with buttons to copy it. Use
  them before writing new ones.
- `h` and `fill` leave out `null`, `false` and `""` but show a number, so leave out a part with
  `list.length > 0 && part`. With `list.length && part`, an empty list shows a 0.
- `get` and `post` from `api.js` return the JSON answered. A request that fails shows why in a
  toast and throws. The router then says the screen did not load, so a screen needs no error
  handling of its own. Pass `{ quiet: true }` to show the error yourself, as `job.js` does in its
  Score and Fit cards.
- For keys, return `keys({ j: next, k: previous })` from `show`. The router calls what `show`
  returns when the screen is left, so return a function that also undoes anything else you set up.
- Never use `alert`, `confirm` or `prompt`. Results go in a `toast`, questions in `ask`.
- A button whose request writes files, like Tailor resume, is off until the answer comes, so a second
  click writes nothing twice.
- A link to another site is made with `outside` or `linkify`. It opens in the user's own browser,
  where they are signed in to job sites, not in the app window.
- Keep what the screen needs to come back to in the address, as `jobs.js` keeps its filter and
  search, so Back shows the same thing. Insights keeps its tab there too, as `#/insights?part=resume`.
- Text is short and plain, like the README.

## The look

A calm place to work through the day's jobs: stone and pine colours, Windows' own Segoe UI Variable,
and one mark of its own, the brushed ring. It is the seal beside the name and the ring each score
sits in, drawn by `enso(value)` in `icons.js`, and it draws itself once as the app opens. Keep it
for scores and the seal, so it stays the one thing that stands out.

`app.css` starts with the variables to use: `--bg`, `--side`, `--panel`, `--ink`, `--muted`,
`--faint`, `--line`, `--soft`, `--accent`, `--accent-soft` and `--danger` for colours, `--info`,
`--gold` and `--good` with their `-soft` ones for statuses, each with a dark value that follows the
system, and `--text-xs` to `--text-2xl` for sizes. Headings use `--font-display`. Spacing is in
steps of 4px. Cards and tables have a border, not a shadow; only what floats, like a dialog or a
toast, has `--shadow-float`.

A filled `primary` button is for the one main action of a screen or dialog. `button(label, onClick,
{ icon })` puts an icon from `icons.js` before the label; use one where it helps to find the button
at a glance, not on every button. Motion answers what you do, like a dialog opening, and keeps to
what changed. Every screen has to work from a full screen down to a narrow window, with the keyboard
alone, and with reduced motion.

## Tests

- `tests/uiclient.py` has `AppClient`: a running server on a test data folder and requests to it
  with the headers the app window sends. `client.get(path)` and `client.post(path, body)` return
  the JSON, and `client.send(method, path, body, Cookie=None)` sends a request with a header changed
  or left out, for the security tests.
- Test a route like `tests/test_ui_jobs.py` does, and a screen like `tests/test_ui_browser.py`:
  in headless Microsoft Edge through Playwright, skipped where either is missing. Its `page`
  fixture fails a test when the page logs an error, and no test opens a real browser window.
- `tests/test_ui_static.py` checks the front end rules: every file it names exists, nothing comes
  from the internet, no browser dialogs and no long dashes.

## Background tasks

Work that takes longer than a request, like a run, is a background task. `src/hirejutsu/ui/tasks.py` runs
one task at a time in a thread of its own, and the server keeps it in `server.tasks`, so a task goes on
when you leave the screen that started it. The routes of the Run screen, in `api/run.py`, start theirs
like this:

```python
@route("POST", "/api/run")
def run_now(request: Request) -> dict:
    """Start what hirejutsu run does."""
    return {"task": request.server.tasks.start("Run now", run).view()}


def run(app: App, task: Task) -> dict:
    """hirejutsu run, with a line for each step and what it came to as data."""
    task.say("Fetching from 14 sources")
    ...
    return {"summary": "Added 3 picks."}
```

- Starting a task is a POST, and it answers at once with the task. While one runs, starting another is
  refused with "Run now is still running. Wait for it to finish."
- The work gets the task and an `App` of its own, with a `Store` that is closed once the work is done.
  `task.say(line)` adds a line to what it has done so far. The work returns what it came to as plain
  data, with a `summary` that says it in a line.
- An error ends a task the way it ends a request: a `HirejutsuError` with its message, anything else with
  "Something went wrong" and its trace in the console or log.
- `GET /api/task` answers the task that runs, or else the last one, with its lines and what it came to.
  The last task is kept until the next one starts, and is gone when the app stops.
- A test that starts a task waits for it to end, as `tests/test_ui_run.py` does, so no task outlives
  the fakes of the test.
- A task about one job, like Fill application, starts with the job's id:
  `tasks.start("Fill application", work, job.id)`. The task then has it as `job`, and the Job screen
  of that job shows the task's steps as Run does.
- A search of the web, like reading company sites or asking Tavily, is a task, never part of a
  request, and its requests go through `app.client`, which paces them for each site. The task keeps
  what it found for the day with `save` from `src/hirejutsu/ui/searches.py`, and the screen's GET
  reads it back with `load`, so the screen shows it again without searching again.
  `api/recruiters.py` and `api/people.py` do this for the People screen.

In the front end, `tasks.js` does the rest:

- `start(path, body)` posts to the route and follows the task until it ends.
- `follow(listen)` calls `listen(task, ended)` now and each time the task changes. The app looks at a
  running task every second. `ended` is true once, when a task seen running has finished. Return what
  `follow` gives from `show`, so the screen stops listening when it is left.
- While a task runs, the header says how it goes. When it ends, a toast says what it came to and the
  window gets a `focus` event, so a screen that loads again when you come back to the window, like Today,
  shows what the task changed.
- A screen with tasks of its own, like Companies, shows the task with `progress` from `run.js` while it
  is one of its own, by its name, and turns off the buttons that start one while any task runs. When one
  of its own ends, the screen loads what it changed. Run shows any task and what it came to.

## Files the app writes

A route that writes files for you to open, like Tailor resume on the Job screen, answers each one
with a number. The page sends that number back to open it, never a path or a name:

```python
from .files import written


@route("POST", "/api/jobs/<int:id>/tailor")
def tailor_job(request: Request) -> dict:
    """Write a resume and cover note for the job."""
    paths = tailor.save(...)
    return {"files": written(request, paths), "folder": str(paths[0].parent)}
```

- `written(request, paths)` keeps each file in `server.files` and gives
  `[{"number": 1, "name": "Asha_Rao_Resume_Acme_2026-11-13.docx"}, ...]`. A file written again keeps
  its number.
- `POST /api/files/<number>/open` opens a file: a page in your browser, a `.md` or `.txt` file in your
  editor and anything else in the program the system opens it with, like Word for a `.docx`.
  `POST /api/files/<number>/folder` opens the folder it is in.
- Only the numbers the app gave out since it started open anything, so a request can't name a file of
  its own choosing. A file of yours that a screen opens, like `resume.yaml`, gets a route that opens
  just that file, like `/api/bank/open`.
- On the screen, `written(data)` in `job.js` lists the files, each opened with a click on its name, and
  a button for their folder.

## Forms and the files they change

Settings, Your details and the setup change `config.yaml` and `applicant.yaml`, files people also
edit by hand. A screen with a form works like this:

- `field(item)` in `parts.js` makes a box for a setting the server describes, `{ key, label, kind,
  value, hint, choices }`, with its label, its hint and a line under it for what is wrong.
- `changes(form)` gives only the boxes you changed, by key, and the screen posts those, so what was
  changed in the file meanwhile stays.
- The route checks every value first. When one is wrong it saves none and answers
  `{"errors": {key: message}}`, and `mistakes(form, errors)` shows each message next to its box.
- The route saves with `update_file(path, {("ranking", "top"): 10})` from `yamlfile.py`. It changes
  only the lines of those keys and keeps the comments, the order and the line endings of the file. A
  missing key is added at the end of its section. When the new text would not read back as the old
  one with just these changes, it writes nothing and says to open the file. Never write such a file
  with `yaml.dump`, which drops every comment in it.

A new user, one whose data folder has no config yet or whose resume can't be read, is sent from
Today to the setup when `GET /api/setup` says it is needed.
