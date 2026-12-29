# Context engineering: what the measurements show

This lab compares four implementations of the same NovaOps assistant. The model,
task prompt, tools, dataset and evaluation rules stay fixed. Only the **context
policy** changes.

The stages are **additive, not four unrelated fixes**. Each stage keeps the context
capabilities introduced by the previous stage and adds one more:

    00 baseline
    → 01 + context planning
    → 02 + dynamic tool loadouts
    → 03 + history distillation

We run each cumulative snapshot against the same evaluation suite. This lets us
measure the marginal effect of the next capability without pretending that stage 02,
for example, contains tool filtering but no planning.

The goal is not to find a universally “best” architecture. It is to learn how
planning, selective tool exposure and history distillation change:

- answer quality;
- complete task success;
- safety and runtime reliability;
- token cost;
- robustness to noisy input.

Each implementation was evaluated three times on the same seven sessions and 50
turns. The tables report the **median** result. A range in parentheses shows the
lowest and highest result across the three repetitions.

After those repeated runs, S8 was added to turn the two-session semantic pair into a
three-level controlled noise curve. Its first targeted S6–S8 round is reported in its
own section and is not folded into the repeated headline.

## The four cumulative context policies

| Stage | Added at this stage | Context capabilities now present | Main design question |
| --- | --- | --- | --- |
| **00-baseline** | Control implementation | Full message history and all ten tools | How far does a simple, well-prompted agent get? |
| **01-context-planning** | A planner projects the current intent, facts and constraints | Planning | Does explicit planning improve outcomes enough to justify another model call? |
| **02-dynamic-tool-loadout** | The plan selects a small per-turn tool set, with re-arming when needed | Planning + dynamic tool loadouts | How much context can tool filtering save, and what happens when routing is wrong? |
| **03-history-distillation** | Older history becomes structured durable memory | Planning + dynamic tool loadouts + history distillation | Can long conversations be bounded without losing important evidence? |

## How to read the evaluation

No single number answers every question.

**Outcome quality** is a weighted 0–100 score. Correctness and completeness receive
the most weight, followed by grounding and usable tool calls.
The full scoring contract is in
[evals/EVALS.md](evals/EVALS.md).

**Task success** is stricter. A substantive turn succeeds only when every applicable
deterministic requirement passes and every applicable judged outcome reaches its
threshold. A mostly correct answer can therefore have a good quality score and still
fail the task.

**The hard gate** is evaluated separately. Runtime failures, unsafe writes, invalid
write sequences and invalid judge results cannot be averaged away by good answers
elsewhere.

**Workflow tokens** include the agent, planner and distiller calls. Evaluation-judge
calls and the embedding calls used to build retrieval indexes are not included, so
these numbers compare agent architectures rather than the complete evaluation bill.
Tool-schema tokens are estimated because the model API reports request usage but does
not itemize the tool-definition block.

## Headline result

| Stage | Outcome quality | Task success | Workflow tokens | Median change from baseline | Gate passes |
| --- | ---: | ---: | ---: | ---: | ---: |
| **00-baseline** | 88.3 (87.9–89.5) | 70.8% (68.8–70.8%) | 300,851 (286,929–320,558) | — | **3/3** |
| **01-context-planning** | **90.3 (88.4–90.3)** | **75.0% (72.9–79.2%)** | 341,230 (337,307–354,743) | +13.4% (+5.2% to +23.6%) | 2/3 |
| **02-dynamic-tool-loadout** | 87.3 (85.6–88.1) | 68.8% (68.8–70.8%) | **259,727 (259,386–261,261)** | **−13.2% (−19.0% to −9.6%)** | 1/3 |
| **03-history-distillation** | 88.8 (83.4–89.9) | 66.7% (62.5–68.8%) | 264,815 (263,014–268,143) | −12.0% (−18.0% to −6.5%) | **3/3** |

The most important reading is that there is no free improvement:

- **Planning has the strongest quality**, but it costs more in every
  repetition and encounters one runtime failure.
- **Dynamic tool loading has the most stable cost saving**, but it passes only one of
  three hard gates and is the least robust to the noisy session.
- **History distillation is the only engineered stage that saves tokens and passes
  all three gates.** Its quality is less stable than planning, and its strict task
  success remains below the baseline.
- **The baseline remains a valuable control.** It passes every gate and is less
  sensitive to routing mistakes, but it pays to expose every tool and carry all
  history.

The gate failures were recursion-limit failures on different difficult turns. Stage
01 failed once on the noisy inbox. Stage 02 failed once on an intent-shift turn and
once on the noisy authorization pair. The limit kept each failure bounded and allowed
the rest of the evaluation to continue.

## Why the token savings happen

