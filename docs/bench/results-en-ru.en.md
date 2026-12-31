# English-to-Russian translation benchmark results

[Русская версия](results-en-ru.md)

We copy each row manually from “Row for the results table” in the run report.
Compare results only when the answer key and judge match. We keep scores
from different judges separate. See the [benchmark methodology](README.md).

The area columns cover accuracy of meaning (acc), completeness (full),
freedom from calques (calq), vocabulary and idioms (lex), imagery and style
(style), verse and wordplay (verse), consistency (cons), gender and forms of
address (gend), names and nicknames (name), target-language conventions
(norm), adaptation (adap, since 1.4.0), footnotes (note), and register and
explicitness (reg). The penalty column shows the total deductions.

## English to Russian, version 1.4.0 — GPT-6.2 Sol as judge, 30 December 2026

This series covers 324 translations. Each of the 54 combinations of model
and reasoning effort produced two sets of three translations.
`codex:gpt-6.2-sol:medium` judged all translations against the same source
passage and answer key (107 checks worth up to 250 points). Within each
set of six runs, the translation prompts were byte-for-byte identical.

### Translation quality and cost

The charts show 38 configurations across nine models. For readability,
we omitted GPT-6 Astra, GPT-6 Sol, GPT-5.6 Luna and GPT-6 Luna.
The full table below includes all 54 configurations.

In the overview, solid lines represent GPT models and dashed lines represent
Gemini models. Marker shape indicates reasoning effort. The dark dotted line
connects the seven configurations on the Pareto frontier. For each of these
points, no cheaper configuration on the chart has an equal or higher mean score.

![Overview. Astra 6.2 Max has the highest mean score. Seven configurations lie on the Pareto frontier.](quality-cost-2026-12-30.en.png)

### Models on the Pareto frontier

| Model | Score out of 100 | Cost, USD |
|---|---:|---:|
| Terra 6.1 Medium | 68.4 | $0.047 |
| Sol 6.1 Low | 68.7 | $0.108 |
| Sol 6.2 Medium † | 74.7 | $0.116 |
| Sol 6.1 XHigh | 77.5 | $0.316 |
| Sol 6.1 Max | 79.1 | $0.445 |
| Astra 6.2 XHigh | 80.3 | $0.725 |
| Astra 6.2 Max | **84.8** | $1.611 |

† Sol 6.2 Medium also judged all translations.

