---
name: next
description: Rank what to test or fix next with journey-explorer. Use after a run, or when the user asks what is left, what to focus on, or how complete the testing is.
---

# What next

```
journey-explorer next world.yaml --log journeys.jsonl
```

Order: 1 failures, 2 butterfly mismatches, 3 drift, 4 `sometimes` never met, 5 branches always refused (with reasons), not tested, switched off, not reached because of a fault, or never tried, 6 rules no path can break, 7 open owner questions (`differs`), 8 model problems (unreachable, dead ends, events never possible, a walk that was stopped early).

Work the top item. `fix` items go to the system, `test` items to the adapter or run budget, `ask` items to the owner through the question dialog, `model` items to `world.yaml`.
