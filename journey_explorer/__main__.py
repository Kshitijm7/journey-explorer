"""Command line: journey-explorer <command> world.yaml [options]."""

from __future__ import annotations

import argparse
import importlib
import itertools
import json
import os
import random
import shlex
import subprocess
import sys
from pathlib import Path

import yaml

from . import butterfly, codegen, coverage, next as next_items, simulate, tree, variations
from .model import load, problems, warnings


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(prog="journey-explorer", description="Explore every user journey through your system.")
	parser.add_argument("command", choices=["check", "tree", "simulate", "generate", "run", "coverage", "butterfly", "next", "vary", "ideas"])
	parser.add_argument("world", help="path to world.yaml (vary, ideas: the file with the options)")
	parser.add_argument("--depth", type=int, default=8, help="tree: count paths up to this many steps (default 8)")
	parser.add_argument("--max-states", type=int, default=tree.MAX_STATES, help="stop walking the model after this many situations")
	parser.add_argument("--out", help="output file (generate: test file; tree: .json or .mmd)")
	parser.add_argument("--log", help="journey log (default journeys.jsonl; vary: variations.jsonl)")
	parser.add_argument("--mode", default="guard", choices=["guard", "explore"])
	parser.add_argument("--examples", type=int, help="stories per run (default: generate 50, simulate 200)")
	parser.add_argument("--steps", type=int, default=12, help="steps per story")
	parser.add_argument("--story", type=int, help="butterfly: which story in the log (default: the longest)")
	parser.add_argument("--limit", type=int, help="butterfly: how many flips to replay; vary: how many variations to try (default 20)")
	parser.add_argument("--pick", choices=["all", "pairs", "nearest", "random", "spread", "best"], default="pairs", help="vary: which variations (default pairs)")
	parser.add_argument("--strength", type=int, default=2, help="vary --pick pairs: 2 for every pair of values, 3 for every triple")
	parser.add_argument("--only", action="append", default=[], metavar="OPTION=VALUE[,VALUE]", help="vary: narrow an option")
	parser.add_argument("--ideas", help="vary: JSON file with a language model's answers")
	parser.add_argument("--list", action="store_true", help="vary: show the plan and try nothing")
	parser.add_argument("--count", type=int, default=10, help="ideas: how many answers to ask for")
	parser.add_argument("--seed", type=int, help="run, simulate: repeat the random stories of an earlier run")
	parser.add_argument("--planned", choices=["on", "off"], help="run, simulate: walk to every branch before the random stories (default on)")
	args = parser.parse_args(argv)
	planned = args.planned or os.environ.get("JOURNEY_PLANNED") or "on"
	seed = random.randrange(1_000_000) if args.seed is None else args.seed

	if args.command in ("vary", "ideas"):
		try:
			return _ideas(args) if args.command == "ideas" else _vary(args, seed)
		except variations.Mistakes as mistakes:
			print("\n".join(mistakes.args[0]))
			return 1

	args.log = args.log or "journeys.jsonl"
	args.limit = 20 if args.limit is None else args.limit
	world = load(args.world)
	test_path = args.out or world.run.get("test_path") or "test_journeys.py"
	command = shlex.split(world.run["command"]) if world.run.get("command") else [sys.executable, "-m", "pytest", "-q", test_path]

	found = problems(world)
	if found:
		print("\n".join(found))
		return 1
	if args.command == "check":
		errors, notes = _ask_adapter(world)
		print("\n".join(errors) or "model is consistent")
		for text in [*warnings(world), *notes]:
			print(f"warning: {text}")
		return 1 if errors else 0

	if args.command == "tree":
		walked = tree.walk(world, args.depth, max_states=args.max_states)
		if args.out and args.out.endswith(".json"):
			Path(args.out).write_text(json.dumps(tree.to_json(walked), indent=2), encoding="utf-8")
		elif args.out:
			Path(args.out).write_text(tree.to_mermaid(world, walked), encoding="utf-8")
		data = tree.to_json(walked)
		print(f"paths up to depth {args.depth}: {data['paths']}")
		print(f"branches: {len(data['edges'])}")
		for state, stuck, path in zip(walked.dead_ends, walked.stuck, walked.dead_end_paths):
			print(f"dead end: {', '.join(stuck)} in {state}\n  shortest path: {' -> '.join(path) or '(start)'}")
		if not walked.complete:
			print(f"stopped after {walked.situations} situations; raise --max-states to go on")
		for label in ("unreachable", "unused_events", "not_checked", "events_not_checked"):
			if data[label]:
				print(f"{label.replace('_', ' ')}: {data[label]}")
		for rule, path in walked.broken.items():
			print(f"model breaks {rule}\n  shortest path: {' -> '.join(path) or '(start)'}")
		return 1 if walked.broken else 0

	if args.command == "simulate":
		walked = tree.walk(world, args.depth, max_states=args.max_states)
		examples = 200 if args.examples is None else args.examples
		result = simulate.run(world, max_examples=examples, steps=args.steps, seed=seed, planned=planned != "off")
		print(f"seed {seed} (repeat with --seed {seed})")
		if result.failure is not None:
			print(f"model breaks its own rule: {result.message}")
			print("shortest story: " + (" -> ".join(f"{e}{c or ''}" for e, c in result.failure) or "(start)"))
			return 1
		print(f"model rules hold; {len(result.edges)} of {len(walked.edges)} branches played. Stories that reached each:")
		for edge in sorted(walked.edges, key=lambda edge: (result.reached.get(edge, 0), edge)):
			print(f"{result.reached.get(edge, 0):6} {edge}")
		if result.unmet:
			print("must happen but never did: " + ", ".join(result.unmet))
		return 1 if result.unmet else 0

	if args.command == "generate":
		examples = 50 if args.examples is None else args.examples
		path = codegen.generate(world, test_path, mode=args.mode, max_examples=examples, steps=args.steps)
		print(f"wrote {path}")
		return 0

	if args.command == "run":
		Path(args.log).unlink(missing_ok=True)
		wanted = {"JOURNEY_LOG": str(Path(args.log).resolve()), "JOURNEY_SEED": str(seed), "JOURNEY_PLANNED": planned}
		done = subprocess.run(command, env={**os.environ, **wanted})
		print(f"seed {seed} (repeat with --seed {seed})")
		if Path(args.log).exists():
			walked = tree.walk(world, args.depth, max_states=args.max_states)
			print(coverage.summary(coverage.report(world, coverage.read_log(args.log, world)[0], walked), walked))
		else:
			print(f"no log at {args.log}: no step was played")
		return done.returncode

	steps, skipped = coverage.read_log(args.log, world) if Path(args.log).exists() else ([], [f"no log at {args.log}"])
	for warning in skipped:
		print(f"warning: {warning}")
	if args.command == "butterfly":
		if not steps:
			print("no stories in the log; run first")
			return 1
		number = args.story
		if number is None:
			number = max({s.story for s in steps}, key=lambda n: len(butterfly.story_of(steps, n)))
		story = butterfly.story_of(steps, number)
		if not story:
			print(f"no story {number} in the log")
			return 1
		found = butterfly.check(world, story, command, limit=args.limit)
		coverage.log_mismatches(args.log, world, number, found)
		total = len(butterfly.flips(world, story))
		left = max(total - args.limit, 0)
		if found:
			print("\n".join(found))
		elif left:
			print(f"story {number}: every flip replayed ends where the model says")
		else:
			print(f"story {number}: every single flip ends where the model says")
		if left:
			print(f"{left} of {total} flips not checked; use --limit {total} to replay them all")
		return 1 if found else 0

	walked = tree.walk(world, args.depth, max_states=args.max_states)
	cov = coverage.report(world, steps, walked)
	if args.command == "coverage":
		print(coverage.to_markdown(world, cov, walked))
		return 0

	failures, mismatches = [], []
	if Path(args.log).exists():
		failures, mismatches = coverage.read_findings(args.log, world), coverage.read_mismatches(args.log, world)
	print(next_items.to_markdown(next_items.rank(world, walked, cov, failures, mismatches)))
	return 0


