---
name: vary
description: Try variations of anything made from options with journey-explorer - versions of a video or ad drawn by code, page layouts, prompts, settings, devices. Use when the user wants all permutations or combinations, a small set that covers every pair, the versions nearest to a brief, the best-scoring version, or fresh creative ideas by verbalized sampling, and wants to know which ones fail and why.
---

# Vary

```
journey-explorer vary variations.yaml --pick pairs
```

1. Write the file: `options` (one value each), `orders` (every order), `subsets` (every selection), `never` (what makes no sense), `target` and `weights` (the brief), `run` (`check: module:function` or `command: any program {file}`). See `examples/toyshop/ad.yaml` and `docs/guide.md`.
2. Look before you try: `--pick pairs --list`.
3. Pick by the question:

| Question | `--pick` |
|---|---|
| Does any combination fail? Few enough to try all | `all` |
| Does any combination fail? Too many or too slow | `pairs`, then `--strength 3` |
| What is close to the brief? | `nearest` |
| Which one scores best? | `best` |
| Show me very different ones | `spread` |
| Just a sample | `random` |

4. Read the result. A `suspect` is a guess. Add `--confirm` to turn it into a `cause` or drop it, or run the `--pick all --only ...` line the output gives you.
5. Slow tries: `--jobs 4` for programs that leave the machine idle, `--resume` after an interruption, `run: {uses: [...]}` so that old results are not reused after a change.
6. Exit code 1 means at least one variation failed. Every try is in `variations.jsonl`.

## Creative ideas (verbalized sampling)

1. Add `ideas: {headline: {ask: "...", keep: 5, max_probability: 0.1}}`.
2. `journey-explorer ideas variations.yaml --count 20` prints the request. Answer it yourself or give it to another model. Give honest probabilities; do not invent low ones to pass the limit.
3. Save the JSON and run `vary` with `--ideas answers.json`.

For more variety ask in two steps: `ideas --angles`, then `ideas --angles angles.json --count 8`. For another round, `ideas --after variations.jsonl` names what is taken and what failed; give all answer files with several `--ideas`.

## Rules

- Judge the plan before the render. A check that reads the plan costs milliseconds; a render costs minutes.
- Report the count as it is: exist, tried, passed, failed, not tried. Only `--pick all` without `--limit` proves something about all combinations.
- A score is only as good as the function behind it. Say what it measures, and let a person choose among the best few.
