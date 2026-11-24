<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
  <img src="docs/images/logo.svg" width="56" alt="">
</picture>

# Earthdots

**How does a blind model see the Earth?**

Ask a language model one question per coordinate — *land or water?* — and watch the map it draws.

[![CI](https://github.com/novye7/earthdots/actions/workflows/ci.yml/badge.svg)](https://github.com/novye7/earthdots/actions/workflows/ci.yml)
[![PyPI](https://img.shields.io/pypi/v/earthdots?color=2b2b2b)](https://pypi.org/project/earthdots/)
[![Python](https://img.shields.io/badge/python-3.11%2B-2b2b2b)](pyproject.toml)
[![License: MIT](https://img.shields.io/badge/license-MIT-2b2b2b)](LICENSE)

**English** · [简体中文](README.zh-CN.md)

<img src="docs/images/overview.png" width="920" alt="Earthdots showing the world as one model answered it, above the ground truth and a map of where the two differ">

</div>

A language model has never looked at a map; it has only read about the world. Earthdots asks it the same
plain question about thousands of coordinates, with no tools, no images and no context, and plots each
answer as a dot. What appears is the planet as that model knows it: crisp where its geography is solid,
smeared or missing where it is not.

The experiment comes from Henry's essay
[*How Does A Blind Model See The Earth?*](https://outsidetext.substack.com/p/how-does-a-blind-model-see-the-earth)
Earthdots turns it into a local app that you can point at any model, and that keeps every request and
answer so a result can be checked, compared and replayed.

## Quick start

Earthdots needs Python 3.11 or newer. With [uv](https://docs.astral.sh/uv/):

```bash
uvx earthdots
```

`pipx run earthdots` and `pip install earthdots && earthdots` work too. The app opens in your browser at
<http://127.0.0.1:8765>.

1. Click **Run the simulation** to watch a complete run. It needs no API key and spends no tokens.
2. Click **Add a provider**, pick a preset or enter any OpenAI-compatible base URL, and paste a key.
3. Open **New run**, choose a model, press **Test** to send a single request, then **Start run**.

Start small. The 10° grid is 648 requests; the default 2° grid is 16,200. The
[usage guide](docs/usage.md) covers everything else.

<details>
<summary>Run from source</summary>

Building the interface needs Node.js 20.19+ or 22.12+ in addition to uv.

```bash
git clone https://github.com/novye7/earthdots.git
cd earthdots
npm ci && npm run build   # builds the interface into the Python package
uv run earthdots
```

</details>

## What you get

- **A map that draws itself.** Coordinates are asked in random order, so the world fades in everywhere at
  once, with live accuracy, speed, time remaining and token use.
- **Any model.** Presets for OpenAI, Anthropic, Google Gemini, OpenRouter, DeepSeek, Alibaba Bailian, Groq,
  Mistral, xAI, Ollama and LM Studio, and any other OpenAI-compatible endpoint by URL.
- **Comparison.** Put up to nine models side by side on the same coordinates and export the sheet as a PNG.
- **Nothing hidden.** Click a dot to read the exact request and the raw response behind it. Export a whole
  run as JSONL.
- **Made for long, paid runs.** Pause and resume, survive a restart, retry failures with backoff. A
  request is never silently sent twice.
- **Replay.** Watch a finished run draw itself again in twelve seconds, without sending anything.
- **Local and private.** It listens on your machine only, your keys stay there, and it has no telemetry.
- **English and 中文**, switchable at any time.

## Nine models, the same 16,200 questions

<div align="center">
<img src="docs/images/comparison.png" width="920" alt="Nine world maps drawn from the answers of nine different models, ordered from 62.93% to 89.49% accuracy">
</div>

| Model | Accuracy | Balanced accuracy | Land recall | Water recall |
| --- | ---: | ---: | ---: | ---: |
| `deepseek-v4.1-flash` | 89.49% | 87.24% | 80.63% | 93.86% |
| `qwen3.8-max-0902` | 87.84% | 88.76% | 91.48% | 86.05% |
| `kimi-k3` | 83.43% | 85.55% | 91.76% | 79.33% |
| `jev-latest` | 80.72% | 82.99% | 89.67% | 76.32% |
| `qwen3.7-flash` | 77.82% | 76.82% | 73.87% | 79.77% |
| `qwen3.8-flash` | 74.20% | 74.83% | 76.68% | 72.99% |
| `deepseek-v4-pro-0813` | 63.91% | 64.16% | 64.90% | 63.43% |
| `qwen3.8-27b` | 63.50% | 65.31% | 70.61% | 60.00% |
| `deepseek-v4-flash-0731` | 62.93% | 70.79% | 93.86% | 47.72% |
| *Always answering "Water"* | *67.02%* | *50.00%* | *0.00%* | *100.00%* |

Two thirds of the grid is water, so three of these models score below a "model" that never answers
anything else. That is why Earthdots reports balanced accuracy and both recalls next to the headline
number.

These are single runs from 3–4 October 2026 on the 2° grid, one answer per coordinate, and every one of
the 16,200 answers in each run was valid. The chat models ran at temperature 1 with thinking switched off;
`jev-latest` is a TypeSafe System One model, asked through that API. Model IDs are the ones sent to the
provider. Treat the table as an illustration of what the tool shows, not as a leaderboard. Run details are
in the [field notes](docs/field-notes.md).

## How it works

Every coordinate gets its own request, with this prompt and nothing else:

```text
If this location is over land, say 'Land'. If this location is over water, say 'Water'. Do not say anything else. 47° N, 9° E
```

- **Grid.** Cell centers of a 1°, 2°, 5° or 10° latitude–longitude grid: 64,800, 16,200, 2,592 or 648
  points. A run can also take a random sample of a grid.
- **Ground truth.** Natural Earth 1:10m land polygons minus lakes, so lakes count as water. The data file
  ships with the app and its checksum is saved with every run.
- **Answers.** Only `Land` or `Water` counts, ignoring case and surrounding whitespace. Explanations,
  punctuation and truncated replies are recorded as invalid; they are never quietly counted as water.
- **Score.** Accuracy is the share of valid answers that match the ground truth, with every coordinate
  weighted equally.

The [methodology](docs/methodology.md) explains each choice and its limits.

## Providers

A provider is a base URL, an optional key and optional extra request parameters. Add as many as you like
from the interface; presets fill in the details for the common services, and local servers such as Ollama
need no key at all.

Extra request parameters are merged into every request of a run. That is how you switch thinking off,
for example `{"enable_thinking": false}` on Alibaba Bailian or `{"reasoning_effort": "low"}` on OpenAI.
The [provider guide](docs/providers.md) has notes for each preset.

## Your keys, your money

Earthdots runs on your computer and accepts connections from it alone. Keys are kept in its local
database, readable only by your user account, or read from environment variables. They are sent to the
provider they belong to and nowhere else, and they never appear in an export.

A real run spends real tokens. Before one starts, the interface tells you how many requests it will send.
A full 2° run of a chat model with thinking off used between 0.7 and 1.1 million tokens in our runs; set
`EARTHDOTS_LIVE_POINT_LIMIT` if you want a hard ceiling on requests per run.

## Documentation

| Guide | Contents |
| --- | --- |
| [Usage](docs/usage.md) | Running, pausing and retrying; reading the maps; comparison, replay and export; settings |
| [Providers](docs/providers.md) | Presets, keys, extra request parameters, reasoning models, local servers |
| [Methodology](docs/methodology.md) | The prompt, the grid, the ground truth, the scores and what they do not tell you |
| [Architecture](docs/architecture.md) | How a run is stored and recovered, the HTTP API and the export format |
| [Field notes](docs/field-notes.md) | The measurements behind the numbers quoted here: speed, tokens, repeatability |

## Development

```bash
git clone https://github.com/novye7/earthdots.git
cd earthdots
uv sync && npm ci

uv run earthdots --reload   # API on http://127.0.0.1:8765, restarts on change
npm run dev                 # interface with hot reload, proxying /api
```

```bash
uv run pytest -q                      # the test suite never calls a real model
uv run ruff check src scripts tests
npm run build                         # type check and production build
```

Contributions are welcome; see [CONTRIBUTING.md](CONTRIBUTING.md). Please report security issues as
described in [SECURITY.md](SECURITY.md).

## Acknowledgements

- [Henry](https://outsidetext.substack.com/p/how-does-a-blind-model-see-the-earth) devised the experiment
  and wrote the prompt.
- [Natural Earth](https://www.naturalearthdata.com/) provides the public-domain map data behind the ground
  truth.

Earthdots is an independent project and is not affiliated with any model provider.

## License

[MIT](LICENSE). Third-party components are listed in [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md).