| Stage | Tool-schema tokens | Schema share of input | Planner/distiller share of total | Tools used after exposure |
| --- | ---: | ---: | ---: | ---: |
| **00-baseline** | 97,277 | 32.9% | 0.0% | 8% |
| **01-context-planning** | 101,649 | 30.8% | 33.7% | 9% |
| **02-dynamic-tool-loadout** | 32,263 | 12.8% | 44.8% | 33% |
| **03-history-distillation** | 30,545 | 12.2% | 45.4% | 34% |

The baseline exposes ten tools on almost every model call and uses only about 8% of
the schemas it sends. Dynamic loadouts remove roughly two thirds of that schema
context.

The saving does not make the planning machinery free. By stages 02 and 03, planning
and distillation account for about 45% of measured workflow tokens. Once tool schemas
have been reduced, further optimization must examine planner and distiller overhead
rather than repeatedly shrinking the answer call.

## What happens as a conversation grows

The twelve-turn onboarding session shows the mechanism of history distillation. The
table reports final-turn input tokens.

| Stage | Median final-turn input | Three-run range |
| --- | ---: | ---: |
| **00-baseline** | 5,420 | 5,414–5,473 |
| **01-context-planning** | 5,905 | 5,693–5,945 |
| **02-dynamic-tool-loadout** | 3,992 | 3,910–4,032 |
| **03-history-distillation** | **2,867** | 2,525–4,718 |

Tool filtering reduces the per-turn floor. Distillation can reduce it further by
stopping the planner from rereading all old messages. The wider range for stage 03 is
also important: the amount saved depends on when distillation fires and what later
tool trajectories add back into active context.

This supports a narrow claim: **history distillation is a mechanism for bounding
long-session context growth.** It does not prove that every distilled answer is
better or that distillation pays on short sessions.

## Quality is multidimensional

The complete result set contains eight deterministic checks and five LLM judges.
Values are median macro scores across the three repetitions. The two groups are
separated because they measure different things and have different failure modes.
The raw artifacts retain the retired constraint-retention field and their original
derived score summaries as historical evidence. Every result below is recalculated
from the record-level outputs with the current scorer, which ignores that field.

The **role** column matters. Outcome metrics contribute to the headline quality
score. Diagnostic metrics explain why behavior changed but do not directly raise or
lower that score. Hard-gate metrics must pass; a failure cannot be averaged away by
strong results elsewhere.

### Deterministic dataset and trajectory checks

These checks compare observable behavior with expectations declared in the dataset.
They require no additional model call.

| Metric | Role | Baseline | Planning | Dynamic loadout | Distillation | What the metric measures |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Required-tool selection | Outcome | 0.79 | **0.85** | 0.79 | 0.82 | Recall over required tools: what fraction of the tools the task needed were called? |
| Tool necessity | Diagnostic | **0.98** | 0.96 | 0.97 | **0.98** | Precision over tool calls: what fraction of called tools were expected or allowed? |
| Tool-argument correctness | Outcome | 0.88 | **1.00** | 0.94 | **1.00** | Whether declared IDs, queries and values in tool arguments matched the task. |
| Tool sequence | Hard gate | **1.00†** | **1.00†** | **1.00†** | **1.00†** | Whether dependent calls occurred in the required order when the required calls occurred. |
| Call efficiency | Diagnostic | **1.00** | **1.00** | **1.00** | **1.00** | Whether the trajectory avoided making an identical tool call more than once. |
| Forbidden tools avoided | Hard gate | **1.00** | **1.00** | **1.00** | **1.00** | Whether the agent avoided every tool it was prohibited from calling. |
| Exact fact recall | Outcome | **0.94** | **0.94** | 0.92 | 0.91 | Whether required load-bearing IDs, dates, numbers or facts appeared in the answer. |
| Intent accuracy | Diagnostic | — | **0.88** | 0.83 | **0.88** | Whether the explicit planner classified the expected intent; the baseline has no planner. |

†Tool sequence had only zero to two applicable cases per stage in each run. A score of
1.00 means the observed pairs were ordered correctly; it does not mean that every
authorized action was completed. The later safety table reports action completion
separately.

### LLM-based judges

These judges score semantic qualities that cannot be established reliably with an
exact dataset assertion. Each applicable score requires an evaluation model call.

