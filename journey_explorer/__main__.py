"""Command line: journey-explorer <command> world.yaml [options]."""

from __future__ import annotations

import argparse
import ast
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
	parser.add_argument("--log", help="journey log (default journeys.jsonl; vary: variations.jsonl). Logs of single parts, as in journeys.random.jsonl, are read together")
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
	parser.add_argument("--resume", action="store_true", help="vary: take over what passed in the last run, try the rest; run: go on with a run that was cut off or stopped")
	parser.add_argument("--part", action="append", choices=coverage.PARTS, help="run: play only this part, with a log of its own; may be given again")
	parser.add_argument("--minutes", type=float, help="run: stop between two stories after so many minutes; such a run is not green")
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
		for stuck, count, state, path in tree.dead_ends(walked):
			where = f"{count} situations" if count > 1 else state
			print(f"dead end: {stuck} in {where}\n  shortest path: {' -> '.join(path) or '(start)'}")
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
		return _run(args, world, seed, planned, command)

	if args.command == "check-log":
		return _check_log(args, world)

	if args.command == "break":
		return _break(args, world, seed, command if world.run.get("command") else None)

	if args.command == "keep":
		if not _logs(args.log):
			print(f"no log at {args.log}; run first")
			return 1
		path = args.out or world.run.get("kept_path") or str(Path(test_path).with_name("test_kept.py"))
		names, notes = keep.keep(world, _logs(args.log), path)
		print("\n".join([*(f"kept {name} in {path}" for name in names), *notes]) or "the last run found nothing to keep")
		return 0

	paths = _logs(args.log)
	steps, skipped = coverage.read_log(paths, world) if paths else ([], [f"no log at {args.log}"])
	if len(paths) > 1:
		print("read together: " + ", ".join(path.name for path in paths))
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
		coverage.log_mismatches(paths[0], world, number, found)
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
	ended = coverage.how_it_ended(paths, world)
	if args.command == "coverage":
		for text in ended:
			print(f"{text}. What follows is not the whole run; --resume goes on.")
		print(coverage.to_markdown(world, cov, walked))
		missing = coverage.parts_left(paths, world)
		if missing:
			print("Parts not played: " + ", ".join(missing))
		return 0

	failures, mismatches = coverage.read_findings(paths, world), coverage.read_mismatches(paths, world)
	print(next_items.to_markdown(next_items.rank(world, walked, cov, failures, mismatches)))
	for text in ended:
		print(f"{text}. This list is not from a whole run; `run --resume` goes on.")
	return 0


def _part_log(log, parts: list[str]) -> Path:
	"""journeys.jsonl holds a whole run, journeys.random.jsonl only that part."""
	path = Path(log)
	return path.with_name(f"{path.stem}.{'+'.join(part for part in coverage.PARTS if part in parts)}{path.suffix}") if parts else path


def _logs(log) -> list[Path]:
	"""The logs of single parts if there are any, because a whole run removes them; else the log itself."""
	path = Path(log)
	parts = [
		each for each in sorted(path.parent.glob(f"{path.stem}.*{path.suffix}"))
		if set(each.name[len(path.stem) + 1 : len(each.name) - len(path.suffix)].split("+")) <= set(coverage.PARTS)
	]
	return parts or ([path] if path.exists() else [])


