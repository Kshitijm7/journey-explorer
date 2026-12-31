# journey-explorer

![journey-explorer: a tree of user journeys, branch coverage and a shrunk failing story](https://raw.githubusercontent.com/Kshitijm7/journey-explorer/main/docs/banner.png)

Test your system the way people actually use it, and every version of anything made from options.

Two questions, one tool:

| | **Journeys** | **Variations** |
|---|---|---|
| Question | Does it hold, whatever people do and in whatever order? | Does it hold, whatever options are combined, and which one is best? |
| You describe | who acts, which records move, and the rules, in `world.yaml` | the options, orders and selections, in `variations.yaml` |
| Good for | shops, approvals, bookings, tickets, onboarding | videos and ads made by code, pages, prompts, settings |

**New here? Read the [complete guide](docs/guide.md).** For videos made by code, read [every version of a video](docs/video-variations.md).

It ships as a Python CLI and a [Claude Code](https://claude.com/claude-code) plugin, so an AI agent can run the whole loop and knows what to focus on.

## What it does

**With journeys**

1. **Draws the tree** of every choice. It finds states nobody can reach and places where a record gets stuck.
2. **Plays journeys** on your real code: first a planned walk to every branch, then random stories with [Hypothesis](https://hypothesis.readthedocs.io). A failure comes with a short story that repeats it.
3. **Looks harder** where you ask it to: the wrong person, the wrong moment, a double click, two people at once, a step that hangs, a screen that breaks because of an earlier customer.
4. **Counts honestly**: every branch is played, drifted, always refused, not tested, switched off, not reached because of a fault, or never tried. A run that was cut off says so.
5. **Doubts your checks**: it plants faults on purpose and shows which ones nobody would notice.
6. **Reads real events**: it compares a log with your model, or drafts a first model from it.
7. **Says what to do next**, and keeps each failure as a readable test.

**With variations**

1. **Picks** what to try: everything, a small set that covers every pair, the nearest to your brief, the best score, or the most different.
2. **Names the cause** of the failures, not only the versions that failed.
3. **Brings in new ideas** from any language model and tests them with all other options.

## Where to start

| You have | Start with |
|---|---|
| A log of real events | `journey-explorer draft events.csv --out world.yaml` |
| A process in your head | [Make a world](docs/guide.md#2-make-a-world), then `check`, `tree` and `simulate`. No code needed yet |
| A model and a running system | Write the [adapter](#the-adapter), then `generate` and `run` |
| Something with options, such as a video | [Vary anything](docs/guide.md#4-vary-anything), then `vary` |
| Five minutes | [Try it on the toy shop](#try-it-on-the-toy-shop) |

## Commands

| Command | What it does |
|---|---|
| `check` | Names errors in the model, and warns about rules nobody checks |
| `tree` | Every branch, dead ends and unreachable states; `--out tree.mmd` draws a diagram |
| `simulate` | Plays the journeys against the model itself, without your system |
| `generate` | Writes the test into your project |
| `run` | Plays the journeys on your system and prints the count and the seed. `--part`, `--minutes` and `--resume` for runs that take long |
| `coverage` | What became of every branch, and why |
| `butterfly` | Replays a story with one choice flipped at a time |
| `next` | What to fix, test or ask next, most important first |
| `keep` | Writes the failures of the last run as tests that stay |
| `break` | Plants faults on purpose and shows which checks notice |
| `check-log` | Steps real events from a CSV through the model |
| `draft` | Draws a first model from real events |
| `vary` | Tries combinations of options, orders and selections |
| `ideas` | Prints what to ask a language model for unusual ideas |

## Use cases

| You want to know | How |
|---|---|
| Does every path from sign-up to payment work, not just the happy path? | `run` |
| Can a cancelled order ever keep the customer's money? | a rule in `world.yaml`, then `run` |
| Can an unpaid order be shipped? | `wrong_moment: true`, then `run` |
| Can somebody do what they may not do? | `wrong_actor: true`, then `run` |
| What happens on a double click, or when two people act at the same moment? | `twice` and `together`, then `run` |
| Does a list break because of an earlier customer? | `views` and `carry`, then `run` |
| We wrote 40 tests. Would they notice a fault? | `break` |
| One story takes a minute. How do I still get results? | `run --part`, `--minutes` and `--resume` |
| Do our real customers follow the model? | `check-log` |
| The spec says one thing and the code does another. Who decides? | `differs` in `world.yaml`, then `next` |
| Which of 2,000 versions of my ad break, and why? | `vary --pick pairs --confirm` |
| Which versions fit my brief best? | `vary --pick nearest` or `--pick best` |
| Can I get headlines nobody has thought of, and test them? | `ideas --angles`, then `vary --ideas` |

Journeys fit any system where records move through states because people act on them:

- **Shops and order flows**: cart, checkout, partial payment, cancel, refund, ship, return.
- **Approval flows**: leave requests, expense claims, purchase approvals, content review.
- **Booking systems**: reserve, confirm, reschedule, no-show, cancel with or without a fee.
- **Support tickets**: open, assign, wait on customer, reopen, escalate, close.
- **Warehouses**: receive goods, reserve stock, pick, pack, dispatch, report a shortage.
- **Onboarding**: invite, sign up, verify, add payment, trial ends, upgrade or churn.

## Install

```bash
pip install git+https://github.com/Kshitijm7/journey-explorer
```

Python 3.11 or newer. The only dependencies are `hypothesis` and `pyyaml`. The test it writes into your project needs only `hypothesis`.

As a Claude Code plugin:

```
/plugin marketplace add Kshitijm7/journey-explorer
/plugin install journey-explorer@journey-explorer
```

The plugin adds seven skills: `journey-explorer` (the loop), `model`, `tree`, `run`, `butterfly`, `next` and `vary`.

## Try it on the toy shop

`examples/toyshop` is a tiny shop: a lead is won or lost, a won lead becomes an order, and the order is paid (in part or in full), shipped and delivered, or cancelled. Eight bugs can be switched on with `SHOP_BUGS`.

```bash
git clone https://github.com/Kshitijm7/journey-explorer && cd journey-explorer
pip install -e ".[dev]"
W=examples/toyshop/world.yaml
```

Check the model and draw the tree:

```
$ journey-explorer check $W
model is consistent
warning: rule R2 has no decision ref

$ journey-explorer tree $W
paths up to depth 8: 22
branches: 11
unreachable: ['Order:returned']
```

Nothing in the model leads to `returned`, so the tree reports it. R2 has no source for who decided it, so `check` warns.

Run journeys on the real shop:

```
$ journey-explorer generate $W
$ journey-explorer run $W --seed 1
AssertionError: must happen but never did: Order:shipped-deliver
seed 1 (repeat with --seed 1)
Stories: 65 (7 planned), attempts to shorten a failure included.
11 branches exist: 10 played (90%), 0 drifted, 0 always refused, 1 switched off, 0 never tried.
```

The run is red although nothing broke: `world.yaml` says a delivery must happen, and the example adapter keeps the courier switched off. Switch the courier on:

```
$ export TOYSHOP_COURIER=on
$ journey-explorer run $W --seed 1
1 passed, 1 skipped
seed 1 (repeat with --seed 1)
Stories: 62 (7 planned), attempts to shorten a failure included.
11 branches exist: 11 played (100%), 0 drifted, 0 always refused, 0 switched off, 0 never tried.
```

Switch on the part-payment bug, where a part payment marks the order as fully paid, and flip choices of a recorded story:

```
$ SHOP_BUGS=part_pay journey-explorer butterfly $W
as recorded: paths split at step 2 (pay), model expected vs real {'Order': ['part_paid', 'paid']}
```

Switch on the refund bug, where cancelling a paid order keeps the money, and ask what to do next:

```
$ SHOP_BUGS=refund journey-explorer run $W --seed 1
AssertionError: rule R2 broken: ['cancelled order still holds 100']
story: win -> pay{"amount": "full"} -> cancel

$ journey-explorer next $W
1. [fix] rule R2 broken: ['cancelled order still holds 100']; story: win -> pay{"amount": "full"} -> cancel
2. [test] never tried: Lead:new-lose
...
```

Without `--seed`, every run plays other random stories and prints the seed that repeats them. `journey-explorer keep $W` turns the failure into a test that stays.

**Look harder.** The other six bugs hide from an ordinary run. The switch for each one stands as a comment in `world.yaml`; take the `#` away (`twice` goes to the event itself) and run `generate` again:

| `SHOP_BUGS=` | Switch | What the run says |
|---|---|---|
| `early_ship` | `wrong_moment: true` | `ship was done at the wrong moment: the model does not allow it when Order is placed` |
| `roles` | `wrong_actor: true` | `Picker did cancel, which only Salesperson may do` |
| `race` | `together: [pay, cancel]` | `cancel and pay{"amount": "part"} at the same moment: wrong 20 of 20 times` |
| `refund_twice` | `twice: same` at `cancel` | `rule R2 broken: ['cancelled order still holds -100']` |
| `old_orders` | `views` and `carry` | `view open_orders of Accounts crashed: KeyError: 'refund'` |
| `hang` | `step_limit: 5` | `cancel was not done after 5 seconds` |

**Doubt the checks.** Would they notice a fault at all?

```
$ journey-explorer break $W --seed 1 --jobs 4
...
ship lets anybody do it: NOBODY NOTICED; switch on wrong_actor
...
30 faults planted, 10 noticed, 5 harmless, 15 not noticed
```

**Read real events.** No adapter needed:

```
$ journey-explorer check-log $W examples/toyshop/events.csv
3 of 4 cases fit the model
  ship when Order is placed: 1 case, such as C3
```

**Vary the shop's ad**, a short film drawn by code:

```
$ journey-explorer vary examples/toyshop/ad.yaml --ideas examples/toyshop/ad_ideas.json --confirm 60 --seed 1
3,888 combinations exist (1,944 ruled out by never), 77 tried: 26 passed, 51 failed, 1,867 not tried.
cause: theme=night, ink=black: confirmed, explains 2 of 11 failures
...
```

## The world model

```yaml
actors: [Salesperson, Accounts, Picker, Courier]

entities:
  Order:
    states: [placed, part_paid, paid, shipped, delivered, cancelled]
    initial: placed
    final: [delivered, cancelled]

events:
  pay:
    actor: Accounts
    entity: Order
    from: [placed, part_paid]
    params: {amount: [part, full]}
    to_by: {amount: {part: part_paid, full: paid}}

rules:
  - id: R2
    text: A cancelled order holds no money
    ref: "Refund policy, section 3"

sometimes:
  - "Order:shipped-deliver"

differs:
  - question: Can a part-paid order be shipped if the customer asks?

run:
  adapter: myapp.journeys:Adapter
  test_path: tests/test_journeys.py
```

| Part | Meaning |
|---|---|
| `actors` | Roles that act |
| `entities` | Records that move, with their states. An entity made by an event (`creates:`) does not exist until that event runs |
| `events` | Who does what (one actor or a list), from which states, to which state. `params` and `to_by` model a choice that changes the outcome. `also` moves other records the same event changes, as in `also: {Order: delivered}`, or only from certain states, as in `also: {Order: {open: overdue}}`. `requires` guards on other records, as in `requires: {Order: [open]}` |
| `rules` | What must always hold. `ref` points to where the owner decided it. `when` plus `forbid` makes a rule the model can check by itself; both take a state or a list |
| `sometimes` | Branches a run must reach at least once, or it fails |
| `chains` | The usual paths, by event name. Half the random steps follow them, so stories get deep |
| `differs` | Open questions where the spec and the code disagree |
| `views` | Lists and screens each actor opens after every step, as in `{Accounts: [open_orders]}`. One that raises is a finding |
| `carry` | How many journeys a random story plays on the same data. Default 1 |
| `wrong_actor` | `true`: before each step, somebody who may not do it tries it, and must be refused |
| `wrong_moment` | `true`: every step is tried once when the model does not allow it, for each state of its record, and must be refused |
| `wrong_moment` (at an event) | `same`: an answer that changes nothing is fine at the wrong moment, as in "already done" |
| `action` (at an event) | The button. Two events with the same one are not tried in each other's place |
| `system` | Actors that are no people, such as a clock. They do only their own events |
| `twice` (at an event) | `refused`: the same step at once again must be refused. `same`: it may be accepted, but must change nothing |
| `together` | `true` or a list of events: every two of them are done at the same moment, 20 times on fresh data. Right is what one order or the other allows. `{events: [...], tries: 50}` for more |
| `walk_on` | Random steps after each planned way. Default 0 |
| `step_limit` | Seconds for one step. A step that hangs is a finding with its story |
| `run` | Your adapter, where to write the test, and optionally the command and test base class |

## The adapter

The adapter is the one piece of code you write. It drives your real system through the same functions your screens or API call, acting as the named role.

```python
class Adapter:
    def setup(self): ...                 # once per journey
    def initial(self): ...               # fresh system state
    def enabled(self, event): ...        # False to switch an event off
    def act(self, event, actor, params, pick):
        ...                              # return "done", "refused" or ("refused", "why"); ("skipped", "why") if it was not tried; "unknown" if the answer got lost
    def observe(self): ...               # {"Order": "paid", ...}
    def check(self, rule_id): ...        # rows that break the rule, [] if none
    def rules(self): ...                 # optional: the rule ids check() knows, so `check` can warn about the rest
    def look(self, actor, view): ...     # optional: open a view of `views`; raise if it breaks
    def next_journey(self): ...          # needed for `carry`: observe() moves to new records, the old ones stay
    def session(self, actor): ...        # optional, for `together`: an object with act() and a connection of its own
    def offers(self, event, actor): ...  # optional: does this person see the button of an event that a clock does?
    def drain(self): ...                 # let every actor clear their queue
    def leftovers(self): ...             # work nobody could clear
    def teardown(self): ...              # roll back
```

`pick` is a random number from 0 to 99 for choosing which record or line to act on, so Hypothesis can shrink that choice too. See `examples/toyshop/adapter.py`.

## How it works

- `model.py` reads `world.yaml` and defines one step: which events are possible in a state and where each one leads. The tree, the simulation, the generated test and the butterfly check all use these rules.
- `codegen.py` writes a self-contained test into your project, with the model inlined. The **planned round** is a plain loop: it takes the shortest way to each branch not played yet, longest way first, on fresh data each time. When a step on the way is refused, it tries one other way. Wrong moments and pairs at the same moment are plain loops too. The **random round** is a Hypothesis `RuleBasedStateMachine`: each step picks a possible event and choice, runs it through your adapter, compares the real state with the model's, checks every rule, and writes one line to the journey log. Half of these stories leave some choices out, so that rare mixes of the others appear.
- `simulate` runs that same test against the model itself, so you see how often each branch is reached before you write an adapter.
- `variations.py` picks and tries combinations. It shares nothing with the journeys but the command line, so it works on any project.
- `coverage.py`, `butterfly.py`, `next.py` and `keep.py` read that log.
- `doubt.py` (`break`) puts one lie at a time between the test and your adapter. Your system is not touched.
- `logs.py` steps real events through the same model, or draws one from them.
- `guard` mode fails at the first problem (for CI). `explore` mode keeps going and reports every distinct problem at the end.

## What it does not do

- It does not play every order of steps. Even a small flow has billions. It reaches every *branch* it can and counts what it did not reach.
- A branch is one record's state, an event and a choice. The states of the other records at that moment are not part of it, so 100% of branches is not every step in every situation.
- The model holds **one record of each kind**. A second order replaces the first, so nothing about two orders side by side is tested.
- Two people at the same moment are only tested with `together`, and only for two single steps. "Not seen to break" is not a proof.
- Unless you switch them on, a story starts on fresh data, each event is tried only by its own actors, and only when the model allows it.
- A rule is only checked if the model (`when` plus `forbid`) or your adapter checks it.

The ideas come from existing tools: Hypothesis stateful testing, GraphWalker's edge coverage, Antithesis's "sometimes" assertions, pairwise testing and verbalized sampling. See [docs/prior-art.md](docs/prior-art.md) for what each one does and why this is a separate tool.

## Development

```bash
pip install -e ".[dev]"
python -m pytest
```

What changed in each version stands in the [release notes](CHANGELOG.md).

## License

MIT
