"""Command line: journey-explorer <command> world.yaml [options]."""

from __future__ import annotations

import argparse
import importlib
import json
import os
import random
import shlex
import subprocess
import sys
import tempfile
from pathlib import Path

from . import butterfly, codegen, coverage, doubt, keep, logs, next as next_items, simulate, tree, variations, vary
from .model import load, problems, warnings


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(prog="journey-explorer", description="Explore every user journey through your system.")
	parser.add_argument("command", choices=["check", "tree", "simulate", "generate", "run", "coverage", "butterfly", "next", "keep", "break", "check-log", "draft", "vary", "ideas"])
	parser.add_argument("world", help="path to world.yaml (vary, ideas: the file with the options; draft: the file with real events)")
	parser.add_argument("events", nargs="?", help="check-log: the file with real events (CSV or JSON lines)")
	parser.add_argument("--columns", help="check-log, draft: other column names, as in case=order_id,event=step")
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
	parser.add_argument("--ideas", action="append", default=[], help="vary: JSON file with a language model's answers; give it again for more files")
	parser.add_argument("--jobs", type=int, default=1, help="vary, break: how many to run at the same time (default 1)")
	parser.add_argument("--resume", action="store_true", help="vary: take over what passed in the last run, try the rest")
	parser.add_argument("--confirm", type=int, nargs="?", const=20, metavar="N", help="vary: settle what causes the failures with up to N more tries (default 20)")
	parser.add_argument("--angles", nargs="?", const="", metavar="FILE", help="ideas: ask for angles first; with the answer as FILE, ask for one idea per angle")
	parser.add_argument("--after", metavar="LOG", help="ideas: tell the model what is taken and what failed in this log of vary")
	parser.add_argument("--list", action="store_true", help="vary: show the plan and try nothing")
	parser.add_argument("--count", type=int, default=10, help="ideas: how many answers to ask for")
	parser.add_argument("--seed", type=int, help="run, simulate: repeat the random stories of an earlier run")
	parser.add_argument("--planned", choices=["on", "off"], help="run, simulate: walk to every branch before the random stories (default on)")
	args = parser.parse_args(argv)
	planned = args.planned or os.environ.get("JOURNEY_PLANNED") or "on"
	seed = random.randrange(1_000_000) if args.seed is None else args.seed

	if args.command in ("vary", "ideas"):
		try:
			return vary.ideas(args, seed) if args.command == "ideas" else vary.vary(args, seed)
		except variations.Mistakes as mistakes:
			print("\n".join(mistakes.args[0]))
			return 1

	if args.command == "draft":
		return _draft(args)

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
		hung = coverage.unfinished(args.log, world) if Path(args.log).exists() else None
		if hung:
			text = f"{hung['begin']} was not done after {world.step_limit} seconds\nstory: " + " -> ".join(hung["trail"])
			coverage.log_finding(args.log, world, hung["story"], text)
			print(f"{text}\nthe step could not be interrupted here, so the run ended with it")
		if Path(args.log).exists():
			walked = tree.walk(world, args.depth, max_states=args.max_states)
			print(coverage.summary(coverage.report(world, coverage.read_log(args.log, world)[0], walked), walked))
		else:
			print(f"no log at {args.log}: no step was played")
		return done.returncode

	if args.command == "check-log":
		return _check_log(args, world)

	if args.command == "break":
		return _break(args, world, seed, command if world.run.get("command") else None)

	if args.command == "keep":
		if not Path(args.log).exists():
			print(f"no log at {args.log}; run first")
			return 1
		path = args.out or world.run.get("kept_path") or str(Path(test_path).with_name("test_kept.py"))
		names, notes = keep.keep(world, args.log, path)
		print("\n".join([*(f"kept {name} in {path}" for name in names), *notes]) or "the last run found nothing to keep")
		return 0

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


def _columns(args) -> dict[str, str]:
	return dict(item.split("=", 1) for item in args.columns.split(",") if "=" in item) if args.columns else {}


def _draft(args) -> int:
	try:
		text = logs.draft(logs.read(args.world, _columns(args)))
	except (OSError, ValueError) as error:
		print(f"cannot read {args.world}: {error}")
		return 1
	if not args.out:
		print(text)
	elif Path(args.out).exists():
		print(f"{args.out} is there already; choose another --out")
		return 1
	else:
		Path(args.out).write_text(text, encoding="utf-8")
		print(f"wrote {args.out}; it shows what was seen, not what is allowed")
	return 0


def _check_log(args, world) -> int:
	if not args.events:
		print("give the file with real events: journey-explorer check-log world.yaml events.csv")
		return 1
	try:
		found = logs.compare(world, logs.read(args.events, _columns(args)))
	except (OSError, ValueError) as error:
		print(f"cannot read {args.events}: {error}")
		return 1
	walked, played = tree.walk(world, args.depth, max_states=args.max_states), None
	if Path(args.log).exists():
		played = coverage.report(world, coverage.read_log(args.log, world)[0], walked).reached
	print(logs.to_text(world, found, walked.edges, played))
	return 1 if found.mismatches else 0


def _break(args, world, seed, command) -> int:
	with tempfile.TemporaryDirectory() as folder:
		try:
			results = doubt.plant(world, folder, seed, max(args.jobs, 1), command=command, examples=args.examples or 10)
		except doubt.AlreadyRed as red:
			print(red)
			return 1
	print(doubt.to_text(world, results))
	return 0 if all(result.noticed or result.stopped for result in results) else 1


def _ask_adapter(world) -> tuple[list[str], list[str]]:
	"""Errors and warnings that only show when the adapter is there: rules nobody checks, parts it lacks."""
	left = [rule.id for rule in world.rules if not (rule.when and rule.forbid)]
	name = world.run.get("adapter")
	if not (left or world.views or world.together or world.carry > 1):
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
	if world.together:
		notes.append("together: act() is called from two threads at once; give each actor their own session")
	if world.views and not getattr(adapter, "look", None):
		notes.append("views are listed, but the adapter has no look()")
	if left and checked is None:
		notes.append("rules not verified: the adapter has no rules() that lists what it checks")
	elif left:
		notes += [f"nobody checks rule {rule}" for rule in left if rule not in checked]
	return errors, notes


if __name__ == "__main__":
	sys.exit(main())
