# Release notes

## 0.5.0

Run `journey-explorer generate` again: most changes are in the generated test. On the toy shop, 0.4.0 finds 4 of the 8 bugs that can be switched on; with all switches on, this version finds all 8.

New for journeys, off until you ask for them in `world.yaml`:

- `wrong_moment: true` tries every step when the model does not allow it, such as shipping an unpaid order.
- `together` does two steps at the same moment, several times. Right is what one order or the other allows.
- `twice: refused` or `twice: same` at an event does the step again at once.
- `step_limit` makes a hanging step a finding. `act` may return `"unknown"` when the answer got lost.

New commands:

- `break` plants faults on purpose and shows which checks notice.
- `keep` writes the failures of the last run as readable tests.
- `check-log` steps real events from a CSV through the model. `draft` draws a first model from them.

Better:

- `vary --jobs` runs commands at the same time, `--resume` goes on after an interruption, `run.uses` names the files that decide a result. A new run keeps the last log as `.old`.
- `vary --confirm` settles what causes the failures with a few more tries.
- `pairs` counts an order by what comes before what: a 5-item order with three small options needs about 20 tries instead of 360.
- `best` takes the first improvement and jumps away when it is stuck. Before, it did worse than random with 20 tries when it started far from a good version.
- `ideas` can ask for angles first, and for what is not taken yet. The draw is even now; before, it pulled back to the usual answers.
- Random stories differ more from each other: half of them leave some choices out, and Hypothesis no longer repeats the story with the most branches.
- `butterfly` starts the generated test once, not once per flip.

The same seed plays other stories than in 0.4.0.

## 0.4.0

Released together with 0.2.0 and 0.3.0. **Coming from 0.1.0, read the first lines of 0.2.0: a green run can turn red.**

New:

- `vary` tries combinations of anything made from options: `options`, `orders` (permutations) and `subsets` (selections), without what `never` rules out. `--pick` chooses `all` (brute force), `pairs`, `nearest`, `best`, `spread` or `random`. A Python function or any command judges each one, and the result names the smallest groups of values that stand only in failures.
- `ideas` prints a request for verbalized sampling: many answers from a language model, each with its probability. `vary --ideas` draws from the answers and tests them like any other option.
- An ad for the toy shop, drawn by code, as an example.
- A [complete guide](docs/guide.md), a [guide to variations of videos](docs/video-variations.md) and the `vary` skill.

## 0.3.0

New, all off until you ask for them in `world.yaml`:

- `views`: each actor opens their lists and screens after every step. One that raises is a finding.
- `carry: N`: a random story plays N journeys on the same data. The adapter needs `next_journey()`.
- `wrong_actor: true`: before each step, somebody who may not do it tries it. `coverage` prints a table of events by actor.
- `actor` may be a list.

## 0.2.0

**This can turn a green run red.** A branch listed under `sometimes` that no step reached now fails the generated test, in `guard` and in `explore` mode. Before, only `coverage` mentioned it.

Run `journey-explorer generate` again after updating: most changes are in the generated test.

Other changes that existing users may notice:

- An adapter's `act` must return `"done"`, `"refused"` or `("refused", "why")`. Anything else, such as a forgotten `return`, fails the run.
- A refused step that changed the system anyway is reported as drift.
- Runs no longer repeat the same stories. `run` picks a seed and prints it; `--seed` repeats it. The generated test on its own uses `JOURNEY_SEED`, or seed 0.
- Errors in the model, such as a typo in `sometimes` or `chains` or a choice without a target, end every command with exit 1. A rule without a `ref` is now a warning, and warnings do not change the exit code.
- `coverage` puts each branch in exactly one list: drifted, played, always refused, switched off, never tried.

New:

- A planned round walks to every branch before the random stories. `--planned off` leaves it out.
- The whole model is walked, not only the first 8 steps. `--max-states` (default 100,000) stops a walk that grows too large; the rest is then "not checked", never "unreachable". `--depth` only limits the counting of paths.
- `adapter.rules()` (optional) lists the rules the adapter checks, and `check` warns about the others.
- `simulate` runs the generated test against the model, takes `--examples`, `--steps` and `--seed`, and prints how many stories reached each branch.
- `tree` finds a record that is stuck while others still move, and names it.
- `butterfly --limit`, and a message when flips were left out.
- `next` lists the failures of the last run and the butterfly mismatches first.

Fixed:

- `butterfly` reported a story as fine that is not in the log, and called a recorded refusal a mismatch.
- `butterfly` played all journeys again for every flip.
- `check` crashed on an unknown record in `creates`, and `requires: {Order: null}` crashed every command.
- `tree --out x.mmd` crashed on true/false and number choices.
- Worlds that share a log and an event name are kept apart.
- Unquoted dates in `world.yaml` broke the generated test. They are now text.

## 0.1.0

First release.
