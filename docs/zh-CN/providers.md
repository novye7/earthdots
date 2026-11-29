# Provider

[English](../providers.md) · **简体中文**

Provider 就是 Earthdots 可以把问题发过去的地方：一个 Base URL，一个可选的 API Key，以及可选的默认请求参数。Provider 在界面里管理，不需要在文件里做任何配置。

**目录：** [添加 Provider](#adding-a-provider) · [Key](#keys) · [Earthdots 发送的内容](#what-earthdots-sends) · [附加请求参数](#extra-request-parameters) · [推理模型](#reasoning-models) · [预设](#presets) · [本地服务](#local-servers) · [TypeSafe System One](#typesafe-system-one) · [模型列表](#model-lists)

<a id="adding-a-provider"></a>

## 添加 Provider

点击 **+** 打开新建评测面板，再点击 Provider 字段旁的齿轮按钮，然后点击**添加 Provider**。

<img src="../images/add-provider.zh-CN.png" width="380" alt="添加 Provider 的表单，包含预设选项、名称、接口类型、Base URL、Key 和默认参数">

| 字段 | 含义 |
| --- | --- |
| **预设** | 为某个已知服务填好表单。“自定义”则把表单留空，用于其他任何端点。 |
| **名称** | Provider 在界面中显示的名称。 |
| **接口类型** | “OpenAI 兼容”用于 Chat Completions 接口，几乎所有服务都属于这一类。“TypeSafe System One”用于 System One 接口。 |
| **Base URL** | `/chat/completions` 之前的全部内容。通常以 `/v1` 结尾。 |
| **API Key** | 保存在本机。可以留空，因为本地服务不需要 Key。 |
| **环境变量** | 从这个变量读取 Key，而不是把它保存下来。 |
| **默认附加请求参数** | 一个 JSON 对象，会合并进发给该 Provider 的每个请求。 |

之后再编辑 Provider，不会影响已有的评测。每轮评测都会记住自己开始时用的 Base URL，所以评测继续时，请求始终发往它最初使用的端点。

移除 Provider 时，它的评测和结果都会保留。已移除的 Provider 名下未完成的评测，无法再继续或补跑，所以请先完成或放弃这类评测。

<a id="keys"></a>

## Key

Provider 获得 Key 的方式有两种。

- **已保存的 Key。** 把 Key 粘贴到表单里。它以明文保存在 Earthdots 的本地数据库中，该数据库文件只有你的用户账户可以读取。Key 绝不会回传给界面；界面只显示最后四个字符，方便你区分不同的 Key。
- **环境变量。** 在表单里填写一个变量名，例如 `OPENAI_API_KEY`，然后在你的 shell 或 `.env` 文件中设置这个变量。这种方式不保存任何内容。在多人共用的机器上，或者你的 Key 已经存放在密钥管理工具里时，这是更好的选择。

如果一个 Provider 两种都有，会使用已保存的 Key。要改用环境变量，请编辑这个 Provider，并勾选**移除已保存的 Key**。

Key 放在 `Authorization: Bearer` 请求头中，只发送到该 Provider 自己的 Base URL，不会发往其他任何地方。它绝不会写入评测、日志或导出文件。修改后的 Key 会在下次开始或继续评测时生效。

<a id="what-earthdots-sends"></a>

## Earthdots 发送的内容

对于 OpenAI 兼容的 Provider，每个坐标对应一次 `POST {base URL}/chat/completions`：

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

没有系统提示词，没有 Token 上限，不使用流式输出，也不带工具。温度字段留空时不发送 `temperature`，你的附加请求参数则加在请求体的顶层。

回答从 `choices[0].message.content` 中读取。忽略大小写和首尾空白后，它是 `Land` 或 `Water` 才算数。被截断的回复（`finish_reason` 为 `length` 或 `content_filter`）无论内容是什么，一律无效。如果 Provider 返回了 `usage` 对象，Token 数就取自这个对象。

<a id="extra-request-parameters"></a>

## 附加请求参数

在标准参数之外，各个 Provider 提供的可调参数各不相同，最重要的差别在于如何控制思考。有了附加请求参数，你可以发送其中任何一个，而 Earthdots 不必了解每一家的 API。

- 设置 **Provider 的默认值**。该 Provider 的每轮评测都会发送这些参数。
- 在新建评测面板的“高级设置”中，**针对单轮评测**修改它们。这个字段一开始填的是 Provider 的默认值；开始评测时字段里是什么，这轮评测就发送什么。

这个对象会原样合并进请求体。有五个键由 Earthdots 保留，不能通过这种方式设置：`model`、`messages`、`temperature`、`stream` 和 `n`。对象大小上限为 4 KB。

一轮评测用到的参数会随它一起保存，并显示在你查看的每个请求中，所以每个结果都带着产生它的那些设置。

<a id="reasoning-models"></a>

## 推理模型

思考在这里很重要，原因有两个。一是，对每个坐标都进行推理的模型，消耗的 Token 可能是直接回答的模型的许多倍。二是，把推理过程写进回答的模型，回答会被判为无效，因为只有单独的 `Land` 或 `Water` 才算数。

读取回答之前，Earthdots 会去掉开头的一个 `<think>…</think>` 块，许多本地推理模型就是这样回复的。除此之外的情况，都要用 Provider 自己的开关来解决：

| Provider | 附加请求参数 |
| --- | --- |
| Alibaba Bailian | `{"enable_thinking": false}`（该预设的默认值） |
| OpenAI | `{"reasoning_effort": "low"}`，或者你的模型接受的最低档位 |
| Anthropic | 无需设置：在这个端点上，思考内容不属于回答的一部分。见下文的说明。 |
| 其他 | 在 Provider 的 API 文档中查找“thinking”或“reasoning”。 |

无论你选择哪种设置，在开始长时间的评测之前，都请先按**测试**。它只发送一个请求，并告诉你返回的回答是否有效；如果无效，可以点进去查看模型究竟说了什么。

拿一个思考的模型和一个不思考的模型比较，比的是两件不同的事。发布任何结果时，请在旁边注明这项设置。

<a id="presets"></a>

## 预设

| 预设 | Base URL | Key 变量 |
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
| Ollama | `http://localhost:11434/v1` | 无 |
| LM Studio | `http://localhost:1234/v1` | 无 |
| TypeSafe System One | `https://api.typesafe.ai/v1` | `TYPESAFE_API_KEY` |

预设只负责填好表单。在你保存并使用这个 Provider 之前，不会连接任何服务，而且每个字段都可以修改。

**Anthropic。** 这个预设使用 Anthropic 的 OpenAI 兼容端点。较新的 Claude 模型在这个端点上不接受低于 1 的温度，所以请保留默认值 1，或者把温度字段留空。这个端点会忽略 `reasoning_effort`。

**阿里云百炼（Alibaba Bailian）。** Key 必须与 Base URL 属于同一地域。新加坡地域请使用 `https://dashscope-intl.aliyuncs.com/compatible-mode/v1`；如果使用业务空间专属域名，请粘贴控制台中显示的地址。

**OpenRouter。** 模型 ID 包含厂商名，例如 `vendor/model-name`。

**其他服务。** 选择“自定义”，然后填入 Base URL。网关、代理和自建服务，只要接受 Chat Completions 请求，用法都一样。

<a id="local-servers"></a>

## 本地服务

Ollama、LM Studio、llama.cpp 的 server、vLLM 以及类似的工具，都会在你自己的机器上提供 OpenAI 兼容的 API。可以用对应的预设添加它们，也可以作为自定义 Provider 添加，Key 留空即可。

- 发往 `localhost` 和 `127.0.0.1` 的请求会直连，即使你的系统配置了代理也一样。
- 本地服务通常只能同时处理少量请求。并发先设为 1 到 5。
- 本地评测除了时间什么都不花，所以很适合用来尝试 1° 网格。

<a id="typesafe-system-one"></a>

## TypeSafe System One

System One 是另一种类型的 API：它不是聊天，而是给模型一段状态和一道选择题，模型返回它的选择，并给出每个选项的概率。选择“TypeSafe System One”预设即可自动填入官方 Base URL（或将接口类型设为“TypeSafe System One”并填写自建端点地址）。

每个坐标对应一次 `POST {base URL}/systemone`：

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

这个选择的评分方式和其他回答一样。模型的置信度和它给 `Land` 的概率会随每个点一起保存，并包含在导出的 JSONL 中，可以用来研究校准。它们不会画在地图上。温度和附加请求参数不适用于这种接口类型。

<a id="model-lists"></a>

## 模型列表

当模型字段获得焦点时，Earthdots 会通过 `GET {base URL}/models` 向 Provider 查询它有哪些模型。列表会缓存五分钟；点击那个小刷新按钮可以重新获取。

- 获取模型列表不算推理请求，不产生任何费用。
- 无法用文本回答的条目会被略去，例如图像、音频和嵌入模型。
- 列表只是为了方便。你随时可以直接输入模型 ID，包括列表里没有的。
