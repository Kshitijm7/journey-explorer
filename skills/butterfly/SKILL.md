---
name: butterfly
description: Butterfly-effect checks with journey-explorer. Use when the user asks whether one early choice changes the outcome correctly, wants to flip a decision in a recorded journey and compare, or asks for butterfly effects.
---

# Butterfly checks

```
journey-explorer butterfly world.yaml --log journeys.jsonl [--story N]
```

Takes one recorded story (default: the longest), replays it as recorded, then once per other choice at each step (step 2 pays `part` instead of `full`). After every step it compares the real state with the model's path. A step the model does not allow is expected to be refused.

Output per mismatch: which step was flipped, where the paths split, model vs real. No output lines means every single flip ended where the model says.

The replay runs through the generated test's `test_replay`, so the adapter resets the system between replays.