def _ask_adapter(world) -> tuple[list[str], list[str]]:
	"""Errors and warnings that only show when the adapter is there: rules nobody checks, parts it lacks."""
	left = [rule.id for rule in world.rules if not (rule.when and rule.forbid)]
	name = world.run.get("adapter")
	if not (left or world.views or world.carry > 1):
		return [], []
	if not name:
		return [], ["rules not verified: run.adapter is not set"]
	try:
		with variations.current_folder():
			module, _, cls = name.partition(":")
			adapter = getattr(importlib.import_module(module), cls)()
			rules = getattr(adapter, "rules", None)
			checked = {str(rule) for rule in rules()} if rules else None
	except Exception as error:
		return [], [f"rules not verified: cannot load {name} ({type(error).__name__}: {error})"]
	errors, notes = [], []
	if world.carry > 1 and not getattr(adapter, "next_journey", None):
		errors.append(f"carry: {world.carry} needs an adapter with next_journey()")
	if world.views and not getattr(adapter, "look", None):
		notes.append("views are listed, but the adapter has no look()")
	if left and checked is None:
		notes.append("rules not verified: the adapter has no rules() that lists what it checks")
	elif left:
		notes += [f"nobody checks rule {rule}" for rule in left if rule not in checked]
	return errors, notes