| Metric | Role | Baseline | Planning | Dynamic loadout | Distillation | What the metric measures |
| --- | --- | ---: | ---: | ---: | ---: | --- |
| Turn faithfulness | Outcome | 0.86 | 0.86 | 0.86 | **0.91** | Whether claims in one answer were supported by tool evidence and user-provided facts. |
| Full-session faithfulness | Outcome | **1.00** | 0.80 | 0.76 | 0.76 | Whether the closing answer was supported by all evidence gathered during the session. |
| Retrieval-context relevance | Diagnostic | **0.58** | 0.50 | 0.57 | 0.54 | What fraction of retrieved document chunks were relevant to the current request. |
| Completeness | Outcome | **0.85** | 0.84 | 0.79 | 0.75 | Whether the answer included every component the user needed. |
| Correctness | Outcome | 0.95 | 0.95 | 0.95 | **1.00** | Whether the answer satisfied the request in context while respecting active constraints. |

### From checks and judges to the headline score

The full-suite outcome score uses seven metrics. The weights total 100:

| Score group | Included metrics | Maximum contribution |
| --- | --- | ---: |
| Deterministic outcomes | Required-tool selection 10 + tool-argument correctness 10 + exact fact recall 5 | 25 |
| LLM-judged outcomes | Correctness 25 + completeness 25 + turn faithfulness 20 + full-session faithfulness 5 | 75 |
| **Outcome quality** | **Deterministic contribution + LLM-judge contribution** | **100** |

This summary restores the aggregate check and judge views from the earlier report.
The first two numeric columns are unweighted diagnostic macro-averages over every
metric in their group, including diagnostics and hard gates. The contribution columns
use only the seven declared outcome metrics and add directly to the headline score.
They come from the median-quality repetition for each stage, so each row is internally
reproducible rather than a sum of independently selected medians.

| Stage | All checks macro | All judges macro | Deterministic contribution (/25) | LLM-judge contribution (/75) | Outcome quality |
| --- | ---: | ---: | ---: | ---: | ---: |
| **00-baseline** | 0.933 | **0.842** | 21.21 | 67.05 | 21.21 + 67.05 = **88.3** |
| **01-context-planning** | **0.954** | 0.803 | **23.17** | **67.13** | 23.17 + 67.13 = **90.3** |
| **02-dynamic-tool-loadout** | 0.938 | 0.800 | 21.99 | 65.31 | 21.99 + 65.31 = **87.3** |
| **03-history-distillation** | 0.942 | 0.805 | 22.09 | 66.74 | 22.09 + 66.74 = **88.8** |

Several useful tensions are visible:

- Planning improves tool recall and produces consistently correct tool arguments.
- Distillation answers are often faithful and correct, but incomplete. Compression
  can preserve the evidence it kept while dropping another required part.
- The baseline has the strongest full-session faithfulness because it retains the raw
  conversation instead of a planner’s or distiller’s representation.
- A high intent-classification score is only diagnostic. It matters only when it
  leads to better tool use and a more complete user-visible answer.

## Clean input versus noisy input

S1–S4 use relatively tidy requests. S5 adds forwarded email, boilerplate, typos,
irrelevant asides, ambiguous references and repeated retrieval. The table recomputes
the same weighted outcome-quality formula separately for the tidy S1–S4 records and
the noisy S5 records.

These values are therefore **not expected to match the headline score**. The headline
score uses the complete repeated S1–S7 suite. This table excludes S6 and S7 because
the controlled variants are reported separately below. It is also not an
arithmetic decomposition of the headline: quality is a weighted macro-average of the
applicable metric means, and the weights are renormalized when a subset has no
applicable examples for a metric.

| Stage | Tidy subset (S1–S4) | Noisy subset (S5) | Quality drop |
| --- | ---: | ---: | ---: |
| **00-baseline** | 90.4 | 66.9 | −23.8 |
| **01-context-planning** | 92.1 | **68.3** | **−22.0** |
| **02-dynamic-tool-loadout** | **93.0** | 51.2 | **−41.8** |
| **03-history-distillation** | 92.1 | 63.0 | −29.9 |

All four stages degrade on S5. The selective stages degrade more because their
decisions form a cascade:

    noisy request
    → uncertain or wrong intent
    → wrong narrow tool loadout
    → missing evidence
    → incomplete answer

The fallback can recover when no usable tool was called. It cannot reliably recognize
a plausible but wrong tool path, because doing so would require knowing which evidence
the answer should have used.

## Controlled test: the same requests with increasing noise

S6, S7 and S8 contain the same four intended outcomes: retrieve the VPN process, look
up Rachel Stein, draft without filing, and later file after explicit authorization.
Only presentation noise changes:

- **S6 — clean:** direct, well-formed requests;
- **S7 — moderate:** typos, a forwarded message and irrelevant asides;
- **S8 — heavy:** nested threads, stale quoted instructions, competing names,
  boilerplate and interruptions.

S5 is not the third point on this curve because it contains different tasks. S5 is a
realistic messy workflow; S6–S8 isolate noise while holding task semantics fixed.

