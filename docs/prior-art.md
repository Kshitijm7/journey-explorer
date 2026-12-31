# Prior art

What already exists, what journey-explorer borrows from it, and why it does not simply use it.

| Tool | What it does | What we borrow | Why not just use it |
|---|---|---|---|
| [Hypothesis](https://hypothesis.readthedocs.io/en/latest/stateful.html) stateful testing | Chains rules into random runs, checks invariants after each step, shrinks a failure to the shortest run | The engine itself: generated tests are Hypothesis state machines | It needs a hand-written machine per system and says nothing about which business branches were reached |
| [Hypothesis observability](https://hypothesis.readthedocs.io/en/latest/reference/integrations.html) and [Tyche](https://github.com/tyche-pbt/tyche-extension) | JSONL record of every test case with `event()` labels; Tyche shows it in VS Code | Every step is labelled with its branch, so Tyche can show the counts | Labels only; it does not know the tree of possible branches |
| [HypoFuzz](https://pypi.org/project/hypofuzz/) (now `hypothesis[fuzz]`) | Coverage-guided fuzzing of Hypothesis tests for hours | Optional overnight runs of the generated test | Steers by code lines, not by business branches |
| [GraphWalker](https://github.com/GraphWalker/graphwalker-project/wiki/Generators-and-stop-conditions) / [AltWalker](https://github.com/altwalker/altwalker) | Walks a drawn graph of states until every edge is covered | The vocabulary: edges, edge coverage, "walk to the nearest unvisited edge": the planned round takes the shortest way to each branch not played yet | Java, GPL, no shrinking, model kept apart from the code; its repository was archived in October 2026 |
| [Schemathesis](https://schemathesis.readthedocs.io/en/stable/guides/stateful-testing/) stateful testing | Chains API calls from OpenAPI links as a Hypothesis state machine | Links declared as data | Needs an OpenAPI schema; many business apps have none |
| [Antithesis](https://antithesis.com/docs/concepts/properties_assertions/sometimes_assertions/) | Deterministic simulation; "Sometimes" assertions must be hit at least once | The `sometimes` list: branches a run must reach, or it fails | Paid service built for distributed systems |
| [FizzBee](https://fizzbee.io) and [Quint](https://github.com/informalsystems/quint) | Model checkers that explore every state of a spec | Walking every situation of the model until nothing new appears | A second language and a second copy of the model |
| [allpairspy](https://pypi.org/project/allpairspy/) / [PICT](https://github.com/microsoft/pict) | Pairwise combinations of options | `vary --pick pairs`: few variations in which every two values meet | They list the combinations; trying them, judging them and naming what the failures share is left to you |
| [Verbalized sampling](https://arxiv.org/abs/2510.01171) | Asks a language model for several answers with their probabilities, against always getting the same one | `ideas` and `vary --ideas` | A way of asking, not a test: here the answers become options and are checked with all others |

The gap: none of these keeps one readable model of the system's journeys and uses it for the tree, the real runs, branch coverage, butterfly checks and a "what to test next" list together.
