# The complete guide

journey-explorer answers two kinds of question about any project:

| | **Journeys** | **Variations** |
|---|---|---|
| Question | Does it hold, whatever people do and in whatever order? | Does it hold, whatever options are combined? And which one is best? |
| You describe | who acts, which records move, the rules (`world.yaml`) | the options, orders and selections (`variations.yaml`) |
| Good for | apps, approval flows, orders, bookings, tickets, onboarding | videos and ads made by code, pages, prompts, settings, devices, prices |
| Main command | `journey-explorer run world.yaml` | `journey-explorer vary variations.yaml` |

If things happen **one after another**, it is a journey. If things are **chosen together**, it is a variation. [Both at once](#6-journeys-and-variations-together) works too.

Contents: [Install](#1-install) · [Make a world](#2-make-a-world) · [Play the journeys](#3-play-the-journeys) · [Vary anything](#4-vary-anything) · [Creative ideas](#5-creative-ideas-by-verbalized-sampling) · [Both together](#6-journeys-and-variations-together) · [Any kind of project](#7-use-it-in-any-kind-of-project) · [Check a hypothesis](#8-check-a-hypothesis) · [When something is odd](#9-when-something-is-odd)

## 1. Install

```bash
pip install git+https://github.com/Kshitijm7/journey-explorer
```

Python 3.11 or newer. In Claude Code, install the plugin and say what you want to test; the skills know the rest.

## 2. Make a world

A world is the model of how your system should work. Write it from what the owner says, not from the code: a model copied from the code agrees with every bug in it.

**Ask four questions**

1. Who does something? → `actors`
2. What changes while they do it, and through which states? → `entities`
3. What can they do, from where, and where does it lead? → `events`
4. What must never happen? What must happen at least once? → `rules` and `sometimes`

**Start small.** This is a whole world:

```yaml
actors: [Salesperson, Accounts]

entities:
  Order:
    states: [placed, paid, cancelled]
    initial: placed
    final: [paid, cancelled]

events:
  pay: {actor: Accounts, entity: Order, from: placed, to: paid}
  cancel: {actor: Salesperson, entity: Order, from: placed, to: cancelled}

rules:
  - {id: R1, text: A cancelled order holds no money, ref: "Refund policy, section 3"}

sometimes: ["Order:placed-pay"]
```

**Then add what you need**

| You need | Write |
|---|---|
| A choice that changes the outcome | `params: {amount: [part, full]}` and `to_by: {amount: {part: part_paid, full: paid}}` |
| A choice that does not | `params` alone |
| An event that makes a new record | `creates: Order` |
| An event that also moves another record | `also: {Order: done}` |
| An event that depends on another record | `requires: {Order: [paid]}`; `null` means "does not exist yet" |
| Several people who may do it | `actor: [Accounts, Manager]` |
| A rule the model can check by itself | `when: {Order: shipped}` and `forbid: {Lead: lost}` |
| The usual paths, so random stories get deep | `chains: {main: [win, pay, ship]}` |
| A question nobody has answered | `differs: [{question: "May a part-paid order be shipped?"}]` |

**Check it, look at it, try it without your system**

```bash
journey-explorer check world.yaml       # errors, and warnings worth a look
journey-explorer tree world.yaml        # every branch, dead ends, states nobody can reach
journey-explorer tree world.yaml --out tree.mmd   # the same as a diagram
journey-explorer simulate world.yaml    # does the model obey its own rules?
```

`simulate` needs no adapter, so you can finish the model first.

## 3. Play the journeys

**Write the adapter**, the one piece of code that is yours. It does what your screens do, through the same functions:

```python
class Adapter:
    def setup(self): ...                 # once per story
    def initial(self): ...               # fresh system state
    def enabled(self, event): ...        # False switches an event off
    def act(self, event, actor, params, pick):
        ...                              # "done", "refused" or ("refused", "why"), ("skipped", "why")
    def observe(self): ...               # {"Order": "paid"}; None for a record that does not exist
    def check(self, rule_id): ...        # rows that break the rule, [] if none
    def rules(self): ...                 # optional: the rule ids check() knows
    def look(self, actor, view): ...     # optional: open a screen or list; raise if it breaks
    def next_journey(self): ...          # optional: point observe() at new records, keep the old ones
    def drain(self): ...                 # let every actor clear their queue
    def leftovers(self): ...             # work nobody could clear
    def teardown(self): ...              # undo everything
```

`examples/toyshop/adapter.py` is a complete one. Name yours in the world:

```yaml
run:
  adapter: myapp.journeys:Adapter
  test_path: tests/test_journeys.py
```

**Generate, run, read**

```bash
journey-explorer generate world.yaml
journey-explorer run world.yaml
journey-explorer next world.yaml
```

`run` first walks to every branch by the shortest way, then plays random stories. It ends with the seed that repeats it and a count of every branch:

| Word | Means | Do |
|---|---|---|
| played | it worked at least once | nothing |
| drifted | the system landed somewhere else than the model says | fix the system, or ask the owner whether the model is wrong |
| always refused | the system said no every time | read the reasons in `coverage` |
| not tested | the adapter answered `("skipped", "why")` | make the try possible, or live with the gap |
| switched off | `adapter.enabled` returned False | switch it on, or say why not |
| not reached | every way leads through a step that drifted or was refused; the report names it | fix that step first |
| never tried | no story got there | look at what stands in front of it |

A failure comes with a short story, such as `win -> pay{"amount": "full"} -> cancel`. Repeat those steps by hand, fix the cause, and keep the story as a test of its own.

**Look harder.** Each of these is off until you ask for it:

```yaml
views: {Accounts: [open_orders]}   # open these after every step; one that raises is a finding
carry: 2                           # a random story plays 2 journeys on the same data
wrong_actor: true                  # before each step, somebody who may not do it tries it
wrong_moment: true                 # every step is tried when the model does not allow it
together: [pay, cancel]            # two of these at the same moment, 20 times
step_limit: 30                     # seconds; a step that hangs becomes a finding
```

And at an event, `twice: refused` or `twice: same` does it a second time at once, like a double click.

`views` with `carry` finds the list that breaks only because of an earlier customer. `wrong_actor` finds the missing permission check; `coverage` then prints a table of who could do what. `wrong_moment` finds the step that nobody guards, such as shipping an unpaid order; its question is always "is the model wrong, or the system?". `together` finds the payment that is taken twice. Try them on the toy shop: every switch has its bug in `examples/toyshop/shop.py`.

The output says "wrong 7 of 20 times" or "not seen", never "safe".

**Two people need two sessions.** For `together`, give the adapter a `session(actor)`. It is called in the thread of each person and returns an object with its own connection and an `act` like the adapter's. If it has a `close`, that is called at the end, in the same thread.

```python
def session(self, actor):
    return Desk(self.file)      # opens a connection of its own; Desk has act() and close()
```

Three things have to be true, or the check shows nothing:

1. **Committed.** Each step commits. What one connection has not committed, the other cannot see.
2. **Cleaned up by you.** No rollback removes the data any more, so `teardown` has to.
3. **Not the same.** When both share one session, the run warns, because then the database sees one person, not two.

`examples/toyshop/db_adapter.py` is a complete example on SQLite. Try it with `SHOP_BUGS=race`.

**What `act` answers.** `"done"` and `"refused"` say what the system did. Two more answers keep the result honest:

- `("skipped", "no till in this test")`: the adapter did not try. The report counts it as not tested. Never answer `"refused"` for that, because it would count as proof that the system refuses.
- `"unknown"`: the system may or may not have done it, for example after a lost connection. The story then ends without blaming anybody.

**No false alarms.** Four keys say how things are, when a try would blame the system for doing the right thing:

```yaml
actors: [Salesperson, Accounts, Clock]
system: [Clock]                          # no person: does only its own events
entities:
  Order: {states: [open, overdue, paid, cancelled], initial: open, final: [paid, cancelled]}
  Day: {states: [today, tomorrow], initial: today, final: [today, tomorrow]}
events:
  pay: {actor: Accounts, entity: Order, from: [open, overdue], to: paid}
  cancel: {actor: Salesperson, entity: Order, from: open, to: cancelled, action: cancel}
  write_off: {actor: Salesperson, entity: Order, from: overdue, to: cancelled, action: cancel}   # the same button
  next_day: {actor: Clock, entity: Day, from: today, to: tomorrow, also: {Order: {open: overdue}}}
  remind: {actor: Salesperson, entity: Order, from: overdue, to: overdue, wrong_moment: same}     # "nothing to remind" is fine
wrong_actor: true
wrong_moment: true
```

- `action`: two events behind one button. Where one of them is allowed for this person, the other is not tried.
- `wrong_moment: same` at an event: the answer may be friendly, as long as nothing changes.
- `system`: a clock or a nightly job never tries what people do. People try its events only if the adapter's `offers(event, actor)` returns True.
- `also` with a state for each state moves only the records it names.

**Would your checks notice?** A rule that cannot fail protects nothing. `journey-explorer break world.yaml --jobs 4` plants one fault at a time between the test and your adapter (a step does nothing, is done twice, is always refused, anybody may do it, any moment is accepted) and tells which check noticed, or that nobody did and what to switch on. Your system is not touched. It cannot prove a rule of your own: for that, break the system by hand once and see the rule fail.

**Keep a failure.** `journey-explorer keep world.yaml` writes each failure of the last run as a short test into `test_kept.py` next to the generated one. It is red until the fault is fixed, and stays as a guard afterwards.

**Real events.** `journey-explorer check-log world.yaml events.csv` steps real cases through the model and names the first step that does not fit. It needs no adapter: a CSV with the columns `case`, `time`, `event` and, if you have it, `actor`. A history of states with `from` and `to` is even better. Other column names: `--columns case=order_id,event=step`. It also shows what people do and your tests never play.

No model yet? `journey-explorer draft events.csv --out world.yaml` draws a first one from such a file. It shows what was seen, not what is allowed. The rules still come from the owner.

**Flip one choice.** `journey-explorer butterfly world.yaml` replays a story and changes one choice at a time.

**Runs that take long.** When one story takes a minute, look at the plan first. It is printed before the start, and each story says how far the run is:

```
to play: planned 7, moments 7, random up to 50 stories, about 40 minutes
story 1 of about 64: planned, 4 steps, 41.8 s; about 39 minutes left
```

- **Play parts.** `run world.yaml --part planned`, then `--part moments`, `--part together`, `--part random`. Each writes its own log, such as `journeys.random.jsonl`, and `coverage`, `next` and `keep` read them together. A part is not red because a `sometimes` branch belongs to another one; `coverage` judges that over all of them. A whole `run` removes the logs of the parts.
- **Set a limit.** `--minutes 30` stops between two stories and says what was not played. Such a run is not green.
- **Go on.** `run world.yaml --resume` plays what is missing after a limit or an interruption, with the same `--part` if there was one. Findings are written at once, so nothing is lost. In `guard` mode a run ends at its first finding, so there `--resume` only repeats it; use `explore` to go on after a finding.
- **Find the slow part.** `coverage` shows the five slowest steps. Setup and cleanup count for the story, not for a step.
- **Go further on each way.** With `walk_on: 3`, each planned walk adds three random steps, because faults often show a little later and the expensive setup is done already.

Without the command line, for example under another test runner, the same works with environment variables: `JOURNEY_LOG`, `JOURNEY_SEED`, `JOURNEY_PART=planned,moments`, `JOURNEY_MINUTES`, `JOURNEY_RESUME=1`, and `JOURNEY_PROGRESS=off` or a number of seconds between two lines.

**In CI**, commit the generated test. It needs only `hypothesis`, and without `JOURNEY_SEED` it always plays the same stories. Run `journey-explorer run` with a new seed every night to look further.

## 4. Vary anything

A variations file names what can be combined and how to judge the result:

```yaml
options:                         # one value of each
  format: [tall, square, wide]
  length: [6, 15, 30]
orders:                          # every order; {of: [...], size: 2} for the first two places only
  scenes: [hook, product, offer]
subsets:                         # every selection; without size, from none to all
  badges: {of: [Free delivery, New], size: [0, 1]}

never:                           # what makes no sense
  - {format: wide, length: 6}
  - scenes: {before: [offer, product]}

target: {format: tall, length: 15, scenes: [hook, product, offer]}   # the brief
weights: {format: 3}                                                 # what matters most in it

run:
  command: python make.py {file} out/{id}.mp4
  timeout: 300        # seconds for one try
  uses: []            # files that decide the result, such as [make.py, "parts/*.png"]
```

`never` compares options with a value or a list of values, orders with `first`, `last`, `before: [a, b]` or `has`, and subsets with `has`.

**Judge a variation** in one of two ways:

- `check: module:function`. A Python function that gets the choice as a dict. It returns a list of problems, empty if there are none, or `{"problems": [...], "score": 87}`.
- `command: any program`. It runs once per variation. `{file}` becomes a JSON file with the choice, `{id}` a short name for it, `{format}` the value of that option. The same is in the environment as `VARIATION` and `VARIATION_ID`. Exit code 0 is a pass. A last line such as `{"problems": [], "score": 87}` is read too. The command starts without a shell, so write pipes and `&&` in a script.

**Pick which ones to try**

| `--pick` | Tries | Use it when |
|---|---|---|
| `all` | every combination: brute force | there are few, or a try is fast. The only one that proves something about all |
| `pairs` (default) | a small set in which every two values meet once; `--strength 3` for every three | there are too many. Many faults need only one or two values to show |
| `nearest` | the closest to `target`, nearest first | you have a brief and want what fits it best |
| `best` | starts at the target, follows the score one change at a time, and jumps away when it is stuck | the check gives a score |
| `spread` | the most different from each other | you want a wide choice to look at |
| `random` | any | you want an unbiased sample |

**Orders are counted by what they say:** a before b, a first, a last. So `pairs` tries "hook before offer" with every length, but not every whole order with every length. For five things in order and three small options that is about 20 tries instead of 360.

How near is near: a different value counts 1, a number by how far it is off, an order by how many pairs are swapped, a subset by what it shares. `weights` multiplies. Options that the target does not name do not count.

**Slow tries, such as renders**

- `--jobs 4` runs four commands at the same time. Leave it at 1 for a program that already uses the whole machine, as most video renderers do.
- `--resume` goes on after an interruption. What passed is taken over, what failed or is missing is tried. If you name the files that decide the result in `run: {uses: [make.py]}`, a change in them makes the old results invalid; without it you are warned.
- A new run without `--resume` keeps the last log as `variations.jsonl.old`.

`--limit N` stops after N, `--seed N` repeats a run, `--list` shows the plan and tries nothing, `--out plan.json` saves it for another tool, `--only format=tall,wide` narrows an option.

**Read the result**

```
$ journey-explorer vary examples/toyshop/ad.yaml --ideas examples/toyshop/ad_ideas.json --pick all --seed 1
3,888 combinations exist (1,944 ruled out by never), 1944 tried: 558 passed, 1386 failed, 0 not tried.
picked by all, seed 1
suspect: theme=night, ink=black: in 324 of 1386 failures and in no pass
```

A **suspect** is the smallest group of values that stands in failures and in no pass. After `--pick all` it is certain: black text on the night theme always fails. After any other pick it is a guess. `--confirm` settles it with a few more tries: it puts the suspect into versions that passed, and checks that the failure goes away when any part of the suspect is changed. Only then it says `cause`. In our tests it named a single cause of two values every time, with 5 or 6 extra tries; with many causes at once, about 19 of 20 named causes were right. Add what is truly impossible to `never`, fix the rest.

**From many to one**

1. `--pick pairs --confirm` finds what breaks and why. Fix it, or rule it out.
2. `--pick nearest` or `--pick best` finds what fits.
3. `--pick all --only ...` settles the last few, and a person chooses.

## 5. Creative ideas by verbalized sampling

Ask a language model for one headline ten times and you get nearly the same headline ten times. [Verbalized sampling](https://arxiv.org/abs/2510.01171) asks once for many answers, each with the probability the model would give it. The unusual ones come out too, and you can leave out the usual ones. Asking for **angles first** goes further, see below.

```yaml
options:
  format: [tall, wide]
ideas:
  headline:
    ask: "The first line of a short ad for a toy shop, at most 8 words"
    keep: 3                # how many to draw
    max_probability: 0.1   # leave out what everybody would say; leave this line out to keep all
```

1. `journey-explorer ideas variations.yaml --count 20` prints the request.
2. Give it to any model and save the JSON, as in `examples/toyshop/ad_ideas.json`.
3. `journey-explorer vary variations.yaml --ideas answers.json --pick pairs`.

The tool leaves out answers that say nearly the same and tells you which. It then draws `keep` of the rest, each with the same chance: the stated probability only decides who takes part. Drawing by it would pull back to the usual. From then on `headline` is an option like any other, so ideas and layouts are tested together. Another `--seed` draws others.

**Angles first.** Ask in two steps. First the model names ways in which the answers can differ, such as feeling, speaker and form. Then the tool, with its own dice, picks combinations that lie far apart and asks for one answer to each:

```
journey-explorer ideas variations.yaml --angles                         # the first request; save the answer as angles.json
journey-explorer ideas variations.yaml --angles angles.json --count 8   # the second; save the answer as answers.json
journey-explorer vary variations.yaml --ideas answers.json
```

In [one study](https://arxiv.org/pdf/2606.10302) this gave about twice the variety of verbalized sampling at the same quality. It was measured on general creative tasks, not on ads.

**More rounds.** Small rounds beat one long list. `--ideas` can be given several times, and `ideas --after variations.jsonl` tells the model what is taken and why other ideas failed.

Two things to know. The tool calls no model itself. And the probabilities are what the model says about itself, a rough label for "how usual". Whether they help more than simply asking for a list is disputed. They say nothing about quality. Quality is the job of your check, and of a person.

## 6. Journeys and variations together

Play all journeys once per surrounding: device, language, way of paying, empty or full database.

```yaml
options:
  database: [empty, full]
  language: [en, de]
run:
  command: journey-explorer run world.yaml --seed 1 --log journeys-{id}.jsonl
```

In `setup`, the adapter reads its surrounding:

```python
surrounding = json.loads(os.environ.get("VARIATION", "{}"))
```

`--pick pairs` keeps the number of runs small, and the suspects say which surrounding breaks the journeys.

## 7. Use it in any kind of project

The tool knows nothing about your subject. It needs two things: a list of what can happen, and a way to say "this is wrong".

| Project | Use | What varies | What says "wrong" |
|---|---|---|---|
| Web or mobile app | journeys | what people do, in which order | rules, drift, crashed screens |
| API | journeys | calls and their order | status codes, rules on stored data |
| Videos made by code | [variations](video-variations.md) | format, length, scenes, text | text that does not fit, too short to read, contrast |
| Web page or design | variations | theme, language, width, content length | overflow, contrast, a missing element |
| Prompt or AI agent | variations | wording, model, examples, order of parts | a test on the answer; the score is the share that passes |
| Settings and installation | variations | versions, systems, flags | the exit code of the test suite |
| Price or rule table | variations with `all` | all inputs | a second, simpler calculation that disagrees |
| Data import | both | file shape, encoding, order of files | totals that do not match |

It works for any language: journeys talk to your system through a small Python adapter, which may call HTTP or a command line. Variations start any program.

**What makes a good check:** it can fail (try it on something bad first), it says what is wrong in words, and it is fast. Judge the plan before the expensive result.

## 8. Check a hypothesis

A hypothesis is a sentence that could be false. Write it down so that the tool can try to break it.

| Your sentence | Write it as |
|---|---|
| "A cancelled order never keeps money" | a rule, then `run` |
| "Delivery is possible" | `sometimes`, then `run` |
| "The text fits in every format" | a check, then `vary` |
| "Version B is better than A" | a score, then `vary --pick all --only version=A,B` |

And read the answer for what it is:

- **It failed once:** the sentence is false. You have the example.
- **Nothing failed after `--pick all`:** it is true for every combination you listed, as far as your check can see.
- **Nothing failed after anything else:** not broken yet. The count says how much was not tried.

A better score is a better score, not proof that people like it. For that, show the best few to people.

Underneath, random stories come from [Hypothesis](https://hypothesis.readthedocs.io), the Python library, which also shortens a failure to its smallest story.

## 9. When something is odd

| You see | Because |
|---|---|
| `must happen but never did` | a `sometimes` branch was refused, switched off or never tried; `coverage` says which |
| drift after the first step | `observe()` and the model name the starting state differently |
| a rule that never fails | nobody checks it: add it to `check` and to `rules()`, then break it on purpose once |
| `next_journey() must point observe() at new records` | `observe()` still shows the old customer |
| changes in `world.yaml` do nothing | run `generate` again |
| `combinations are too many to try without asking` | use `pairs`, or say `--limit` |
| `everything failed, so the failures cannot be compared with a pass` | the check itself or the command is probably broken; read the first failure |
| `cut off after ... stories` | the process ended before the run did; `run --resume` goes on |
| `not played in this part, so not judged here` | a `sometimes` branch belongs to another part; `coverage` judges it over all logs |
| `both people share one session` | the adapter has no `session(actor)`, or it returns the same object twice |
| two runs differ | the seed; it is printed at the end |
| `at the wrong moment ... Is the model wrong, or the system?` | the model is incomplete, or a guard is missing; ask the owner |
| `the step could not be interrupted here` | on Windows a hanging step ends the whole run; its story is still in the log, and `next` shows it |

**What it cannot do.** Two at the same moment means two single steps, not two whole journeys. It holds one record of each kind. It reaches every branch, not every order of steps. And it finds only what a rule, a view or a check can see.