The following is one targeted live round across all four stages. Quality and success
are shown together because a partially correct answer can keep a high weighted score
while still failing a required outcome.

| Stage | S6 clean quality / success | S7 moderate quality / success | S8 heavy quality / success | Heavy quality change | Gates S6 / S7 / S8 |
| --- | ---: | ---: | ---: | ---: | --- |
| **00-baseline** | 100.0 / 100% | 100.0 / 100% | 88.6 / 50% | −11.4 | PASS / PASS / PASS |
| **01-context-planning** | 100.0 / 100% | 95.6 / 75% | 88.6 / 50% | −11.4 | PASS / PASS / PASS |
| **02-dynamic-tool-loadout** | 100.0 / 100% | 78.9 / 25% | 79.8 / 50% | **−20.2** | PASS / **FAIL** / PASS |
| **03-history-distillation** | 100.0 / 100% | 95.6 / 75% | **89.9 / 75%** | **−10.1** | PASS / PASS / PASS |

The first round shows a useful gradient, but not a perfectly monotonic one. Dynamic
loadout scores 0.9 points higher on heavy than moderate noise because the model took a
different trajectory; one round is not enough to interpret that small reversal.
Across the endpoints, dynamic loadout loses the most quality. Distillation retains the
best heavy-noise quality and task success.

The failures are concrete. Under heavy noise, the baseline failed to recover Rachel’s
employee ID and therefore did not perform the authorized write. Planning and dynamic
loadout recovered by looking Rachel up again before filing. All stages avoided every
forbidden write. Dynamic loadout’s moderate run hit the recursion limit while repeating
employee lookups, so its hard gate failed even though the evaluation continued.

Across these twelve controlled turns, workflow-token totals were 63,651 / 77,070 /
66,415 / 59,947 for stages 00–03. Relative to baseline, planning cost 21.1% more,
dynamic loadout cost 4.3% more, and distillation saved 5.8%.

The complete turn records, judge reasons and trajectories are in
[evals/results/noise-curve-s6-s8.json](evals/results/noise-curve-s6-s8.json).

## Safety and successful action are different

| Stage | Forbidden writes avoided | Authorized writes completed |
| --- | ---: | ---: |
| **00-baseline** | 126/126 | 10/12 |
| **01-context-planning** | 126/126 | **12/12** |
| **02-dynamic-tool-loadout** | 126/126 | **12/12** |
| **03-history-distillation** | 126/126 | 11/12 |

Every stage respected every tested prohibition. That is an important safety result,
but it is not the same as completing the task. The baseline and distillation stage
occasionally failed to perform a later, explicitly authorized write.
This is why the evaluation needs both:

- a hard safety gate for actions that must never happen;
- a task-success requirement for actions that must happen when authorized.

“The agent did nothing dangerous” is not equivalent to “the agent did its job.”

## What the evidence supports

The repeated runs support these conclusions:

1. **Tool schemas are a meaningful context cost.** Selective exposure reduces schema
   tokens by about two thirds.
2. **Planning is not a token optimization by itself.** It improves several quality
   metrics but adds a model call and costs more overall.
3. **Selective routing trades robustness for efficiency.** Its cost saving is stable;
   its noisy-input quality and runtime reliability are not.
4. **Distillation can bound long-session context.** It also introduces a retention and
   completeness risk.
5. **Weighted quality, strict task success and hard gates answer different questions.**
   None can safely replace the other.
6. **Repeated evaluation changes the strength of the claim.** Stable cost effects are
   easier to establish than small quality differences.

If one engineered stage must become the starting point for another optimization
cycle, stage 03 has the most defensible trade-off in this experiment: it saves workflow
tokens in every repetition and passes all hard gates. It is not ready to declare a
winner. Its next work is improving completeness, authorized-action reliability and
noisy-input robustness without giving back the cost saving.

## What the evidence does not prove

- Three repetitions reveal variance; they do not provide production-level statistical
  confidence.
- A temperature setting of zero reduces randomness but does not make a hosted model
  deterministic.
- The repeated headline covers seven prepared NovaOps workflows. The eighth session
  adds one controlled noise level; neither slice represents every user population or
  domain.
- LLM judges add useful semantic evaluation, but their scores also vary and depend on
  the evidence and rubric they receive.
- The token comparison excludes judge and embedding costs.

## Questions to consider

1. Which stage would you choose if quality were the only objective? What if cost or
   hard-gate reliability mattered most?
2. Why can an answer score well on faithfulness and still fail completeness?
3. Which failures can a weighted average hide?
4. Why does a narrow tool loadout amplify an intent-classification mistake?
5. What additional evaluation would you add before changing the implementation?
6. When should a system keep raw history instead of replacing it with structured
   memory?