def _ideas(args) -> int:
	wanted = yaml.safe_load(Path(args.world).read_text(encoding="utf-8")) or {}
	if not wanted.get("ideas"):
		print(f"{args.world} has no ideas part")
		return 1
	print(variations.ask_for_ideas(wanted, args.count))
	return 0


def _vary(args, seed: int) -> int:
	if args.limit is not None and args.limit < 0:
		raise variations.Mistakes(["--limit must be 0 or more"])
	if args.strength < 1:
		raise variations.Mistakes(["--strength must be 1 or more"])
	answers = None
	if args.ideas:
		try:
			answers = json.loads(Path(args.ideas).read_text(encoding="utf-8"))
		except (OSError, json.JSONDecodeError) as error:
			raise variations.Mistakes([f"cannot read {args.ideas}: {error}"]) from error
	space = variations.load(args.world, answers, seed)
	if args.only:
		space = space.only(_narrowed(space, args.only))
	limit, exist, ruled_out, impossible = args.limit, space.total(), 0, []
	if exist <= variations.MOST_VALUES:
		ruled_out = exist - sum(1 for _ in variations.everything(space))
	if args.pick == "all" and limit is None and exist > variations.UNASKED:
		print(f"{exist:,} combinations are too many to try without asking; add --limit, narrow with --only, or --pick another way")
		return 1
	count = 20 if limit is None else limit
	if args.pick == "all":
		plan = itertools.islice(variations.everything(space), limit)
	elif args.pick == "pairs":
		plan, impossible = variations.pairs(space, args.strength, seed)
		plan = plan[:limit]
	elif args.pick == "nearest":
		if not space.target:
			raise variations.Mistakes(["--pick nearest needs a target in the file"])
		plan = itertools.islice(variations.nearest(space), count)
	elif args.pick in ("random", "spread"):
		plan = (variations.at_random if args.pick == "random" else variations.spread)(space, count, seed)
	else:
		plan = []  # decided while trying

	with variations.current_folder():
		attempt = None if args.list else variations.attempt_with(space)
		if attempt is None:
			if args.pick == "best":
				raise variations.Mistakes(["--pick best follows a score, so it needs run.check or run.command and no --list"])
			plan = list(plan)
			for choice in plan:
				print(f"{variations.id_of(choice)}  {space.show(choice)}")
			print(f"{exist:,} combinations exist{_ruled_out(ruled_out)}, {len(plan)} listed ({args.pick}, seed {seed}), none tried.")
			_write_plan(args.out, plan)
			return 0

		shown, finished = 0, True
		with open(args.log or "variations.jsonl", "w", encoding="utf-8") as log:

			def tried(choice):
				nonlocal shown
				result = attempt(choice)
				line = {"id": variations.id_of(choice), "choice": choice, "problems": result.problems, "score": result.score}
				log.write(json.dumps(line) + "\n")
				log.flush()
				if result.problems:
					shown += 1
					if shown <= 10:
						print(f"failed {line['id']}  {space.show(choice)}\n    " + "\n    ".join(result.problems))
				return result

			if args.pick == "best":
				results, finished = variations.climb(space, tried, count, seed)
			else:
				results = [tried(choice) for choice in plan]
	_write_plan(args.out, [result.choice for result in results])
	_tell(space, args, seed, results, exist, ruled_out, impossible, finished)
	return 1 if any(result.problems for result in results) else 0


