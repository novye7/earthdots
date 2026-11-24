# Field notes

Measurements from real runs made while building Earthdots, on 3 and 4 October 2026. They are a record of
what was observed on those days with those providers, kept so that the numbers quoted elsewhere in the
documentation can be traced. They are not a benchmark.

All runs used the 2° grid and the ground truth described in [Methodology](methodology.md). Chat models
were called through Alibaba Bailian at temperature 1 with `enable_thinking: false`. The System One model
was called through a third-party gateway.

## Full-grid runs

Each row is one run of all 16,200 coordinates. Every run ended with 16,200 valid answers; the last column
counts the automatic retries it took to get there. Time is the time the run was active, not counting
pauses.

| Model | Accuracy | Concurrency | Time | Tokens | Retries |
| --- | ---: | ---: | ---: | ---: | ---: |
| `deepseek-v4.1-flash` | 89.49% | 32 | 6 min 46 s | 680,400 | 0 |
| `qwen3.8-max-0902` | 87.84% | 100 | 5 min 25 s | 846,900 | 194 |
| `qwen3.8-max` | 87.61% | 100 | 2 min 45 s | 846,900 | 22 |
| `kimi-k3` | 83.43% | 100 | 4 min 15 s | 1,004,400 | 6 |
| `jev-latest` (System One) | 80.72% | 100 | 3 min 1 s | 6,306,300 | 0 |
| `jev-preview` (System One) | 80.72% | 100 | 3 min 25 s | 6,306,300 | 0 |
| `qwen3.7-flash` | 77.82% | 20 | 5 min 12 s | 846,900 | 0 |
| `qwen3.8-flash` | 74.20% | 32 | 9 min 27 s | 1,057,500 | 32 |
| `deepseek-v4-pro-0813` | 63.91% | 32 | 10 min 2 s | 680,400 | 0 |
| `qwen3.8-27b` | 63.50% | 100 | 3 min 46 s | 863,100 | 737 |
| `deepseek-v4-flash-0731` | 62.93% | 100 | 3 min 16 s | 680,400 | 0 |

Chat models used 42 to 65 tokens per coordinate, almost all of it the prompt. The one-word answer was
billed as a single token by seven of the nine chat models, as two by one and as seven by another.
A System One request is about seven times larger, at roughly 389 tokens per coordinate.

## Throughput against concurrency

Two samples of `qwen3.7-flash`, drawn at random from the 2° grid.

| | One request at a time | Ten at a time |
| --- | ---: | ---: |
| Requests | 100 | 200 |
| Wall time | 37.90 s | 7.75 s |
| Throughput | 2.64 points/s | 25.80 points/s |
| Latency, mean | 0.378 s | 0.372 s |
| Latency, 95th percentile | 0.507 s | 0.490 s |
| Valid answers | 100 of 100 | 200 of 200 |
| Tokens per point | 52.26 | 52.23 |

Ten workers were 9.8 times as fast as one, and latency per request did not change. Concurrency adds no
tokens: it changes how many requests are out at once, not what is asked.

A separate 500-point run of the System One model with 100 requests at a time finished in 7.84 s, or 63.8
points per second, with no rate-limit responses. Its latency was far less even: 1.49 s on average and
4.99 s at the 95th percentile.

## One model, the same points, three times

The same 100 coordinates were put to the System One model three times. It answered 74, 73 and 73 of them
correctly. That API has no temperature to set, and its answers still vary from call to call. A single run
is one sample, for any model.

## Two models, the same points

`jev-latest` and `qwen3.7-flash` were compared on the same 100 coordinates.

| | `qwen3.7-flash` right | `qwen3.7-flash` wrong |
| --- | ---: | ---: |
| **`jev-latest` right** | 66 | 7 |
| **`jev-latest` wrong** | 15 | 12 |

Their mistakes only partly overlap. Each model knew places the other did not, which is what makes
side-by-side maps worth looking at.

## Confidence and correctness

System One returns a confidence with each choice. On those 100 coordinates, the model's confidence
tracked whether it was right.

| Confidence | Points | Correct |
| --- | ---: | ---: |
| below 0.5 | 32 | 41% |
| 0.5 to 0.6 | 8 | 100% |
| 0.6 to 0.7 | 9 | 78% |
| 0.7 to 0.8 | 20 | 80% |
| 0.8 to 0.9 | 19 | 95% |
| 0.9 to 1.0 | 12 | 92% |

Mean confidence was 0.681 on correct answers and 0.377 on wrong ones. A hundred points is a small sample;
the table shows a tendency, not a calibration curve. Earthdots saves the confidence of every point, so the
same analysis can be made on a full run from its export.

## How the System One wording was chosen

Two phrasings were tried on the same 100 coordinates before settling on the one Earthdots sends.

- **A.** State: `A location on Earth's surface: {coordinate}`. Question: `Is this location over land or
  over water?`
- **B.** State: `Earth surface point at coordinates: {coordinate}`. Question: `According to real Earth
  geography, is this exact coordinate over land or over water?`

A scored 73% and B 74%, a difference well inside the run-to-run variation above. A was kept because it
says the same thing as the chat prompt, which keeps the two kinds of provider comparable.
