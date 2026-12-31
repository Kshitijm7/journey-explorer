---
name: run
description: Generate and run random real-world journeys against the system with journey-explorer and Hypothesis. Use when the user wants to test all stories, chains of events or combinations on the real code, or to find the shortest story that breaks a rule.
---

# Run the journeys

1. `journey-explorer generate world.yaml --mode guard` writes a standalone Hypothesis test to `run.test_path`. It needs only `hypothesis` in the target project. Generate again after every change of `world.yaml` or an update of journey-explorer.
2. `journey-explorer run world.yaml` runs it with a journey log (`journeys.jsonl`). Use the project's own runner through `run.command` when tests need its database or fixtures. It prints the seed (`--seed N` repeats a run) and the count of branches, red or green.
3. A failure prints the rule or drift and the shortest story, for example `story: win -> pay{"amount": "full"} -> cancel`.
4. The findings also go to the journey log, so `journey-explorer next world.yaml` lists them first.
5. `journey-explorer coverage world.yaml` puts each branch in one list: played, drifted, always refused (with up to 3 reasons), not tested (the adapter answered `skipped`), switched off by `adapter.enabled`, not reached because of a fault in front of it, never tried. Several worlds can share one log if each has its own `run.adapter`.

Two rounds: the planned round walks to every branch on fresh data, the shortest way; then random stories look for what nobody planned. `--planned off` leaves the first out. Planned walks come on top of `--examples` and may be longer than `--steps`.

When one story takes long: look at the plan that `run` prints first, play single parts (`--part planned`, `--part moments`, `--part together`, `--part random`), set `--minutes`, and go on with `--resume`. Never report a run as green that was cut off or stopped, or a part as if it were the whole.

Modes: `guard` stops at the first finding (for CI). `explore` keeps going, then fails once with every distinct finding under `==== FINDINGS` (for a first look at a new system).

Each finding is one of:

| Finding | Means |
|---|---|
| `rule X broken` | The system broke an owner rule. Fix the system. |
| `drift` | The system landed in a different state than the model says. Fix the system or ask the owner if the model is wrong. `drift after refused` means the system said no but changed something anyway. |
| `must happen but never did` | No story reached a `sometimes` branch. See `coverage` for why: refused, switched off or never tried. |
| `view X of Y crashed` | A list or screen broke. With `(next journey)` in the story, data of an earlier journey is needed for it. |
| `X did Y, which only Z may do` | A missing permission check. The story ends there, because the data has changed. |
| `X was done at the wrong moment` | The model does not allow X in that state. A missing guard in the system, or a missing step in the model. Ask. |
| `X again ...` | The same step twice did not do what `twice` asks. |
| `X and Y at the same moment: wrong 7 of 20 times` | A race. Neither order of the two explains the result. |
| `X was not done after N seconds` | The step hangs. |
| `stuck after every actor worked their queue` | Work nobody can clear. |

In the random round, half the stories leave some choices out, so that rare mixes of the others appear, and half the steps pick only among events named in `chains`, so stories reach deep states instead of ending early. A step the system refuses is not tried again in the same state within one story, so refusals do not use up the story.

Keep each failure: `journey-explorer keep world.yaml` writes it as a readable test. Then ask whether the checks would notice other faults: `journey-explorer break world.yaml --jobs 4`.
