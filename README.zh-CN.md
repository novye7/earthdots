<div align="center">

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="docs/images/logo-dark.svg">
  <img src="docs/images/logo.svg" width="56" alt="">
</picture>

# Earthdots

**看不见地球的模型，会如何描绘它？**

对每个坐标只问语言模型一个问题——*陆地还是水域？*——再看它的回答画出一张怎样的地图。

[![CI](https://github.com/novye7/earthdots/actions/workflows/ci.yml/badge.svg)](https://github.com/novye7/earthdots/actions/workflows/ci.yml) [![PyPI](https://img.shields.io/pypi/v/earthdots?color=2b2b2b)](https://pypi.org/project/earthdots/) [![Python](https://img.shields.io/badge/python-3.11%2B-2b2b2b)](pyproject.toml) [![License: MIT](https://img.shields.io/badge/license-MIT-2b2b2b)](LICENSE)

[English](README.md) · **简体中文**

<img src="docs/images/overview.png" width="920" alt="Earthdots 界面：上方是某个模型回答出的世界地图，下方是真值地图和两者的差异图">

</div>

语言模型从没看过地图，它只是读过关于这个世界的文字。Earthdots 拿同一个简单的问题去问它成千上万个坐标，不给工具、不给图片、不给上下文，然后把每个回答画成一个点。最后浮现出来的，是这个模型所认识的地球：地理知识扎实的地方轮廓清晰，薄弱的地方则模糊甚至缺失。

这个实验出自 Henry 的文章 [*How Does A Blind Model See The Earth?*](https://outsidetext.substack.com/p/how-does-a-blind-model-see-the-earth)。Earthdots 把它做成了一个本地应用：可以接入任意模型，并且保存每一次请求和回答，让结果可以核对、对比和回放。

## 快速开始

需要 Python 3.11 或更高版本。使用 [uv](https://docs.astral.sh/uv/)：

```bash
uvx earthdots
```

也可以用 `pipx run earthdots`，或者 `pip install earthdots && earthdots`。应用会在浏览器中打开
<http://127.0.0.1:8765>。

1. 点击 **运行模拟演示**，看一遍完整的评测过程。它不需要 API Key，也不消耗 Token。
2. 点击 **添加 Provider**，选一个预设，或者填入任意 OpenAI 兼容的 Base URL，再粘贴 Key。
3. 打开 **新建评测**，选择模型，先点 **测试** 发一次请求确认可用，再点 **开始评测**。

建议从小规模开始：10° 网格是 648 次请求，默认的 2° 网格是 16,200 次。其余内容见[使用指南](docs/zh-CN/usage.md)。

<details>
<summary>从源码运行</summary>

除了 uv，构建界面还需要 Node.js 20.19+ 或 22.12+。

```bash
git clone https://github.com/novye7/earthdots.git
cd earthdots
npm ci && npm run build   # 把界面构建进 Python 包
uv run earthdots
```

</details>

## 功能

- **一张自己画出来的地图。** 坐标按随机顺序提问，整个世界同时在各处慢慢浮现，准确率、速度、剩余时间和 Token 用量实时更新。
- **任意模型。** 内置 OpenAI、Anthropic、Google Gemini、OpenRouter、DeepSeek、阿里云百炼、Groq、Mistral、xAI、Ollama 和 LM Studio 的预设，其他 OpenAI 兼容的服务填上地址即可接入。
- **模型对比。** 最多九个模型在同一批坐标上并排比较，对比图可以导出为 PNG。
- **没有黑箱。** 点击任意一个点，就能看到背后的完整请求和原始回复。整轮评测可以导出为 JSONL。
- **为耗时又花钱的评测而设计。** 可以暂停和继续，重启后不丢进度，失败的请求按退避策略重试。任何请求都不会被悄悄重发。
- **回放。** 用十二秒重看一轮评测是怎样画出来的，期间不发送任何请求。
- **本地、私密。** 只监听本机，Key 只留在本机，没有任何遥测。
- **中文 / English**，随时切换。

## 九个模型，同样的 16,200 个问题

<div align="center">
<img src="docs/images/comparison.png" width="920" alt="九个模型的回答画出的九张世界地图，准确率从 62.93% 到 89.49%">
</div>

| 模型 | 准确率 | 平衡准确率 | 陆地召回率 | 水域召回率 |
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
| *永远回答“Water”* | *67.02%* | *50.00%* | *0.00%* | *100.00%* |

网格上三分之二的点是水域，所以其中三个模型的得分还不如一个只会回答“Water”的“模型”。正因如此，Earthdots 在准确率之外还给出平衡准确率和两个召回率。

以上是 2026 年 10 月 3 日至 4 日在 2° 网格上各跑一次的结果：每个坐标只回答一次，每轮的 16,200 个回答全部有效。对话模型的温度为 1，并关闭了思考；`jev-latest` 是 TypeSafe System One 模型，通过该接口提问。模型 ID 即发送给服务商的 ID。这张表用来说明工具能呈现什么，不是排行榜。各轮评测的细节见 [Field notes](docs/field-notes.md)（英文）。

## 工作原理

每个坐标单独发一次请求，内容只有下面这句提示词：

```text
If this location is over land, say 'Land'. If this location is over water, say 'Water'. Do not say anything else. 47° N, 9° E
```

- **网格。** 取 1°、2°、5° 或 10° 经纬网格的格心，分别是 64,800、16,200、2,592 和 648 个点。也可以只从网格中随机采样一部分。
- **真值。** Natural Earth 1:10m 的陆地多边形减去湖泊，因此湖泊算作水域。数据文件随应用一起发布，每轮评测都会保存它的校验和。
- **回答。** 只有 `Land` 或 `Water` 算数，忽略大小写和首尾空白。解释、标点和被截断的回复都记为无效，绝不会被悄悄算成水域。
- **评分。** 准确率是有效回答中与真值一致的比例，每个坐标的权重相同。

每一项选择的理由和局限，见[评测方法](docs/zh-CN/methodology.md)。

## Provider

一个 Provider 就是一个 Base URL，加上可选的 Key 和可选的附加请求参数。可以在界面里添加任意多个；常见服务有预设可用，Ollama 这样的本地服务则完全不需要 Key。

附加请求参数会合并进一轮评测的每个请求，关闭思考就靠它：例如阿里云百炼用 `{"enable_thinking": false}`，OpenAI 用`{"reasoning_effort": "low"}`。各个预设的注意事项见 [Provider 指南](docs/zh-CN/providers.md)。

## 你的 Key，你的钱

Earthdots 运行在你自己的电脑上，只接受来自本机的连接。Key 保存在它的本地数据库里，只有你的用户账户可以读取；也可以改为从环境变量读取。Key 只会发给它所属的服务商，不会发往别处，也不会出现在导出文件里。

真实评测会消耗真实的 Token。开始之前，界面会告诉你这一轮要发送多少个请求。在我们的评测中，关闭思考的对话模型跑完一轮 2° 网格用了 70 万到 110 万 Token；如果想给每轮的请求数设一个硬上限，可以设置 `EARTHDOTS_LIVE_POINT_LIMIT`。

## 文档

| 文档 | 内容 |
| --- | --- |
| [使用指南](docs/zh-CN/usage.md) | 运行、暂停与补跑；读懂地图；对比、回放与导出；设置 |
| [Provider 指南](docs/zh-CN/providers.md) | 预设、Key、附加请求参数、推理模型、本地服务 |
| [评测方法](docs/zh-CN/methodology.md) | 提示词、网格、真值、各项分数，以及它们不能说明什么 |
| [Architecture](docs/architecture.md)（英文） | 评测如何保存与恢复、HTTP API 和导出格式 |
| [Field notes](docs/field-notes.md)（英文） | 文中各项数字背后的实测记录：速度、Token 用量、可重复性 |

## 开发

```bash
git clone https://github.com/novye7/earthdots.git
cd earthdots
uv sync && npm ci

uv run earthdots --reload   # API 运行在 http://127.0.0.1:8765，代码变更后自动重启
npm run dev                 # 带热更新的界面，/api 代理到上面的服务
```

```bash
uv run pytest -q                      # 测试不会调用任何真实模型
uv run ruff check src scripts tests
npm run build                         # 类型检查与生产构建
```

欢迎贡献，请先阅读 [CONTRIBUTING.md](CONTRIBUTING.md)。安全问题请按 [SECURITY.md](SECURITY.md) 中的方式报告。

## 致谢

- [Henry](https://outsidetext.substack.com/p/how-does-a-blind-model-see-the-earth) 设计了这个实验，并写下了提示词。
- [Natural Earth](https://www.naturalearthdata.com/) 提供了真值所依据的公有领域地图数据。

Earthdots 是独立项目，与任何模型服务商均无关联。

## 许可证

[MIT](LICENSE)。第三方组件见 [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)。
