# Using Earthdots

**English** · [简体中文](zh-CN/usage.md)

This guide walks through the app from the first start to exports. For how providers are set up, see
[Providers](providers.md); for what the scores mean, see [Methodology](methodology.md).

**Contents:** [Start](#start) · [The first minute](#the-first-minute) · [The screen](#the-screen) ·
[Starting a run](#starting-a-run) · [While a run is going](#while-a-run-is-going) ·
[When a run ends](#when-a-run-ends) · [Reading the maps](#reading-the-maps) ·
[Comparing models](#comparing-models) · [Replay and export](#replay-and-export) ·
[Cost and time](#cost-and-time) · [Settings](#settings) · [Troubleshooting](#troubleshooting)

## Start

```bash
uvx earthdots            # or: pipx run earthdots
```

The app starts a small server on your machine and opens <http://127.0.0.1:8765> in your browser. Stop it
with `Ctrl+C`; a run in progress is paused and its answers are saved first.

| Flag | Effect |
| --- | --- |
| `--port 9000` | Use another port. The default is 8765. |
| `--data-dir PATH` | Keep runs and providers in this directory. |
| `--no-open` | Do not open the browser. |
| `--version` | Print the version and exit. |

## The first minute

<img src="images/welcome.png" width="820" alt="The welcome screen, with buttons to run the simulation or add a provider">

On a fresh install you are offered two ways in.

**Run the simulation** starts a full 2° run against a built-in simulator. It answers from the ground truth
with a little noise, sends nothing over the network and spends no tokens. It is the quickest way to see
what a run looks like, and its results are labelled *Simulation* everywhere so they cannot be mistaken for
a model.

**Add a provider** opens the provider form. Once a provider is saved you can evaluate real models.

## The screen

Everything happens on one screen.

- **Three maps.** The large map is what the model answered. Below it are the ground truth and a difference
  map that marks the coordinates the model got wrong.
- **The tag in the top right corner** shows the model you are looking at. Click it to switch between models
  with completed runs. Its three buttons open the comparison view, the run history and the new-run panel.
- **The line under the large map** shows the model name and its accuracy on the left, and the run's
  statistics and controls on the right.
- **EN / 中文** in the bottom left corner switches the language.

The app remembers the language, the run you were viewing and the settings of your last run.

## Starting a run

Click **+** in the corner tag to open the new-run panel.

<img src="images/new-run.png" width="380" alt="The new-run panel with provider, model, grid, points, concurrency and advanced settings">

| Setting | Meaning |
| --- | --- |
| **Provider** | Where requests go. *Simulation* is always available. The gear button opens provider management. |
| **Model** | The model ID to send. Focus the field to load the provider's model list, or type any ID. |
| **Test** | Sends one real request with this run's settings and reports whether the answer was valid. Use it before a long run. |
| **Grid** | Spacing between coordinates: 10°, 5°, 2° or 1°, which is 648, 2,592, 16,200 or 64,800 points. |
| **Points** | *All* asks every coordinate of the grid once. A number asks that many, chosen at random. |
| **Concurrency** | How many requests may be in flight at once, from 1 to 100. It changes speed, never the questions. |

**Advanced** holds three more settings for real runs.

| Setting | Meaning |
| --- | --- |
| **Temperature** | Sent with every request; 1 by default. Leave the field empty to omit the parameter for models that reject it. |
| **Auto retries** | How many times a failed point is asked again automatically, 0 to 3. The default is 2. |
| **Extra request parameters** | A JSON object merged into every request, for example to switch thinking off. It starts from the provider's defaults. |

**Start run** shows how many real requests are about to be sent and asks you to confirm. Simulations start
at once.

Only one run can be active at a time. To start another, pause the current one first. A test counts as a run
for this purpose, so tests are unavailable while a run is going.

### Which grid to choose

Use 10° to check that a model and its settings work: 648 requests are enough to see whether answers come
back valid and roughly what the world looks like. Use 2° for results you want to keep or compare; it is the
resolution of the original experiment and of every map in the README. 1° is four times the cost of 2° for
a finer picture.

A sample (*Points* set to a number) estimates accuracy cheaply, but the map stays sparse, and a model shows
up in the comparison view with its finest *complete* grid when it has one.

## While a run is going

The world fills in at random, so you see the whole picture forming from the first seconds.

- The ribbon above the large map is the progress bar. It shows the percentage done and, after a `×`, the
  number of points that have failed so far.
- The statistics read: points processed, speed over the last ten seconds, estimated time remaining, and
  tokens reported by the provider. `+ ?` after the token count means some requests did not report their
  usage, which happens when a request times out. Such requests may still have been billed.
- **Pause** stops sending new requests at once, waits for the ones in flight to come back and saves them.
  **Resume** carries on with the coordinates that have not been asked yet.

You can close the tab, reload the page or look at other runs while one is going. It keeps running in the
background until it finishes or you stop the app.

### Failures and retries

A request can fail in two ways.

- An **error** means no usable reply: a network failure, a timeout or an HTTP error from the provider.
- An **invalid** answer means the model replied with something other than `Land` or `Water`.

Rate limits, timeouts, server errors and invalid answers are retried automatically with increasing delays,
honouring a `Retry-After` header when the provider sends one. Errors that a retry cannot fix, such as a
wrong key, a missing model or an exhausted balance, are not retried.

When a point ends in an error, at once or after its retries, the run **pauses itself**. Errors usually have
a cause that affects every request, and stopping early saves you from paying for thousands of failures. Fix
the cause and press **Resume**. Invalid answers do not pause a run; they are counted and the run goes on.

### If the app stops unexpectedly

Nothing that was received is lost: every answer is written to disk before the next request is sent.
Requests that were in flight at that moment are marked *interrupted*, because their outcome is unknown and
they may have been billed. The run comes back paused, and Earthdots does not send those requests again on
its own. Use **Retry failed points** if you want them asked again.

## When a run ends

A run ends in one of two states.

- **Completed**: every point has a valid answer.
- **Needs attention**: every point was processed, but some failed.

**Retry failed points** (the circular arrows, shown with the number of failures) asks each failed point
exactly once more. It never repeats a point that already has a valid answer. You can press it again if some
points still fail.

A model is listed in the corner tag and offered for comparison once it has a completed run. A run that
needs attention stays in the history, where you can open it, retry it or export it.

Accuracy is always computed over valid answers only, so read it together with the number of failures. See
[Methodology](methodology.md#scores).

## Reading the maps

Each dot is one coordinate, the centre of its grid cell.

| Dot | Meaning |
| --- | --- |
| Large and dark | Land |
| Small and light | Water |
| Mid-grey | The point failed |
| Red, on the difference map | The answer does not match the ground truth |
| Empty | Not asked yet, or waiting for a reply |

Move the pointer over any map to see the coordinates and the answer there; the same coordinate is marked on
the other two maps. The icon in the tooltip is green when the answer was right and red when it was wrong.

**Click a dot** to open the request behind it: the exact request body that was sent, the raw response, the
HTTP status and which attempt it was. This is the place to look when a point is invalid and you want to
know what the model actually said.

Hover over the accuracy figure to see balanced accuracy, area-weighted accuracy and the recall for land and
for water.

## Comparing models

Click the grid button in the corner tag to enter the comparison view, then tick up to nine models.

- The maps are ordered from the lowest accuracy to the highest.
- Moving the pointer over one map marks the same coordinate on all of them.
- The download button in the bottom left corner exports the whole sheet as a PNG.

Each model is represented by its finest completed full grid. If it only has completed samples, the most
recent one is used, and the ring next to its name shows how much of the grid that covers.

## Replay and export

These controls appear under the large map when a run has ended.

- **Replay** (the counter-clockwise arrow) draws the run again in the order the requests were made, in
  about twelve seconds. Pause it or drag the slider to any moment. Replay reads saved answers and sends no
  requests.
- **Export PNG** saves the screen as an image without the controls.
- **Export JSONL** (the braces) downloads the whole run: one line describing the run and its scores, then
  one line per request with the request body, the raw response, the response headers, the HTTP status and
  timestamps. Every attempt is included, failed ones too. API keys are never part of it. The format is
  described in [Architecture](architecture.md#jsonl-export).

The clock button in the corner tag opens the **history** of the 100 most recent runs. Open a run by
clicking it; delete one with the bin icon and a confirmation. A run that is still going has to be paused
before it can be deleted.

## Cost and time

Each coordinate is one request, so the grid decides the bill.

| Grid | Requests | Tokens at about 52 per request |
| --- | ---: | ---: |
| 10° | 648 | 34 thousand |
| 5° | 2,592 | 135 thousand |
| 2° | 16,200 | 0.85 million |
| 1° | 64,800 | 3.4 million |

Fifty-two tokens per request is what the prompt and a one-word answer came to with a chat model whose
thinking was switched off. In our full 2° runs of nine such models the total ranged from 0.68 to 1.06
million tokens. A model that reasons before answering can spend many times that, which is the main reason
to switch thinking off or keep it low. The amount actually used is whatever the provider reports, and the
interface shows it as the run goes.

Speed is a matter of concurrency and of your provider's rate limits. As a reference, one model answered
2.6 points per second with one request at a time and 25.8 with ten; full 2° runs took between about three
and ten minutes at concurrency 20 to 100. If you see many rate-limit errors, lower the concurrency. The
measurements behind these figures are in the [field notes](field-notes.md).

To make an expensive mistake impossible, set `EARTHDOTS_LIVE_POINT_LIMIT`. Earthdots then refuses any real
run larger than that number of requests.

## Settings

### Where your data lives

Runs and providers are stored in a single SQLite database, `earthdots.sqlite3`. The path is printed when the
app starts.

| System | Default data directory |
| --- | --- |
| macOS | `~/Library/Application Support/earthdots` |
| Linux | `$XDG_DATA_HOME/earthdots`, or `~/.local/share/earthdots` |
| Windows | `%LOCALAPPDATA%\earthdots` |

To back up or move your data, stop the app and copy that directory.

### Environment variables

| Variable | Effect |
| --- | --- |
| `EARTHDOTS_HOME` | The data directory. |
| `EARTHDOTS_DATABASE` | The full path of the database file. Takes precedence over `EARTHDOTS_HOME`. |
| `EARTHDOTS_LIVE_POINT_LIMIT` | The largest number of real requests a single run may send. Unset means no limit. |

`--data-dir` takes precedence over both location variables. Earthdots also reads a `.env` file from the
directory you start it in and from the data directory, which is a convenient place for provider keys; see
[`.env.example`](../.env.example). Variables that are already set in your shell win over the file.

### Coming from a checkout of version 0.1

If you start Earthdots in a directory that contains `runs/earthdots.sqlite3`, as earlier checkouts did, it
keeps using that database. Your runs are converted to the current format the first time, and the
providers they used are created for you, reading their keys from the same environment variables as before.

## Troubleshooting

**Every answer is invalid.** Click a failed dot to read the response. Usually the model explains itself,
adds punctuation or returns its reasoning in the answer. Switch thinking off through the extra request
parameters ([Providers](providers.md#reasoning-models)), and run **Test** until it passes.

**HTTP 401 or 403.** The key is wrong, or it does not belong to the base URL's region or workspace. Edit
the provider.

**HTTP 404.** The model ID does not exist for this provider, or the base URL is missing a path such as
`/v1`.

**HTTP 400 on every request.** The provider rejects a parameter. Clear the temperature field, and check the
extra request parameters.

**HTTP 429 and a run that keeps pausing.** You are over the provider's rate limit. Lower the concurrency
and resume.

**The model list does not load.** Not every service offers one. Type the model ID yourself; it works the
same.

**A local server cannot be reached.** Check the base URL, including the port and `/v1`. Requests to
`localhost` and `127.0.0.1` always bypass proxy settings; requests to other hosts follow your system's or
environment's proxy configuration.

**The port is taken.** Start with `--port` and another number.
