# Contributing to Earthdots

Thanks for your interest. Bug reports, provider notes, translations, documentation fixes and code are all
welcome. For anything larger than a small fix, please open an issue first so the approach can be agreed
before you spend time on it.

Everyone taking part is expected to follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Setting up

You need Python 3.11 or newer, [uv](https://docs.astral.sh/uv/) and Node.js 20.19+ or 22.12+.

```bash
git clone https://github.com/novye7/earthdots.git
cd earthdots
uv sync
npm ci
```

Run the API and the interface side by side while you work:

```bash
uv run earthdots --reload   # API on http://127.0.0.1:8765, restarts on change
npm run dev                 # interface with hot reload; it proxies /api to the server above
```

To try your changes the way a user would run them, build the interface into the package and start the
app normally:

```bash
npm run build
uv run earthdots
```

Use `--data-dir` with a scratch directory while developing, so experiments stay out of your real runs.
[Architecture](docs/architecture.md) describes how the pieces fit together.

## Before you open a pull request

```bash
uv run pytest -q
uv run ruff check src scripts tests
npm run build        # type check and production build
```

CI runs the same commands on Python 3.11 to 3.14.

## Ground rules

**Tests never talk to a real provider.** Build clients and apps with `mock_client` and `make_app` from
`tests/helpers.py`; they route every request to a handler you supply and fail the test on any other
network access. Do not add a test that needs a key.

**Results must stay comparable.** A change to the prompt, the request body, the grid, the ground truth, the
answer parser or a score makes new results incomparable with old ones. Such changes need a strong reason.
Call them out in the pull request, and update [Methodology](docs/methodology.md) and the changelog.

**Interface text is bilingual.** Every string lives in `web/src/i18n.ts`, in English and in Chinese. The
type checker fails when a key is missing from either language.

**Errors carry a code.** In the backend, raise `Problem(code, message)` with an English message. Add the
translation of the code to both dictionaries under `error.<code>`.

**Keys stay out of everything.** Never commit a key, paste one into an issue, or write code that returns,
logs or exports one. `.env` is ignored by Git.

**Keep it small.** Earthdots is a single-process local tool with few dependencies, and that is a feature.
Prefer a short, direct change to a new abstraction or a new dependency.

Commit messages follow [Conventional Commits](https://www.conventionalcommits.org/), for example
`fix: keep the retry order stable after a resume`.

## Common changes

**A provider preset.** Add an entry to `PRESETS` in `src/earthdots/config.py` and a row to the table in
[Providers](docs/providers.md) (and its Chinese version). A preset is only a set of form defaults, and the
service has to accept OpenAI-style chat completion requests. Say in the pull request how you tested it.

**A new language.** Add a dictionary to `web/src/i18n.ts` next to `en` and `zh`, extend the `Lang` type and
the helpers below it, and add a button to the language switch in `web/src/main.tsx`.

**The ground truth.** `scripts/prepare_data.py` rebuilds `src/earthdots/data/truth.json` from Natural Earth.
It needs the `data` dependency group and network access:

```bash
uv run --group data python scripts/prepare_data.py
```

Changing the file changes every score, so see "Results must stay comparable" above.

## Releasing

For maintainers.

1. Set the version in `pyproject.toml` and `package.json`, and run `uv lock`.
2. Move the entries in `CHANGELOG.md` under a heading for the version, with the date.
3. Commit, tag `vX.Y.Z` and push the tag.

The release workflow then tests, builds the interface, builds the wheel and source distribution, publishes
them to PyPI through Trusted Publishing and creates the GitHub release from the changelog entry.

## License

By contributing you agree that your contribution is released under the [MIT License](LICENSE).