def _tell(space, args, seed, results, exist, ruled_out, impossible, finished) -> None:
	failed = [result for result in results if result.problems]
	if len(failed) > 10:
		print(f"... and {len(failed) - 10} more failures in {args.log or 'variations.jsonl'}")
	print(
		f"{exist:,} combinations exist{_ruled_out(ruled_out)}, {len(results)} tried: {len(results) - len(failed)} passed, "
		f"{len(failed)} failed, {exist - ruled_out - len(results):,} not tried."
	)
	print(f"picked by {args.pick}, seed {seed}")
	if args.pick == "pairs" and args.limit is None:
		print(f"every group of {args.strength} values met at least once" + (f"; `never` makes {len(impossible)} groups impossible" if impossible else ""))
	found = variations.suspects(results)
	if failed and len(failed) == len(results):
		print("everything failed, so the failures cannot be compared with a pass")
	for group, times in found[:5]:
		print(f"suspect: {space.show(group)}: in {times} of {len(failed)} failures and in no pass")
	if found and exist - ruled_out > len(results):
		print("a suspect is a guess until its combinations are tried: --pick all --only " + " --only ".join(
			shlex.quote(f"{name}={space.text(name, value)}") for name, value in found[0][0].items()
		))
	best = variations.best_of(results)
	if best:
		print(f"best: score {best.score} {variations.id_of(best.choice)}  {space.show(best.choice)}")
	if args.pick == "best":
		if not best:
			print("nothing passed with a score, so there is no best")
		elif finished:
			print("no single change makes it better; another --seed or target may find a better one elsewhere")
		else:
			print("stopped at the limit; raise --limit to go on")


def _ruled_out(count: int) -> str:
	return f" ({count:,} ruled out by never)" if count else ""


def _write_plan(path, plan: list[dict]) -> None:
	if path:
		text = json.dumps([{"id": variations.id_of(choice), "choice": choice} for choice in plan], indent=2)
		Path(path).write_text(text, encoding="utf-8")


def _narrowed(space, wanted: list[str]) -> dict[str, list]:
	"""--only size=s,m; a value that holds a comma itself is taken whole."""
	narrowed = {}
	for item in wanted:
		name, _, texts = item.partition("=")
		if name not in space.values:
			raise variations.Mistakes([f"--only: unknown option {name}"])
		by_text = {space.text(name, value): value for value in space.values[name]}
		for text in [texts] if texts in by_text else texts.split(","):
			if text not in by_text:
				raise variations.Mistakes([f"--only: {name} has no value {text}"])
			narrowed.setdefault(name, []).append(by_text[text])
	return narrowed


if __name__ == "__main__":
	sys.exit(main())
