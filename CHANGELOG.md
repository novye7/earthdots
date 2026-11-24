# Changelog

All notable changes to Earthdots are recorded here. The format follows
[Keep a Changelog](https://keepachangelog.com/en/1.1.0/), and the project uses
[semantic versioning](https://semver.org/). Until 1.0, a minor version may change the HTTP API.

Changes that affect what is sent to a model or how answers are scored are marked **Results**, because
results from before and after such a change should not be compared directly.

## [Unreleased]

## [0.2.0] - 2026-11-24

The first public release. Earthdots is no longer tied to one service: providers are managed in the
interface, the interface speaks English and Chinese, and the app installs and runs with one command.

### Added

- Provider management in the interface: add, edit and remove any number of providers, with presets for
  OpenAI, Anthropic, Google Gemini, OpenRouter, DeepSeek, Alibaba Bailian, Groq, Mistral, xAI, Ollama,
  LM Studio and TypeSafe System One.
- Keys stored in the local database or read from a named environment variable. The API never returns a
  key.
- Extra request parameters, set as provider defaults or per run, merged into every request.
- A temperature setting per run, which can be left empty to omit the parameter.
- A model field with suggestions from the provider's model list, following OpenAI-style and
  Anthropic-style pagination.
- English and Chinese interface, switchable at any time. Backend errors carry stable codes that the
  interface translates.
- A welcome screen with a one-click simulation, so the app can be tried without a key.
- A choice of grid spacing (1°, 2°, 5°, 10°) and sample size in the new-run panel.
- Balanced accuracy, land recall, water recall and area-weighted accuracy for every run.
- Buttons to retry failed points and to export a run as JSONL.
- A packaged release: the built interface and the ground-truth data ship inside the Python package, so
  `uvx earthdots` runs without Node.js.
- `--data-dir`, `--no-open` and `--version` flags.
- Documentation: usage, providers, methodology and architecture guides, in English with Chinese versions
  of the first three.

### Changed

- **Results:** a leading `<think>…</think>` block is removed before an answer is read.
- **Results:** only a truncated or filtered reply (`finish_reason` of `length` or `content_filter`) is
  invalid on account of its finish reason. Previously any value other than `stop` was.
- **Results:** `enable_thinking: false` is no longer built into requests. It is now the default extra
  request parameter of the Alibaba Bailian preset, and of the Bailian provider migrated from version 0.1,
  where it can be changed.
- Data is kept in a per-user data directory. A checkout that already has `runs/earthdots.sqlite3` keeps
  using it.
- Real runs are no longer limited to 10 requests. `EARTHDOTS_LIVE_POINT_LIMIT` remains as an optional cap.
- The simulation is offered as a provider and labelled *Simulation* everywhere.
- Error messages from providers are shown as the provider wrote them, with the HTTP status.
- Responses that report a billing or quota problem are not retried.
- Requests to servers on the local machine bypass proxy settings.
- The Lexend font is bundled with the interface. Nothing is loaded from a CDN.
- The server answers only to loopback host names.

### Removed

- Defining providers with the `DASHSCOPE_BASE_URL`, `TYPESAFE_BASE_URL` and `CUSTOM_BASE_URL` environment
  variables. Existing runs are migrated and their providers created automatically; keys can still be read
  from variables such as `DASHSCOPE_API_KEY`.
- The `/api/models` endpoint, replaced by `/api/providers/{id}/models`.

### Upgrading from 0.1

Start the new version in the same directory as before. The database is converted in place the first time:
saved runs keep their results and settings, and the providers they used appear in the provider list,
reading their keys from the same environment variables. Back up `runs/earthdots.sqlite3` first if you want
to be able to go back.

## [0.1.0] - 2026-10-04

The development version, not published. Live prediction, ground-truth and difference maps; one request
per coordinate with random order; pause, resume and crash recovery; automatic and manual retries;
concurrency up to 100; replay; multi-model comparison; PNG and JSONL export. Models were reached through
Alibaba Bailian, a TypeSafe System One endpoint or one custom endpoint, configured with environment
variables.

[Unreleased]: https://github.com/novye7/earthdots/compare/v0.2.0...HEAD
[0.2.0]: https://github.com/novye7/earthdots/releases/tag/v0.2.0
