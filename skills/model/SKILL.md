---
name: model
description: Write or update the world.yaml for journey-explorer. Use when starting journey testing on a project, when a flow changes, or when the user describes how a process should work (who does what, which states, which rules).
---

# Write the world model

`world.yaml` has these parts. See `examples/toyshop/world.yaml` in this repo.

| Part | Holds |
|---|---|
| `actors` | Who acts: roles, not people |
| `entities` | Each record that moves: `states`, `initial`, `final` |
| `events` | `actor` (one or a list), `entity`, `from`, `to` (or `params` plus `to_by` when a choice decides the target; one param decides, and every value of it needs a target), `creates` when the event makes a new record, `also` for other records the same event moves (`also: {Order: done}`, or `also: {Order: {open: overdue}}` for certain states only), `twice` (`refused` or `same`) for a step that is repeated at once, `wrong_moment: same` when a harmless answer is fine at the wrong moment, `action` when two events share one button, `requires` for states other records must be in (`requires: {Order: [open]}`; `null` means the record does not exist yet) |
| `rules` | `id`, `text`, `ref` (where the owner decided it); optional `when` plus `forbid` for a rule the model can check by itself |
| `sometimes` | Branches a run must reach at least once, as `Entity:from-event`; a run that does not is red |
| `chains` | The usual paths, as lists of event names; random stories follow them half the time |
| `differs` | Open questions where the owner's words and the code disagree |
| `views` | Lists and screens per actor, opened after every step: `{Accounts: [open_orders]}`. The adapter opens them in `look(actor, view)` and raises when one breaks |
| `carry` | How many journeys a random story plays on the same data (default 1). The adapter needs `next_journey()`, which points `observe()` at new records and keeps the old ones |
| `wrong_actor` | `true`: before each step somebody who may not do it tries it. Switch it on when the system has roles |
| `wrong_moment` | `true`: every step is tried when the model does not allow it. Ask the owner about each finding: a missing guard, or a missing step in the model? |
| `system` | Actors that are no people, such as a clock or a nightly job. They do only their own events |
| `walk_on` | Random steps after each planned way, for systems where starting a story is expensive |
| `together` | `true`, a list of events, or `{events: [...], tries: 20}`: two at the same moment. `act` is then called from two threads, so the adapter needs `session(actor)`: see `examples/toyshop/db_adapter.py` |
| `step_limit` | Seconds for one step, so that a hanging one is a finding |
| `run` | `adapter` (`module:Class`), `test_path`, optional `command` and `base_class` |

A single value needs no brackets (`from: new`). An unquoted date such as `2024-01-31` reaches the adapter as text.

The model holds one record of each kind: a second order replaces the first.

## How

Is there a log or a status history of real cases? Start with `journey-explorer draft events.csv --out world.yaml`. It shows what was seen, not what is allowed: every state, step and actor still needs the owner's word. Later, `journey-explorer check-log world.yaml events.csv` compares.

Write the rules from what the owner or the specification says *before* you read the code. Rules taken from the code repeat its faults.

1. Ask the owner how the process works, in their words: who starts it, every way it can end, what must never happen. Ask through the question dialog, a few questions per round.
2. Read the code's states and guards to fill gaps. Where code and owner disagree, add a `differs` entry; do not pick a side.
3. Every rule gets a `ref` to the owner decision. A rule with no ref is a question.
4. Run `journey-explorer check world.yaml` until it prints `model is consistent`. Then go through its `warning:` lines: rules waiting for a ref, and rules that nobody checks.
5. Write the adapter: `setup`, `initial`, `enabled(event)`, `act(event, actor, params, pick)` returning `"done"`, `"refused"` or `("refused", "why")`, `("skipped", "why")` when it did not try (never `refused` for that: it would count as proof), or `"unknown"` (any other value fails the run), `observe()` returning `{entity: state}`, `check(rule_id)` returning the rows that break it, `rules()` listing the rule ids that `check` knows (optional, but without it an unknown rule passes for ever), `drain`, `leftovers`, `teardown`. The adapter acts through the same functions the screens call, as the named actor.