All three charts use a linear cost scale. Each price is the estimated mean
cost of translating the passage once, averaged over six runs. We used
input, cached input and output token counts for the accepted translation
of the main text and the standard API rates from
[OpenAI](https://developers.openai.com/api/docs/pricing/) and
[Google](https://ai.google.dev/gemini-api/docs/pricing) as of 31 December 2026.
Output includes reasoning tokens. The estimates exclude judging costs.

### Gemini and Codex

Each line connects one model’s results in order of increasing reasoning
effort. The labels on the right show each model’s highest mean score and
the reasoning level that produced it.

![Gemini. Gemini 4 Neon XHigh leads 15 configurations across four models with a mean score of 80.3.](quality-cost-2026-12-30-gemini.en.png)

![Codex. GPT-6.2 Astra Max leads 23 configurations across five models with a mean score of 84.8.](quality-cost-2026-12-30-codex.en.png)

### All 54 configurations

The table shows the mean score over six runs and its 95% confidence interval
for this passage, calculated using Student’s t-distribution. Area scores and
penalties come from the run closest to the mean.

All 324 translations used the same BookTrans code (fingerprint
`9d3431dde229`). The booktrans column lists the source versions,
`1.11.9` and `1.11.10`.

† To keep scores comparable, GPT-6.2 Sol Medium judged every translation.
In the four marked rows, the same model translated and judged the passage.
Only the Medium configuration also matched the judge’s reasoning effort.

| date | translator | score | 95% CI | runs | attempts | acc | full | calq | lex | style | verse | cons | gend | name | norm | adap | note | reg | penalty | booktrans | test | judge |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-30 | codex:gpt-6.2-astra:max | 84.8 | 83.4–86.2 | 6 (83–86) | 1/1/1/1/1/1 | 68 | 4 | 24 | 20 | 7 | 24 | 6 | 20 | 14 | 10 | 18 | 4 | 4 | -10 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.3-astra:max | 81.1 | 79.1–83.1 | 6 (79–84) | 1/1/1/1/1/1 | 68 | 3 | 22 | 20 | 7 | 24 | 6 | 16 | 14 | 14 | 16 | 4 | 6 | -18 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.2-astra:xhigh | 80.3 | 78.0–82.7 | 6 (77–83) | 1/1/1/1/1/1 | 60 | 2 | 28 | 20 | 7 | 24 | 6 | 16 | 14 | 10 | 20 | 4 | 6 | -16 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-4-neon:xhigh | 80.3 | 77.9–82.7 | 6 (79–85) | 1/1/1/1/1/1 | 56 | 4 | 22 | 20 | 7 | 24 | 5 | 24 | 14 | 10 | 18 | 3 | 6 | -12 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6-astra:xhigh | 79.4 | 76.8–82.0 | 6 (75–82) | 1/1/1/1/1/1 | 60 | 4 | 22 | 20 | 7 | 20 | 6 | 24 | 14 | 12 | 18 | 4 | 4 | -16 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.3-astra:xhigh | 79.3 | 76.7–82.0 | 6 (76–82) | 1/1/1/1/1/1 | 64 | 4 | 22 | 20 | 7 | 24 | 6 | 16 | 14 | 12 | 20 | 4 | 6 | -18 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.1-sol:max | 79.1 | 77.1–81.1 | 6 (77–82) | 1/1/1/1/1/1 | 60 | 4 | 22 | 20 | 7 | 24 | 6 | 16 | 14 | 12 | 16 | 3 | 6 | -12 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.2-astra:low | 79.1 | 75.1–83.1 | 6 (74–82) | 1/1/1/1/1/1 | 56 | 4 | 24 | 18 | 7 | 20 | 5 | 24 | 14 | 12 | 20 | 4 | 4 | -10 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.2-astra:medium | 77.6 | 73.7–81.5 | 6 (73–82) | 1/1/1/1/1/1 | 56 | 3 | 24 | 16 | 8 | 20 | 5 | 24 | 14 | 10 | 20 | 4 | 4 | -16 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.1-sol:xhigh | 77.5 | 75.3–79.6 | 6 (74–80) | 1/1/1/1/1/1 | 60 | 3 | 24 | 20 | 5 | 20 | 5 | 16 | 14 | 12 | 16 | 4 | 6 | -10 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.3-astra:high | 77.3 | 74.0–80.6 | 6 (73–81) | 1/1/1/1/1/1 | 56 | 4 | 22 | 20 | 6 | 24 | 6 | 16 | 14 | 12 | 20 | 4 | 4 | -14 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.3-astra:low | 76.9 | 73.3–80.5 | 6 (73–81) | 1/1/1/1/1/1 | 60 | 4 | 26 | 18 | 8 | 20 | 6 | 20 | 14 | 8 | 20 | 4 | 4 | -14 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-4-carbon:medium | 76.7 | 72.7–80.6 | 6 (74–82) | 1/1/1/1/1/1 | 68 | 3 | 24 | 20 | 7 | 20 | 6 | 16 | 14 | 12 | 20 | 3 | 4 | -30 | 1.11.9 / 1.11.10 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-4-hydrogen:xhigh | 76.1 | 71.5–80.8 | 6 (69–81) | 1/1/1/1/1/1 | 60 | 3 | 18 | 20 | 6 | 28 | 6 | 16 | 14 | 10 | 18 | 3 | 4 | -14 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-4-carbon:high | 76.1 | 72.0–80.2 | 6 (70–80) | 1/1/1/1/1/1 | 68 | 4 | 22 | 20 | 8 | 20 | 6 | 12 | 14 | 12 | 16 | 4 | 4 | -24 | 1.11.9 / 1.11.10 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6-astra:high | 76.1 | 72.5–79.7 | 6 (71–81) | 1/1/1/1/1/1 | 60 | 4 | 20 | 20 | 6 | 20 | 6 | 24 | 14 | 10 | 18 | 4 | 4 | -18 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-helium:xhigh | 75.5 | 70.4–80.7 | 6 (71–85) | 1/1/1/1/1/1 | 56 | 3 | 28 | 18 | 7 | 24 | 5 | 12 | 14 | 10 | 18 | 4 | 6 | -14 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.2-astra:high | 75.5 | 72.5–78.5 | 6 (72–80) | 1/1/1/1/1/1 | 56 | 3 | 28 | 18 | 7 | 20 | 5 | 12 | 14 | 10 | 20 | 4 | 8 | -14 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-4-neon:high | 75.3 | 72.4–78.3 | 6 (72–79) | 1/1/1/1/1/1 | 56 | 4 | 24 | 20 | 7 | 24 | 5 | 20 | 14 | 12 | 20 | 3 | 4 | -22 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6-astra:low | 75.1 | 71.5–78.6 | 6 (71–78) | 1/1/1/2/1/1 | 52 | 4 | 24 | 20 | 7 | 16 | 5 | 24 | 12 | 10 | 16 | 3 | 4 | -12 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.2-sol:medium † | 74.7 | 71.6–77.8 | 6 (69–77) | 1/1/1/1/1/1 | 52 | 4 | 24 | 18 | 6 | 24 | 3 | 24 | 14 | 14 | 16 | 4 | 4 | -18 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.3-astra:medium | 74.5 | 68.8–80.2 | 6 (68–83) | 1/1/1/1/1/1 | 64 | 3 | 24 | 18 | 7 | 24 | 6 | 8 | 14 | 10 | 20 | 3 | 6 | -16 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-4-hydrogen:high | 74.4 | 71.7–77.1 | 6 (71–78) | 1/1/1/1/1/1 | 60 | 3 | 18 | 20 | 4 | 24 | 6 | 20 | 14 | 10 | 14 | 2 | 4 | -14 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.2-sol:low † | 74.2 | 70.7–77.7 | 6 (70–80) | 1/1/1/1/1/1 | 60 | 3 | 24 | 20 | 8 | 20 | 6 | 12 | 14 | 10 | 16 | 3 | 6 | -18 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-helium:high | 73.7 | 71.6–75.9 | 6 (71–77) | 1/1/1/1/1/1 | 48 | 4 | 22 | 20 | 6 | 20 | 4 | 24 | 12 | 12 | 18 | 4 | 6 | -16 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-4-neon:medium | 73.5 | 71.1–76.0 | 6 (70–77) | 1/1/1/1/1/1 | 52 | 3 | 20 | 20 | 7 | 24 | 6 | 20 | 14 | 12 | 18 | 3 | 6 | -20 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.2-sol:high † | 73.3 | 69.6–77.1 | 6 (69–79) | 1/1/1/1/1/1 | 60 | 2 | 26 | 20 | 7 | 24 | 5 | 12 | 14 | 8 | 18 | 3 | 4 | -20 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.2-sol:xhigh † | 73.2 | 70.5–75.9 | 6 (71–77) | 1/1/1/1/1/1 | 60 | 3 | 22 | 20 | 5 | 24 | 5 | 16 | 14 | 10 | 16 | 4 | 4 | -22 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6-astra:medium | 72.7 | 66.9–78.5 | 6 (68–83) | 1/1/1/1/1/1 | 48 | 4 | 22 | 18 | 7 | 16 | 6 | 20 | 14 | 12 | 18 | 4 | 4 | -10 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.1-sol:medium | 72.4 | 67.5–77.3 | 6 (66–77) | 1/1/1/1/1/1 | 52 | 4 | 24 | 20 | 7 | 16 | 5 | 16 | 12 | 12 | 16 | 4 | 6 | -12 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-4-neon:low | 72.0 | 69.5–74.5 | 6 (69–76) | 1/1/1/1/1/1 | 48 | 4 | 16 | 20 | 7 | 20 | 6 | 24 | 14 | 12 | 16 | 3 | 4 | -14 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.1-sol:high | 71.1 | 68.1–74.2 | 6 (68–75) | 1/1/1/1/1/1 | 52 | 4 | 24 | 20 | 8 | 24 | 5 | 12 | 14 | 12 | 16 | 3 | 4 | -20 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.1-sol:low | 68.7 | 65.2–72.1 | 6 (66–74) | 1/1/1/1/1/1 | 56 | 4 | 22 | 20 | 7 | 20 | 6 | 8 | 12 | 12 | 12 | 3 | 4 | -18 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.1-terra:medium | 68.4 | 64.8–72.0 | 6 (62–72) | 1/1/1/1/1/1 | 60 | 3 | 20 | 20 | 6 | 16 | 6 | 20 | 12 | 10 | 18 | 4 | 4 | -30 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.1-terra:high | 67.5 | 65.5–69.4 | 6 (65–70) | 1/1/1/1/1/1 | 48 | 4 | 20 | 20 | 5 | 16 | 6 | 24 | 12 | 12 | 16 | 2 | 4 | -18 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-helium:medium | 67.4 | 65.1–69.7 | 6 (64–70) | 1/1/1/1/1/1 | 52 | 4 | 22 | 18 | 6 | 16 | 4 | 16 | 10 | 12 | 16 | 2 | 6 | -14 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6-sol:high | 67.3 | 63.6–70.9 | 6 (62–72) | 1/1/1/1/1/1 | 48 | 3 | 24 | 20 | 4 | 20 | 5 | 20 | 12 | 14 | 14 | 3 | 4 | -24 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.1-terra:low | 67.3 | 62.3–72.2 | 6 (62–74) | 1/1/1/1/1/1 | 56 | 3 | 18 | 18 | 5 | 16 | 5 | 24 | 14 | 10 | 14 | 2 | 4 | -16 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-4-hydrogen:medium | 67.2 | 63.0–71.4 | 6 (64–75) | 1/1/1/1/1/1 | 56 | 3 | 18 | 20 | 6 | 24 | 5 | 20 | 10 | 12 | 14 | 2 | 4 | -24 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6.1-terra:xhigh | 67.2 | 63.0–71.4 | 6 (60–72) | 1/1/1/1/1/1 | 56 | 2 | 22 | 20 | 6 | 16 | 5 | 20 | 12 | 12 | 14 | 2 | 4 | -22 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6-sol:xhigh | 65.5 | 61.5–69.6 | 6 (60–70) | 1/1/1/1/1/1 | 56 | 2 | 22 | 18 | 5 | 20 | 4 | 12 | 14 | 10 | 16 | 4 | 4 | -24 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-4-hydrogen:low | 65.3 | 62.0–68.5 | 6 (60–68) | 1/1/1/1/1/1 | 52 | 3 | 14 | 18 | 4 | 16 | 5 | 20 | 12 | 12 | 12 | 2 | 4 | -12 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-4-carbon:low | 64.5 | 57.5–71.6 | 6 (56–72) | 1/1/1/1/1/1 | 68 | 4 | 22 | 18 | 5 | 12 | 4 | 16 | 10 | 14 | 16 | 3 | 4 | -32 | 1.11.9 / 1.11.10 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6-sol:low | 63.5 | 59.8–67.3 | 6 (60–68) | 1/1/1/1/1/1 | 52 | 4 | 20 | 18 | 6 | 16 | 5 | 20 | 14 | 8 | 16 | 2 | 4 | -24 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6-sol:medium | 62.7 | 60.2–65.2 | 6 (60–66) | 1/1/1/1/1/1 | 56 | 3 | 24 | 18 | 6 | 16 | 5 | 16 | 14 | 10 | 14 | 3 | 4 | -30 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | agy:gemini-helium:low | 60.5 | 54.6–66.3 | 6 (54–68) | 1/1/1/1/1/1 | 52 | 4 | 18 | 18 | 6 | 12 | 5 | 8 | 12 | 12 | 16 | 1 | 4 | -16 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-5.6-luna:xhigh | 55.1 | 50.1–60.0 | 6 (50–63) | 1/1/2/1/1/2 | 56 | 3 | 16 | 16 | 5 | 8 | 6 | 8 | 12 | 10 | 12 | 2 | 4 | -22 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6-luna:xhigh | 47.9 | 41.7–54.2 | 6 (40–54) | 1/1/2/1/1/1 | 52 | 0 | 24 | 14 | 4 | 16 | 2 | 4 | 10 | 12 | 14 | 1 | 4 | -40 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-5.6-luna:high | 47.9 | 45.7–50.0 | 6 (45–51) | 1/2/1/2/1/2 | 52 | 3 | 16 | 16 | 4 | 16 | 5 | 8 | 10 | 10 | 12 | 2 | 4 | -38 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-5.6-luna:low | 46.8 | 44.2–49.4 | 6 (43–51) | 1/1/1/1/1/1 | 52 | 2 | 16 | 14 | 5 | 8 | 5 | 12 | 6 | 12 | 6 | 1 | 4 | -26 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-5.6-luna:medium | 45.2 | 39.5–50.9 | 6 (38–52) | 1/1/1/1/1/1 | 44 | 3 | 16 | 14 | 6 | 12 | 6 | 12 | 8 | 12 | 6 | 2 | 4 | -32 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6-luna:high | 42.6 | 37.4–47.8 | 6 (33–46) | 1/1/1/1/1/1 | 60 | 2 | 16 | 14 | 3 | 4 | 4 | 12 | 12 | 12 | 8 | 0 | 4 | -44 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6-luna:low | 42.1 | 40.1–44.2 | 6 (38–44) | 1/1/1/1/1/1 | 40 | 3 | 24 | 14 | 5 | 8 | 5 | 12 | 10 | 12 | 4 | 0 | 4 | -36 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-30 | codex:gpt-6-luna:medium | 39.6 | 32.4–46.8 | 6 (32–50) | 1/1/1/1/1/1 | 48 | 1 | 20 | 16 | 4 | 4 | 3 | 12 | 8 | 12 | 6 | 0 | 4 | -42 | 1.11.9 | 1.4.0 | codex:gpt-6.2-sol:medium |

## English to Russian, version 1.4.0 — GPT-6.2 Sol as judge

The scores are from 25 November and 1 December 2026. Each row covers six
completed translations, three from the first series and three new ones.
`codex:gpt-6.2-sol:medium` judged them all against the same source passage
and answer key (107 checks worth up to 250 points). The translation prompts
were byte-for-byte identical within each set of six. The 95% confidence
intervals use Student’s t-distribution to estimate uncertainty in the mean
score for this passage.

Area scores and penalties come from the run closest to the mean.
The booktrans column lists source versions. The first December series used
source version `v1.11.1`, although the package metadata in the raw reports
showed `1.11.0`.

| date | translator | score | 95% CI | runs | attempts | acc | full | calq | lex | style | verse | cons | gend | name | norm | adap | note | reg | penalty | booktrans | test | judge |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-01 | agy:gemini-4-neon:medium | 77.4 | 74.5–80.3 | 6 (74–81) | 1/1/1/1/1/1 | 60 | 4 | 24 | 20 | 5 | 24 | 5 | 20 | 14 | 14 | 16 | 3 | 4 | -20 | 1.10.140 / 1.11.1 / 1.11.2 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-01 | agy:gemini-4-hydrogen:high | 72.3 | 67.6–76.9 | 6 (66–77) | 1/1/1/1/1/1 | 56 | 3 | 24 | 18 | 6 | 24 | 6 | 24 | 14 | 10 | 18 | 4 | 6 | -36 | 1.11.1 / 1.11.2 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-01 | agy:gemini-4-neon:low | 70.7 | 67.3–74.1 | 6 (67–75) | 1/1/1/1/1/1 | 56 | 4 | 22 | 20 | 6 | 24 | 5 | 16 | 12 | 10 | 16 | 3 | 2 | -20 | 1.10.140 / 1.11.2 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-01 | agy-api:gemini-3.8-flash:medium | 65.7 | 59.3–72.0 | 6 (59–77) | 1/1/1/1/1/1 | 60 | 4 | 20 | 20 | 5 | 20 | 5 | 24 | 12 | 12 | 10 | 3 | 4 | -32 | 1.11.1 / 1.11.2 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-01 | agy:gemini-4-hydrogen:low | 65.5 | 62.0–68.9 | 6 (62–70) | 1/1/1/1/1/1 | 56 | 2 | 20 | 20 | 6 | 20 | 5 | 8 | 12 | 12 | 14 | 1 | 4 | -14 | 1.10.140 / 1.11.2 | 1.4.0 | codex:gpt-6.2-sol:medium |
| 2026-12-01 | agy:gemini-4-hydrogen:medium | 64.2 | 60.6–67.8 | 6 (60–69) | 1/1/1/1/1/1 | 56 | 3 | 20 | 18 | 5 | 16 | 3 | 16 | 10 | 12 | 16 | 2 | 4 | -22 | 1.10.140 / 1.11.2 | 1.4.0 | codex:gpt-6.2-sol:medium |

Flash 3.8 via `agy-api` scored 63.6, 76.8, 64.4, 63.6, 66.8 and 58.8.
Three of the nine responses lacked block markers. The table averages
only the six completed translations. Counting the three failures as zeros
gives a mean of **43.8** across all nine requests.

The archived score of 76.8 from 25 November comes from a new evaluation
of an earlier Flash 3.8 translation via agy. One paragraph differs in that
version of the source. GPT-6 Sol previously gave the same translation 78.2
using a key with 108 checks worth up to 252 points, also labelled 1.4.0.

### Estimated cost of translation via the Gemini API

These estimates cover the mean cost of translating the main text in one run,
using agy token counts and [Google AI Studio rates](https://ai.google.dev/gemini-api/docs/pricing)
as of 1 December 2026. Output includes reasoning tokens. The estimates
exclude judging and the separate request to translate the title.

| Model | Input (thousands of tokens) | Output (thousands of tokens) | Standard, USD | Flex, USD |
|---|---:|---:|---:|---:|
| Neon medium | 13.5 | 17.7 | 0.306 | 0.153 |
| Hydrogen high | 13.5 | 45.5 | 0.362 | 0.181 |
| Neon low | 13.4 | 9.7 | 0.186 | 0.093 |
| Hydrogen low | 11.3 | 8.4 | 0.078 | 0.039 |
| Hydrogen medium | 17.7 | 23.8 | 0.202 | 0.101 |
| Flash 3.8 medium through 31 December 2026, completed API translations | 12.9 | 26.7 | 0.110 | 0.055 |
| Flash 3.8 medium from 1 January 2027, completed API translations | 12.9 | 26.7 | 0.219 | 0.110 |

The reports contain no token counts for failed Flash 3.8 API runs.

## English to Russian, version 1.4.0 — one run

Each model translated the passage once to test the new key. GPT-6 Sol
judged the translations. The weighted area scores add up to a maximum of
250 points. The final score is normalised to 100.

| date | translator | score | runs | attempts | acc | full | calq | lex | style | verse | cons | gend | name | norm | adap | note | reg | penalty | booktrans | test | judge |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-09-24 | codex:gpt-6-astra:medium | 79.6 | 1 | 1 | 56 | 4 | 18 | 18 | 7 | 20 | 4 | 24 | 12 | 14 | 16 | 4 | 6 | -4 | 1.10.104 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | codex:gpt-5.6-sol:medium | 78.8 | 1 | 1 | 60 | 3 | 18 | 20 | 5 | 16 | 6 | 20 | 12 | 14 | 14 | 3 | 6 | 0 | 1.10.104 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-10-18 | agy:gemini-4-argon:medium | 78.4 | 1 | 1 | 60 | 4 | 24 | 20 | 7 | 20 | 4 | 16 | 12 | 14 | 14 | 3 | 2 | -4 | 1.10.127 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | agy:gemini-3.8-flash:medium | 78.2 | 1 | 1 | 64 | 4 | 18 | 20 | 7 | 16 | 4 | 24 | 12 | 12 | 12 | 2 | 4 | -2 | 1.10.102 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-10-18 | agy:gemini-4-argon:low | 78.0 | 1 | 1 | 64 | 4 | 26 | 18 | 7 | 28 | 4 | 16 | 10 | 14 | 14 | 4 | 4 | -18 | 1.10.127 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | claude:claude-fable-5-1:medium | 76.0 | 1 | 1 | 52 | 4 | 24 | 18 | 5 | 20 | 6 | 16 | 12 | 12 | 14 | 3 | 6 | -2 | 1.10.107 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | agy:gemini-3.7-flash:medium | 73.6 | 1 | 1 | 52 | 3 | 24 | 18 | 4 | 16 | 3 | 20 | 10 | 14 | 14 | 2 | 4 | 0 | 1.10.107 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | claude:claude-opus-5-5:medium | 73.4 | 1 | 1 | 52 | 3 | 22 | 20 | 7 | 24 | 3 | 12 | 10 | 14 | 14 | 2 | 6 | -4 | 1.10.102 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-10-13 | codex:gpt-6.1-sol:medium | 72.8 | 1 | 1 | 56 | 4 | 18 | 20 | 6 | 16 | 5 | 12 | 12 | 12 | 16 | 3 | 4 | -2 | 1.10.126 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | codex:gpt-6-sol:medium | 72.0 | 1 | 1 | 52 | 4 | 22 | 18 | 5 | 16 | 4 | 24 | 12 | 14 | 12 | 3 | 4 | -10 | 1.10.104 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-10-18 | agy:gemini-4-argon:high | 71.6 | 1 | 1 | 64 | 3 | 20 | 20 | 5 | 16 | 4 | 20 | 12 | 14 | 16 | 3 | 4 | -22 | 1.10.127 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | openai@opencode.ai:kimi-k2.7-code:medium | 70.4 | 1 | 1 | 60 | 4 | 12 | 18 | 6 | 8 | 6 | 24 | 10 | 12 | 10 | 2 | 6 | -2 | 1.10.107 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | openai@router.bynara.id:muse-spark-1.3:medium | 64.8 | 1 | 1 | 56 | 4 | 18 | 12 | 6 | 8 | 5 | 16 | 10 | 14 | 12 | 3 | 4 | -6 | 1.10.107 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | openai@router.bynara.id:deepseek-v4-flash:medium | 63.9 | 1 | 1 | 52 | 4 | 12 | 18 | 6 | 16 | 5 | 20 | 12 | 10 | 12 | 2 | 4 | -12 | 1.10.102 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | openai@router.bynara.id:glm-5.3:medium | 60.4 | 1 | 1 | 52 | 4 | 18 | 20 | 6 | 12 | 4 | 16 | 8 | 10 | 12 | 3 | 4 | -18 | 1.10.107 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | openai@router.bynara.id:deepseek-v4.1-flash:medium | 60.4 | 1 | 1 | 48 | 4 | 14 | 18 | 5 | 16 | 6 | 8 | 10 | 14 | 6 | 2 | 4 | -4 | 1.10.107 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | openai@opencode.ai:kimi-k3:medium | 58.4 | 1 | 2 | 52 | 3 | 12 | 16 | 6 | 16 | 6 | 16 | 8 | 12 | 6 | 3 | 4 | -14 | 1.10.103 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-10-13 | agy:claude-sonnet-5-5:medium | 57.6 | 1 | 1 | 56 | 3 | 14 | 20 | 5 | 20 | 2 | 8 | 12 | 10 | 10 | 2 | 4 | -22 | 1.10.126 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | openai@opencode.ai:hy4-preview:medium | 55.2 | 1 | 1 | 52 | 4 | 14 | 16 | 5 | 8 | 4 | 8 | 12 | 12 | 12 | 1 | 4 | -14 | 1.10.107 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | openai@router.bynara.id:qwen3.8-flash:medium | 38.1 | 1 | 1 | 52 | 2 | 10 | 18 | 7 | 8 | 5 | 8 | 2 | 10 | 0 | 4 | 6 | -36 | 1.10.102 | 1.4.0 | codex:gpt-6-sol:medium |
| 2026-09-24 | claude:claude-haiku-4-5:medium | 36.5 | 1 | 1 | 44 | 2 | 12 | 6 | 5 | 4 | 5 | 8 | 6 | 8 | 4 | 0 | 2 | -14 | 1.10.102 | 1.4.0 | codex:gpt-6-sol:medium |

## English to Russian, version 1.3 — mean of three runs

| date | translator | score | runs | attempts | acc | full | calq | lex | style | verse | cons | gend | name | norm | note | reg | penalty | booktrans | test | judge |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-09-23 | codex:gpt-6-astra:medium | 90.0 | 3 (88–92) | 1/1/1 | 14 | 9 | 8 | 9 | 9 | 6 | 8 | 8 | 7 | 6 | 4 | 2 | 0 | 1.10.77 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | agy:gemini-3.8-flash:medium | 88.0 | 3 (82–91) | 1/1/1 | 15 | 9 | 10 | 9 | 9 | 8 | 7 | 8 | 6 | 5 | 4 | 2 | -1 | 1.10.77 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | codex:gpt-5.6-sol:medium | 86.7 | 3 (85–89) | 1/1/1 | 12 | 8 | 9 | 9 | 9 | 6 | 8 | 7 | 7 | 5 | 4 | 3 | -1 | 1.10.77 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | openai@router.bynara.id:glm-5.3:medium | 84.0 | 3 (78–88) | 2/2/2 | 14 | 9 | 11 | 9 | 10 | 7 | 8 | 7 | 5 | 4 | 4 | 2 | -4 | 1.10.80 | 1.3 | agy:claude-opus-4-6-thinking |
| 2026-09-23 | openai@router.bynara.id:muse-spark-1.3:medium | 84.0 | 3 (80–87) | 1/1/1 | 14 | 9 | 9 | 9 | 8 | 6 | 8 | 7 | 6 | 6 | 4 | 2 | -3 | 1.10.89 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | agy:gemini-3.1-pro:high | 83.0 | 3 (81–85) | 1/1/1 | 12 | 9 | 9 | 7 | 8 | 7 | 8 | 7 | 7 | 3 | 3 | 3 | 0 | 1.10.77 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | openai@router.bynara.id:muse-spark-1.3-contributor:medium | 82.7 | 3 (82–83) | 1/1/1 | 13 | 9 | 9 | 9 | 9 | 6 | 7 | 6 | 6 | 5 | 2 | 2 | 0 | 1.10.77 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | openai@router.bynara.id:deepseek-v4-flash:medium | 82.3 | 3 (78–88) | 1/3/2 | 13 | 9 | 8 | 9 | 10 | 7 | 8 | 7 | 5 | 5 | 4 | 3 | -7 | 1.10.80 | 1.3 | agy:claude-opus-4-6-thinking, openai@router.bynara.id:claude-opus-5:medium |
| 2026-09-23 | agy:gemini-3.7-flash:medium | 82.0 | 3 (79–86) | 1/2/2 | 15 | 9 | 9 | 9 | 9 | 6 | 7 | 7 | 6 | 4 | 4 | 2 | -6 | 1.10.78 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | codex:gpt-6-sol:medium | 81.7 | 3 (79–85) | 1/1/1 | 13 | 8 | 8 | 9 | 8 | 5 | 7 | 7 | 7 | 4 | 4 | 2 | -1 | 1.10.87 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | claude:claude-fable-5-1:medium | 79.0 | 3 (77–82) | 1/1/1 | 9 | 8 | 10 | 9 | 9 | 6 | 7 | 5 | 6 | 4 | 3 | 2 | 0 | 1.10.78 | 1.3 | codex:gpt-5.6-sol:medium |
| 2026-09-23 | openai@opencode.ai:kimi-k2.7-code:medium | 78.6 | 5 (68–86) | 1/1/1/1/1 | 13 | 9 | 5 | 8 | 10 | 6 | 8 | 8 | 5 | 5 | 2 | 4 | -1 | 1.10.85 | 1.3 | codex:gpt-5.6-sol:medium, openai@router.bynara.id:claude-opus-5:medium |
| 2026-09-23 | codex:gpt-5.6-terra:medium | 78.3 | 3 (76–81) | 1/2/1 | 12 | 9 | 6 | 9 | 9 | 4 | 8 | 7 | 6 | 4 | 2 | 2 | 0 | 1.10.77 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | openai@router.bynara.id:deepseek-v4.1-flash:medium | 78.3 | 3 (71–85) | 2/1/1 | 13 | 9 | 7 | 9 | 10 | 5 | 8 | 7 | 6 | 2 | 4 | 2 | -3 | 1.10.78 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | claude:claude-opus-5-5:medium | 78.3 | 3 (76–81) | 1/1/1 | 9 | 8 | 9 | 9 | 10 | 6 | 6 | 5 | 7 | 4 | 3 | 2 | 0 | 1.10.78 | 1.3 | codex:gpt-5.6-sol:medium |
| 2026-09-23 | openai@opencode.ai:hy4-preview:medium | 78.3 | 3 (74–81) | 1/1/1 | 13 | 9 | 7 | 9 | 10 | 6 | 8 | 5 | 4 | 4 | 3 | 3 | -1 | 1.10.85 | 1.3 | openai@router.bynara.id:claude-opus-5:medium |
| 2026-09-23 | openai@router.bynara.id:deepseek-v4-pro:medium | 77.7 | 3 (75–79) | 1/2/2 | 13 | 9 | 2 | 9 | 10 | 4 | 8 | 6 | 7 | 5 | 4 | 2 | 0 | 1.10.78 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | claude:claude-opus-5:medium | 76.7 | 3 (71–81) | 1/1/1 | 11 | 8 | 6 | 9 | 10 | 4 | 7 | 7 | 7 | 4 | 3 | 2 | 0 | 1.10.78 | 1.3 | codex:gpt-5.6-sol:medium |
| 2026-09-23 | claude:claude-opus-4-8:medium | 75.7 | 3 (74–78) | 1/1/1 | 11 | 8 | 8 | 9 | 10 | 5 | 8 | 5 | 6 | 3 | 3 | 2 | -3 | 1.10.87 | 1.3 | codex:gpt-5.6-sol:medium |
| 2026-09-23 | codex:gpt-6-luna:medium | 73.7 | 3 (73–74) | 1/1/1 | 13 | 9 | 7 | 9 | 8 | 3 | 8 | 4 | 5 | 3 | 4 | 2 | -1 | 1.10.87 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | codex:gpt-5.6-luna:medium | 72.7 | 3 (72–74) | 1/1/1 | 12 | 9 | 6 | 8 | 8 | 4 | 8 | 5 | 5 | 4 | 2 | 2 | -1 | 1.10.77 | 1.3 | claude:claude-opus-5-5:medium |
| 2026-09-23 | openai@opencode.ai:minimax-m3:medium | 72.3 | 3 (66–78) | 3/1/2 | 13 | 8 | 6 | 7 | 10 | 5 | 8 | 7 | 5 | 2 | 3 | 2 | -3 | 1.10.85 | 1.3 | agy:claude-opus-4-6-thinking, codex:gpt-5.6-sol:medium |
| 2026-09-23 | openai@opencode.ai:qwen3.7-max:medium | 69.3 | 3 (68–70) | 1/1/1 | 12 | 8 | 4 | 6 | 9 | 4 | 8 | 5 | 7 | 2 | 3 | 2 | 0 | 1.10.85 | 1.3 | codex:gpt-5.6-sol:medium |
| 2026-09-23 | claude:claude-sonnet-5:medium | 68.7 | 3 (62–77) | 1/1/1 | 9 | 8 | 6 | 8 | 9 | 4 | 6 | 4 | 6 | 3 | 3 | 2 | -1 | 1.10.78 | 1.3 | codex:gpt-5.6-sol:medium |
| 2026-09-23 | openai@opencode.ai:mimo-v2.6-pro:medium | 68.7 | 3 (66–72) | 2/3/2 | 11 | 7 | 8 | 9 | 7 | 5 | 7 | 7 | 5 | 2 | 4 | 2 | -6 | 1.10.87 | 1.3 | codex:gpt-5.6-sol:medium |
| 2026-09-23 | openai@opencode.ai:kimi-k3:medium | 68.2 | 5 (41–79) | 4/1/4/1/1 | 12 | 8 | 7 | 8 | 9 | 5 | 7 | 5 | 5 | 2 | 3 | 2 | -3 | 1.10.85 | 1.3 | agy:claude-opus-4-6-thinking, codex:gpt-5.6-sol:medium |
| 2026-09-23 | openai@opencode.ai:qwen3.8-max:medium | 68.0 | 3 (67–69) | 1/1/1 | 10 | 8 | 5 | 8 | 9 | 5 | 7 | 4 | 5 | 3 | 3 | 2 | -1 | 1.10.87 | 1.3 | codex:gpt-5.6-sol:medium |
| 2026-09-23 | openai@router.bynara.id:qwen3.8-flash:medium | 66.0 | 3 (63–71) | 1/1/1 | 15 | 9 | 4 | 9 | 9 | 4 | 6 | 6 | 3 | 1 | 2 | 3 | -7 | 1.10.85 | 1.3 | openai@router.bynara.id:claude-opus-5:medium |
| 2026-09-23 | openai@opencode.ai:omen-alpha:medium | 66.0 | 2 (65–67) | 5/4 | 12 | 9 | 4 | 8 | 10 | 6 | 8 | 5 | 7 | 3 | 3 | 1 | -9 | 1.10.88 | 1.3 | codex:gpt-5.6-sol:medium |
| 2026-09-23 | openai@router.bynara.id:step-5-preview:medium | 64.7 | 3 (57–70) | 1/1/1 | 13 | 9 | 2 | 7 | 10 | 5 | 6 | 4 | 5 | 3 | 3 | 2 | -2 | 1.10.87 | 1.3 | codex:gpt-5.6-sol:medium |
| 2026-09-23 | openai@opencode.ai:longcat-2.0:medium | 60.7 | 3 (55–66) | 1/1/4 | 13 | 8 | 8 | 6 | 9 | 3 | 7 | 5 | 4 | 2 | 3 | 2 | -9 | 1.10.85 | 1.3 | codex:gpt-5.6-sol:medium |
| 2026-09-23 | claude:claude-haiku-4-5:medium | 54.3 | 3 (52–56) | 1/2/1 | 14 | 9 | 4 | 6 | 9 | 6 | 7 | 5 | 1 | 2 | 2 | 2 | -12 | 1.10.80 | 1.3 | agy:claude-opus-4-6-thinking, codex:gpt-5.6-sol:medium |
| 2026-09-23 | openai@opencode.ai:glm-5.3-flash:medium | 50.0 | 3 (0–77) | 1/1/5 | 12 | 9 | 7 | 5 | 10 | 5 | 7 | 4 | 6 | 3 | 3 | 2 | 0 | 1.10.88 | 1.3 | codex:gpt-5.6-sol:medium, — |
| 2026-09-23 | openai@opencode.ai:mimo-v2.6-flash:medium | 48.0 | 3 (45–50) | 2/2/2 | 11 | 6 | 6 | 3 | 8 | 2 | 7 | 5 | 3 | 1 | 2 | 3 | -8 | 1.10.87 | 1.3 | codex:gpt-5.6-sol:medium |
| 2026-09-23 | openai@opencode.ai:mimo-v2.5-pro:medium | 22.0 | 3 (0–66) | 5/3/5 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 0 | 1.10.88 | 1.3 | codex:gpt-5.6-sol:medium, — |

## English to Russian, version 1.1 — one run

| date | translator | score | runs | attempts | acc | full | calq | lex | style | verse | cons | gend | name | norm | note | reg | penalty | booktrans | test | judge |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-09-23 | codex:gpt-6-astra:medium | 95.0 | 1 | 1 | 15 | 9 | 9 | 9 | 10 | 7 | 8 | 8 | 7 | 6 | 4 | 3 | 0 | 1.10.76 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | openai@router.bynara.id:deepseek-v4.1-flash:high | 89.0 | 1 | 1 | 15 | 9 | 8 | 9 | 10 | 7 | 8 | 8 | 7 | 5 | 4 | 2 | -3 | 1.10.76 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | codex:gpt-6-astra:high | 88.0 | 1 | 1 | 15 | 9 | 9 | 9 | 10 | 7 | 8 | 8 | 7 | 5 | 4 | 3 | -6 | 1.10.75 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | openai@router.bynara.id:muse-spark-1.3-contributor:medium | 87.0 | 1 | 1 | 14 | 9 | 9 | 9 | 11 | 7 | 8 | 8 | 5 | 4 | 4 | 2 | -3 | 1.10.76 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | agy:gemini-3.1-pro:high | 86.0 | 1 | 1 | 14 | 9 | 9 | 9 | 10 | 8 | 7 | 7 | 7 | 3 | 4 | 2 | -3 | 1.10.75 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | codex:gpt-5.6-luna:high | 85.0 | 1 | 1 | 13 | 9 | 8 | 8 | 10 | 7 | 8 | 5 | 7 | 4 | 4 | 2 | 0 | 1.10.75 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | codex:gpt-5.6-terra:medium | 84.0 | 1 | 1 | 14 | 9 | 8 | 9 | 10 | 5 | 8 | 7 | 6 | 5 | 4 | 2 | -3 | 1.10.76 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | claude:claude-opus-5-5:high | 84.0 | 1 | 1 | 11 | 8 | 7 | 9 | 10 | 7 | 8 | 7 | 6 | 5 | 3 | 3 | 0 | 1.10.77 | 1.1 | codex:gpt-5.6-sol:high |
| 2026-09-23 | agy:gemini-3.7-flash:high | 83.0 | 1 | 1 | 15 | 9 | 10 | 9 | 10 | 7 | 8 | 8 | 6 | 4 | 4 | 2 | -9 | 1.10.74 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | codex:gpt-5.6-terra:high | 83.0 | 1 | 1 | 14 | 9 | 9 | 8 | 10 | 6 | 8 | 8 | 7 | 4 | 4 | 2 | -6 | 1.10.74 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | codex:gpt-5.6-sol:medium | 82.0 | 1 | 1 | 13 | 8 | 11 | 9 | 10 | 5 | 8 | 6 | 7 | 4 | 4 | 3 | -6 | 1.10.76 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | agy:gemini-3.8-flash:medium | 82.0 | 1 | 1 | 14 | 9 | 9 | 9 | 10 | 8 | 7 | 8 | 6 | 4 | 4 | 3 | -9 | 1.10.76 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | codex:gpt-5.6-sol:high | 81.0 | 1 | 1 | 13 | 9 | 10 | 9 | 10 | 7 | 8 | 8 | 7 | 3 | 4 | 2 | -9 | 1.10.75 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | claude:claude-opus-5:medium | 79.0 | 1 | 1 | 13 | 9 | 6 | 9 | 9 | 5 | 7 | 7 | 7 | 5 | 3 | 2 | -3 | 1.10.76 | 1.1 | codex:gpt-5.6-sol:high |
| 2026-09-23 | claude:claude-opus-5-5:medium | 79.0 | 1 | 1 | 11 | 8 | 8 | 9 | 10 | 6 | 6 | 5 | 6 | 5 | 3 | 2 | 0 | 1.10.76 | 1.1 | codex:gpt-5.6-sol:high |
| 2026-09-23 | claude:claude-fable-5-1:high | 78.0 | 1 | 1 | 12 | 8 | 9 | 7 | 10 | 6 | 8 | 6 | 7 | 3 | 3 | 2 | -3 | 1.10.75 | 1.1 | codex:gpt-5.6-sol:high |
| 2026-09-23 | claude:claude-opus-5:high | 76.0 | 1 | 1 | 13 | 8 | 8 | 8 | 10 | 7 | 7 | 4 | 7 | 3 | 2 | 2 | -3 | 1.10.75 | 1.1 | codex:gpt-5.6-sol:high |
| 2026-09-23 | openai@router.bynara.id:deepseek-v4-pro:high | 76.0 | 1 | 1 | 13 | 9 | 9 | 9 | 10 | 7 | 7 | 5 | 6 | 3 | 1 | 2 | -5 | 1.10.76 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | claude:claude-opus-4-8:medium | 76.0 | 1 | 1 | 11 | 9 | 7 | 9 | 9 | 6 | 7 | 4 | 6 | 3 | 3 | 2 | 0 | 1.10.76 | 1.1 | codex:gpt-5.6-sol:high |
| 2026-09-23 | agy:gemini-3.8-flash:high | 75.0 | 1 | 1 | 14 | 9 | 9 | 9 | 10 | 6 | 7 | 8 | 6 | 4 | 3 | 2 | -12 | 1.10.74 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | claude:claude-opus-4-8:high | 75.0 | 1 | 1 | 12 | 8 | 5 | 9 | 10 | 5 | 6 | 5 | 5 | 5 | 3 | 2 | 0 | 1.10.75 | 1.1 | codex:gpt-5.6-sol:high |
| 2026-09-23 | agy:gemini-3.7-flash:medium | 75.0 | 1 | 1 | 14 | 9 | 10 | 9 | 10 | 7 | 6 | 8 | 6 | 3 | 3 | 2 | -12 | 1.10.76 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | claude:claude-fable-5-1:medium | 74.0 | 1 | 1 | 11 | 9 | 8 | 9 | 10 | 6 | 6 | 5 | 5 | 3 | 3 | 2 | -3 | 1.10.76 | 1.1 | codex:gpt-5.6-sol:high |
| 2026-09-23 | claude:claude-sonnet-5:high | 70.0 | 1 | 1 | 10 | 9 | 4 | 8 | 9 | 4 | 7 | 7 | 7 | 3 | 3 | 2 | -3 | 1.10.75 | 1.1 | codex:gpt-5.6-sol:high |
| 2026-09-23 | openai@router.bynara.id:muse-spark-1.3-contributor:high | 66.0 | 1 | 1 | 14 | 9 | 9 | 8 | 10 | 6 | 8 | 4 | 5 | 4 | 2 | 2 | -15 | 1.10.75 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | codex:gpt-5.6-luna:medium | 66.0 | 1 | 1 | 13 | 9 | 9 | 8 | 9 | 6 | 8 | 5 | 5 | 3 | 3 | 2 | -14 | 1.10.76 | 1.1 | claude:claude-opus-5:high |
| 2026-09-23 | claude:claude-sonnet-5:medium | 54.0 | 1 | 1 | 9 | 9 | 7 | 8 | 8 | 4 | 8 | 4 | 7 | 3 | 3 | 2 | -18 | 1.10.76 | 1.1 | codex:gpt-5.6-sol:high |
| 2026-09-23 | claude:claude-haiku-4-5:medium | 47.0 | 1 | 1 | 10 | 9 | 1 | 5 | 9 | 3 | 8 | 5 | 2 | 1 | 1 | 2 | -9 | 1.10.76 | 1.1 | codex:gpt-5.6-sol:high |
| 2026-09-23 | claude:claude-haiku-4-5:high | 39.0 | 1 | 1 | 13 | 7 | 1 | 5 | 6 | 3 | 8 | 7 | 3 | 1 | 4 | 1 | -20 | 1.10.75 | 1.1 | codex:gpt-5.6-sol:high |
