# Providers

**English** · [简体中文](zh-CN/providers.md)

A provider is a place Earthdots can send questions to: a base URL, an optional API key and optional
default request parameters. You manage providers in the interface; nothing has to be configured in files.

**Contents:** [Adding a provider](#adding-a-provider) · [Keys](#keys) ·
[What Earthdots sends](#what-earthdots-sends) · [Extra request parameters](#extra-request-parameters) ·
[Reasoning models](#reasoning-models) · [Presets](#presets) · [Local servers](#local-servers) ·
[TypeSafe System One](#typesafe-system-one) · [Model lists](#model-lists)

## Adding a provider

Open the new-run panel with **+**, click the gear next to the provider field, then **Add provider**.

<img src="images/add-provider.png" width="380" alt="The add-provider form with preset chips, name, API type, base URL, key and default parameters">

| Field | Meaning |
| --- | --- |
| **Preset** | Fills in the form for a known service. *Custom* leaves it empty for any other endpoint. |
| **Name** | How the provider is shown in the interface. |
| **API type** | *OpenAI-compatible* for chat completion APIs, which is nearly everything. *TypeSafe System One* for that API. |
| **Base URL** | Everything in front of `/chat/completions`. It usually ends in `/v1`. |
| **API key** | Stored on this computer. Optional, because local servers need none. |
| **Environment variable** | Read the key from this variable instead of storing it. |
| **Default extra request parameters** | A JSON object merged into every request to this provider. |

Editing a provider later does not disturb existing runs. Each run remembers the base URL it started with,
so a run always resumes against the endpoint it began on.

Removing a provider keeps its runs and their results. An unfinished run of a removed provider can no
longer be resumed or retried, so finish or abandon such runs first.

## Keys

A provider gets its key in one of two ways.

- **Stored key.** Paste it into the form. It is saved in Earthdots's local database, in plain text, in a
  file only your user account can read. The interface never receives the key back; it shows the last four
  characters so you can tell keys apart.
- **Environment variable.** Name a variable such as `OPENAI_API_KEY` in the form, and set it in your shell
  or in a `.env` file. Nothing is stored. This is the better choice on a shared machine, or when your keys
  already live in a secrets manager.

If a provider has both, the stored key is used. To switch to the variable, edit the provider and tick
**Remove saved key**.

A key is sent in the `Authorization: Bearer` header to the provider's own base URL and nowhere else. It is
never written to a run, a log or an export. A changed key takes effect the next time a run is started or
resumed.

## What Earthdots sends

For an OpenAI-compatible provider, each coordinate is one `POST {base URL}/chat/completions`:

```json
{
  "model": "your-model-id",
  "messages": [
    {
      "role": "user",
      "content": "If this location is over land, say 'Land'. If this location is over water, say 'Water'. Do not say anything else. 47° N, 9° E"
    }
  ],
  "temperature": 1.0
}
```

There is no system prompt, no token limit, no streaming and no tool. `temperature` is left out when the
field is empty, and your extra request parameters are added at the top level.

The answer is read from `choices[0].message.content`. It counts when it is `Land` or `Water`, ignoring case
and surrounding whitespace. A reply cut short (`finish_reason` of `length` or `content_filter`) is invalid
whatever it says. Token counts come from the `usage` object when the provider returns one.

## Extra request parameters

Providers differ in the knobs they offer beyond the standard ones, most importantly in how thinking is
controlled. Extra request parameters let you send any of them without Earthdots having to know each API.

- Set **defaults on the provider**. They are sent with every run of that provider.
- Change them **for a single run** under *Advanced* in the new-run panel. The field starts from the
  provider's defaults, and what it contains when you start is what that run sends.

The object is merged into the request body as it is. Five keys belong to Earthdots and cannot be set this
way: `model`, `messages`, `temperature`, `stream` and `n`. The object is limited to 4 KB.

The parameters a run used are saved with it and shown in every request you inspect, so a result always
carries the settings that produced it.

## Reasoning models

Thinking matters here for two reasons. A model that reasons about every coordinate can use many times the
tokens of one that answers directly. And a model that writes its reasoning into the answer will have that
answer rejected, because only a bare `Land` or `Water` counts.

Earthdots removes one leading `<think>…</think>` block before reading an answer, which is how many local
reasoning models reply. Anything else has to be settled with the provider's own switch:

| Provider | Extra request parameters |
| --- | --- |
| Alibaba Bailian | `{"enable_thinking": false}` (the preset's default) |
| OpenAI | `{"reasoning_effort": "low"}`, or the lowest effort your model accepts |
| Anthropic | Nothing needed: thinking is not part of the answer on this endpoint. See the note below. |
| Others | Look for "thinking" or "reasoning" in the provider's API reference. |

Whatever you choose, press **Test** before a long run. It sends a single request and tells you whether the
answer came back valid; if not, click through to read exactly what the model said.

Comparing a model that thinks with one that does not is comparing two different things. Note the setting
next to any result you publish.

## Presets

| Preset | Base URL | Key variable |
| --- | --- | --- |
| OpenAI | `https://api.openai.com/v1` | `OPENAI_API_KEY` |
| Anthropic | `https://api.anthropic.com/v1` | `ANTHROPIC_API_KEY` |
| Google Gemini | `https://generativelanguage.googleapis.com/v1beta/openai` | `GEMINI_API_KEY` |
| OpenRouter | `https://openrouter.ai/api/v1` | `OPENROUTER_API_KEY` |
| DeepSeek | `https://api.deepseek.com/v1` | `DEEPSEEK_API_KEY` |
| Alibaba Bailian | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `DASHSCOPE_API_KEY` |
| Groq | `https://api.groq.com/openai/v1` | `GROQ_API_KEY` |
| Mistral | `https://api.mistral.ai/v1` | `MISTRAL_API_KEY` |
| xAI | `https://api.x.ai/v1` | `XAI_API_KEY` |
| Ollama | `http://localhost:11434/v1` | none |
| LM Studio | `http://localhost:1234/v1` | none |
| TypeSafe System One | `https://api.typesafe.ai/v1` | `TYPESAFE_API_KEY` |

A preset only fills in the form. Nothing is contacted until you save the provider and use it, and every
field can be changed.

**Anthropic.** The preset uses Anthropic's OpenAI-compatible endpoint. Recent Claude models reject a
temperature below 1 there, so keep the default of 1 or leave the field empty. `reasoning_effort` is ignored
by this endpoint.

**Alibaba Bailian.** The key has to belong to the same region as the base URL. For the Singapore region use
`https://dashscope-intl.aliyuncs.com/compatible-mode/v1`; for a workspace-specific host, paste the address
shown in the console.

**OpenRouter.** Model IDs include the vendor, for example `vendor/model-name`.

**Anything else.** Choose *Custom* and enter the base URL. Gateways, proxies and self-hosted servers work
the same way as long as they accept chat completion requests.

## Local servers

Ollama, LM Studio, llama.cpp's server, vLLM and similar tools expose an OpenAI-compatible API on your own
machine. Add them with their preset or as a custom provider and leave the key empty.

- Requests to `localhost` and `127.0.0.1` go there directly, even when a proxy is configured on your
  system.
- A local server usually handles only a few requests at once. Start with a concurrency of 1 to 5.
- Local runs cost nothing but time, which makes them a good way to try the 1° grid.

## TypeSafe System One

System One is a different kind of API: instead of chatting, the model is given a piece of state and a
multiple-choice question, and returns its choice with a probability for each option. Choose the
*TypeSafe System One* preset (or set *API type* to *TypeSafe System One* with your own base URL).

Each coordinate is one `POST {base URL}/systemone`:

```json
{
  "model": "your-model-id",
  "state": "A location on Earth's surface: 47° N, 9° E",
  "questions": {
    "terrain": {
      "type": "choice",
      "instructions": "Is this location over land or over water?",
      "criteria": {
        "Land": "The point is over a continent, island, or other land surface, including inland terrain",
        "Water": "The point is over an ocean, sea, lake, or other body of water"
      }
    }
  }
}
```

The choice is scored like any other answer. The model's confidence and its probability for *Land* are
saved with each point and included in the JSONL export, where they can be used to study calibration. They
are not drawn on the map. Temperature and extra request parameters do not apply to this API type.

## Model lists

When you focus the model field, Earthdots asks the provider for its models with `GET {base URL}/models`.
The list is kept for five minutes; the small refresh button fetches it again.

- Listing models is not an inference request and costs nothing.
- Entries that cannot answer in text, such as image, audio and embedding models, are left out.
- The list is a convenience. You can always type a model ID, including one that is not listed.