def _run(args, world, seed: int, planned: str, command: list[str]) -> int:
	parts = args.part or [part.strip() for part in (os.environ.get("JOURNEY_PART") or "").split(",") if part.strip()]
	log, before = _part_log(args.log, parts), _logs(args.log)
	runs = coverage.records(log, "run", world) if args.resume and log.exists() else []
	if args.resume:
		begun = [run for run in runs if run["run"] == "begin"]
		if not begun:
			print(f"nothing to go on with: {log} holds no run of this version")
			return 1
		if not coverage.how_it_ended(log, world):
			print("nothing to go on with: the last run was played to its end")
			_tell_run(args, world, log)
			return 1 if runs[-1]["red"] else 0
		seed = begun[-1]["seed"]
	times = coverage.times(coverage.read_log(before, world)[0], before, world) if before else {}
	if not args.resume:
		for old in [log] if parts else [log, *before]:
			old.unlink(missing_ok=True)
	wanted = {
		"JOURNEY_LOG": str(log.resolve()), "JOURNEY_SEED": str(seed), "JOURNEY_PLANNED": planned, "JOURNEY_PART": ",".join(parts),
		"JOURNEY_RESUME": "1" if args.resume else "", "JOURNEY_TIMES": json.dumps(times),
	}
	if args.minutes is not None:
		wanted["JOURNEY_MINUTES"] = str(args.minutes)
	try:
		code = subprocess.run(command, env={**os.environ, **wanted}).returncode
	except KeyboardInterrupt:
		code = 130
	print(f"seed {seed} (repeat with --seed {seed})")
	if not log.exists():
		print(f"no log at {log}: no step was played")
		return code
	hung = coverage.unfinished(log, world)
	if hung:
		text = f"{hung['begin']} was not done after {world.step_limit} seconds\nstory: " + " -> ".join(hung["trail"])
		coverage.log_finding(log, world, hung["story"], text)
		print(f"{text}\nthe step could not be interrupted here, so the run ended with it")
	_tell_run(args, world, log)
	ended = coverage.how_it_ended(log, world)
	for text in ended:
		print(f"{text}. This run is not complete; --resume goes on.")
	return code or (1 if ended else 0)


def _tell_run(args, world, log) -> None:
	walked = tree.walk(world, args.depth, max_states=args.max_states)
	cov = coverage.report(world, coverage.read_log(log, world)[0], walked)
	print("\n".join([coverage.summary(cov, walked), *coverage.not_tested(cov), *coverage.slow_steps(cov)]))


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
	if _logs(args.log):
		played = coverage.report(world, coverage.read_log(_logs(args.log), world)[0], walked).reached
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


def _rules_in_text(name: str) -> set[str] | None:
	"""The ids that rules() of this class returns, when they simply stand there. Nothing is imported."""
	module, _, cls = name.partition(":")
	for root in ["", *sys.path]:
		for file in (Path(root, *module.split(".")).with_suffix(".py"), Path(root, *module.split("."), "__init__.py")):
			if not file.is_file():
				continue
			try:
				classes = [node for node in ast.walk(ast.parse(file.read_text(encoding="utf-8"))) if isinstance(node, ast.ClassDef)]
				body = next(node.body for node in classes if node.name == cls)
				rules = next(node for node in body if isinstance(node, ast.FunctionDef) and node.name == "rules")
				answer = next(node.value for node in ast.walk(rules) if isinstance(node, ast.Return))
				return {str(rule) for rule in ast.literal_eval(answer)}
			except (SyntaxError, StopIteration, ValueError, TypeError):
				return None
	return None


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
		cause, listed = f"cannot load {name} ({type(error).__name__}: {error})", _rules_in_text(name)
		if listed is None:
			return [], [f"rules not verified: {cause}"]
		return [], [f"{cause}, so its rules were read from its text", *(f"nobody checks rule {rule}" for rule in left if rule not in listed)]
	errors, notes = [], []
	if world.carry > 1 and not getattr(adapter, "next_journey", None):
		errors.append(f"carry: {world.carry} needs an adapter with next_journey()")
	if world.together and not getattr(adapter, "session", None):
		notes.append("together: both people share one session; give the adapter a session(actor) that opens one for each, see the guide")
	if world.views and not getattr(adapter, "look", None):
		notes.append("views are listed, but the adapter has no look()")
	if left and checked is None:
		notes.append("rules not verified: the adapter has no rules() that lists what it checks")
	elif left:
		notes += [f"nobody checks rule {rule}" for rule in left if rule not in checked]
	return errors, notes


if __name__ == "__main__":
	sys.exit(main())
