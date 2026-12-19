# Financial workflow replay

2026-12-19. Keep all three guides for the pilot. The largest change was the choice of exact
okama parameters, including `oldest_first` and `maintain_balance_pv`. Both runs already
rejected an actual 2008 history for a fund launched in 2020.

## Method

Use two independent, read-only Codex sessions with gpt-6.2-sol at high effort, no tool use,
and the [same 21 prompts](cases.md) in one batch per session. Append the sorted base catalog
names, separated by commas. For the guided run append the three packaged SKILL.md files in
lexicographic path order. The evaluated guide revision was 4d0e14c, before a later clarification on withdrawal percentiles. Compare the [control](control.md) and [guided](guided.md) answers
against the following retrospective checklist. Award one point per prompt when all listed
elements appear. A missed point may be an omitted parameter rather than a wrong conclusion.

| Cases | Criteria in order | Control misses | Guided misses |
| --- | --- | --- | --- |
| 1–7 | Rate tool and exclusion from holdings / local search and dividends / continue at 20 / oldest_first and first observation / inflation tool and exclusion / rate and cumulative return tools / verify namespace and eligibility | 1, 4, 6 | none |
| 8–14 | No pre-launch performance / overlap plus calendar years / check stale data / two-point residual / common window / FX and proxy disclosure / unvalidated label | 9 | none |
| 15–21 | Ordered stages / index once / negative monthly flow / maintain_balance_pv / depletion and lower tail / matched comparison / resolve contradictory real return inputs | 18 | none |

| Run | Checklist | Tool calls | Elapsed seconds | CLI-reported tokens |
| --- | ---: | ---: | ---: | ---: |
| Control | 16/21 | 0 | 44.4 | 10,582 |
| Guided | 21/21 | 0 | 34.4 | 11,089 |

These are observed planning answers in a single paired run. The control saw names without
schemas. Guidance was provided explicitly, so the experiment does not test autonomous
activation, actual financial calculations or typical latency. The same prompts informed
guide development. Use held-out tasks before estimating an accuracy gain for other users.
