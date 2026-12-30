---
name: tree
description: Show the tree of every choice in a journey-explorer world model. Use when the user asks how many paths or stories exist, which states can never be reached, where a journey gets stuck, or wants a diagram of the flow.
---

# Tree of choices

```
journey-explorer tree world.yaml
journey-explorer tree world.yaml --out tree.mmd    # Mermaid diagram
journey-explorer tree world.yaml --out tree.json
```

Read the output:

- **paths**: distinct journeys of up to `--depth` steps (default 8). The depth limits nothing else.
- **branches**: every (entity, from-state, event, choice). Coverage counts against this list.
- **unreachable**: a state no event leads to. Either the model is missing an event or the state is dead in the product.
- **dead ends**: a reachable state where a record is not finished and nothing can move it, even if other records still move. The stuck record is named. Ask the owner who clears it.
- **unused events**: an event whose `from` state is never reached.
- **not checked**: the walk stopped at `--max-states` (default 100,000 situations) before it got here. It says nothing about whether the state can be reached; raise the limit.
- **model breaks**: a rule with `when` plus `forbid` that some reachable state breaks, with the shortest path to it. Every reachable state is checked, not a random sample. Either a guard is missing from the model or the rule is wrong; ask the owner which.

Report each finding to the user as a question for the owner, not a fix.
