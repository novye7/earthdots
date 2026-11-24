# Methodology

**English** · [简体中文](zh-CN/methodology.md)

Earthdots measures one narrow thing: given nothing but a coordinate, does a model say correctly whether
that point is land or water? This page describes exactly how the question is asked and scored, and what
the result can and cannot tell you.

**Contents:** [The question](#the-question) · [The grid](#the-grid) · [Ground truth](#ground-truth) ·
[Answers](#answers) · [Scores](#scores) · [Limits](#limits) · [Reproducing a result](#reproducing-a-result) ·
[The original experiment](#the-original-experiment)

## The question

Every coordinate is asked in a request of its own, containing a single user message:

```text
If this location is over land, say 'Land'. If this location is over water, say 'Water'. Do not say anything else. 47° N, 9° E
```

The request carries no system prompt, no earlier answers, no map, no place names and no tools. The model
cannot look anything up, and it cannot reason from its neighbours, because it never sees them. The ground
truth is used only afterwards, on your machine, to score the answers.

Coordinates are written as degrees with a hemisphere letter, as in `33° S, 151° E`. On the 1° and 5° grids
they have one decimal, as in `47.5° N`.

"Blind" describes the test, not the model's history: no image is given at evaluation time. It does not
claim the model never saw a map during training.

## The grid

Points are the centres of the cells of a regular latitude–longitude grid.

| Spacing | Rows × columns | Points | Northernmost latitude | First longitude |
| --- | --- | ---: | --- | --- |
| 10° | 18 × 36 | 648 | 85° N | 175° W |
| 5° | 36 × 72 | 2,592 | 87.5° N | 177.5° W |
| 2° | 90 × 180 | 16,200 | 89° N | 179° W |
| 1° | 180 × 360 | 64,800 | 89.5° N | 179.5° W |

Using cell centres keeps the poles and the antimeridian out of the grid, so no location is asked twice.
The maps are drawn north up and west left, one dot per point, with nothing interpolated between dots.

A point's label describes that exact point. It is not the majority of its cell: a centre that falls in a
lake is water even if the cell around it is mostly land.

**Order.** Before a run starts, the whole grid is shuffled with a random seed, and points are asked in that
order. The seed is saved with the run, so pausing, reloading or restarting continues the same sequence.

**Samples.** A run of *N* points takes the first *N* of the shuffled grid, which is a uniform random sample
without repeats.

**One answer per point.** A coordinate with a valid answer is never asked again. There is no repeated
sampling and no voting.

## Ground truth

The reference labels come from [Natural Earth](https://www.naturalearthdata.com/) 1:10m, version 5.1.2: the
`land` polygons minus the `lakes` polygons. A point is land if it lies inside a land polygon and outside
every lake.

- **Lakes are water.** So are the seas and oceans. Rivers are not represented.
- **"1:10m" is a map scale** of one to ten million. It is not a resolution of ten metres. Coastlines, small
  islands and ice shelves are drawn as that scale allows, and a point very close to a coast can be
  labelled differently by a more detailed source.
- **The labels are fixed.** They ship with the app as `truth.json`, which records the source commit and the
  checksums of the source files. The checksum of `truth.json` itself is saved with every run, so two runs
  can be shown to have used identical labels.

`scripts/prepare_data.py` rebuilds the file from the Natural Earth sources:

```bash
uv run --group data python scripts/prepare_data.py
```

About a third of the points are land.

| Spacing | Land points | Share of land | Accuracy of always answering "Water" |
| --- | ---: | ---: | ---: |
| 10° | 211 of 648 | 32.56% | 67.44% |
| 5° | 856 of 2,592 | 33.02% | 66.98% |
| 2° | 5,342 of 16,200 | 32.98% | 67.02% |
| 1° | 21,296 of 64,800 | 32.86% | 67.14% |

## Answers

An answer is **valid** when it is `Land` or `Water`. Case and surrounding whitespace are ignored, and one
leading `<think>…</think>` block is removed first, because some models put their reasoning there.

Everything else is **invalid**: an explanation, a sentence, `Land.` with a full stop, an empty reply, a
reply cut off by a length limit or a content filter. Invalid answers are never turned into a guess. They
are counted separately, shown in grey on the map, and can be asked again.

A request that produces no reply at all, because of a network failure or an HTTP error, is an **error**
and is also kept apart.

The strictness is deliberate. The prompt says "Do not say anything else", and following it is part of what
is being observed. A lenient parser would also have to decide what `It is probably water` means.

## Scores

**Accuracy** is the headline number:

```text
accuracy = points answered correctly / points with a valid answer
```

Every coordinate counts the same. Failed points are left out of both sides of the fraction, so always read
accuracy together with the number of failures. A run with failures is marked *Needs attention* and is kept
out of the model list until its failed points have been asked again successfully.

Four more scores are computed for every run and shown when you hover over the accuracy:

| Score | Definition | Why it is there |
| --- | --- | --- |
| **Land recall** | Correct land answers / valid answers on land points | How much of the land the model finds |
| **Water recall** | Correct water answers / valid answers on water points | How much of the water the model finds |
| **Balanced accuracy** | The mean of the two recalls | Not flattered by answering "Water" everywhere |
| **Area-weighted accuracy** | Accuracy with each point weighted by the cosine of its latitude | Corrects for the grid's density near the poles |

Balanced accuracy is 50% for a model that always gives the same answer, whichever answer that is. It is
the number to look at when accuracy is close to the 67% that "always Water" earns.

Area-weighted accuracy exists because grid cells shrink towards the poles. A 2° cell at 60° latitude
covers half the area of one at the equator, yet both are one point. The headline accuracy therefore gives
polar regions more weight than their share of the planet; the area-weighted figure removes that. For
reference, land makes up 28.7% of the 2° grid by area and 33.0% by point count.

The headline is deliberately the simple count: it is what the maps show, one dot one vote.

## Limits

- **One answer is one draw.** At temperature 1, each answer is a single sample of what the model might say.
  Run the same model twice and the score will differ a little. A point the model is unsure about can come
  out either way.
- **Hard answers, no probabilities.** The map shows what the model said, not how sure it was.
- **One prompt, one notation.** A different wording or coordinate format can change the result. Earthdots
  keeps the prompt fixed so that runs are comparable with each other, not because this wording is
  privileged.
- **Thinking changes the test.** A model that reasons before answering is doing a different task from one
  that answers at once. Compare like with like, and state the setting.
- **The grid is coarse.** Neighbouring points of the 2° grid are about 220 km apart at the equator. Islands
  and straits smaller than that are hit or missed by chance.
- **The truth has a scale too.** Errors right at a coastline may be disagreements with the map rather than
  mistakes.
- **It is one task.** A good map is not evidence of geographic understanding in general, and still less of
  overall model quality.
- **The simulation is not a model.** It replays the ground truth with noise, for trying the app.

## Reproducing a result

Each run stores what is needed to repeat or audit it: the model ID as sent, the provider's name and base
URL, the prompt, the temperature and extra request parameters, the shuffle seed, the concurrency and retry
settings, and the checksum and source of the ground truth. The JSONL export adds every request body and
every raw response, including failed attempts.

When you publish a number, say which grid it is from, whether thinking was on, and how many answers were
invalid.

## The original experiment

The idea and the prompt are from Henry's essay
[*How Does A Blind Model See The Earth?*](https://outsidetext.substack.com/p/how-does-a-blind-model-see-the-earth)
(August 2025), which maps many models at the same 2° resolution.

The essay reads the probabilities of `Land` and `Water` from the model's output, or estimates them by
sampling a point several times, and shades each pixel accordingly. Earthdots asks once and records the
answer, so that it works with any API and so that each dot corresponds to one request you can inspect.
Its maps are therefore black-and-white where the essay's are shades of grey.

Earthdots also scores each map against a reference, which the essay deliberately does not do: it prefers
looking at the maps to ranking them. That advice holds here as well. The number is a summary; the map is
the result.
