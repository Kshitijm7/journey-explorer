---
name: journey-explorer
description: Test a whole system the way real people use it. Use when the user wants to test every journey, story, chain of events, permutation or combination of choices through an app (sign-up to payment, order to delivery, request to approval), asks whether the system holds for every path, wants butterfly-effect checks, branch coverage, or wants to know what to test or fix next.
---

# Journey explorer

The loop, one skill per step. Run them in order the first time.

| Step | Skill | Command | What you get |
|---|---|---|---|
| 1 | `model` | `journey-explorer check world.yaml` | A `world.yaml` the owner agrees with, no errors, warnings looked at |
| 2 | `tree` | `journey-explorer tree world.yaml` | Every branch, unreachable states, dead ends |
| 3 | (model only) | `journey-explorer simulate world.yaml` | The model obeys its own rules; how many stories reach each branch |
| 4 | `run` | `journey-explorer generate world.yaml` then `journey-explorer run world.yaml` | A planned walk to every branch, then random journeys; failures with a short story; the count of what was played and what was not |
| 5 | `butterfly` | `journey-explorer butterfly world.yaml` | Each single choice flipped, real path vs model path |
| 6 | `next` | `journey-explorer next world.yaml` | Ranked: fix, test, ask, model |

Install the CLI once: `pip install git+https://github.com/Kshitijm7/journey-explorer`.

After a green run, look harder: `views`, `carry`, `wrong_actor`, `wrong_moment`, `twice`, `together` and `step_limit` in `world.yaml` (skill `model`). Then `journey-explorer break world.yaml` shows which faults your checks would miss.

If things are chosen together instead of happening one after another (versions of a video, a page, a prompt, settings), use the skill `vary`. The whole tool is explained in `docs/guide.md`.

## Rules

- The owner's words are the truth. Code reading only fills gaps; every place they disagree goes into `differs` and becomes a question.
- Fix a failure through the system's own flow, then keep the shrunk story as a named regression test.
- Report the count at the end of a run as it is: exists, played, drifted, refused, switched off, never tried. Never call a run complete because it is green.
- Never weaken a rule to make a run pass. A rule that is wrong goes back to the owner.
- Run the generated test where the project's own tests run (its test database, its test runner), never against production data.
