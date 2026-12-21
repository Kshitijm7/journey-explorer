"""Command line: journey-explorer <command> world.yaml [options]."""

from __future__ import annotations

import argparse
import json
import os
import shlex
import subprocess
import sys
from pathlib import Path

from . import butterfly, codegen, coverage, next as next_items, simulate, tree
from .model import load, problems


def main(argv: list[str] | None = None) -> int:
	parser = argparse.ArgumentParser(prog="journey-explorer", description="Explore every user journey through your system.")
	parser.add_argument("command", choices=["check", "tree", "simulate", "generate", "run", "coverage", "butterfly", "next"])
	parser.add_argument("world", help="path to world.yaml")
	parser.add_argument("--depth", type=int, default=8, help="tree depth (default 8)")
	parser.add_argument("--out", help="output file (generate: test file; tree: .json or .mmd)")
	parser.add_argument("--log", default="journeys.jsonl", help="journey log written by the generated test")
	parser.add_argument("--mode", default="guard", choices=["guard", "explore"])
	parser.add_argument("--examples", type=int, default=50, help="stories per run")
	parser.add_argument("--steps", type=int, default=12, help="steps per story")
	parser.add_argument("--story", type=int, help="butterfly: which story in the log (default: the longest)")
	args = parser.parse_args(argv)

	world = load(args.world)
	walked = tree.walk(world, args.depth)
	test_path = args.out or world.run.get("test_path") or "test_journeys.py"
	command = shlex.split(world.run["command"]) if world.run.get("command") else [sys.executable, "-m", "pytest", "-q", test_path]

	if args.command == "check":
		found = problems(world)
		print("\n".join(found) if found else "model is consistent")
		return 1 if found else 0

	if args.command == "tree":
		if args.out and args.out.endswith(".json"):
			Path(args.out).write_text(json.dumps(tree.to_json(walked), indent=2), encoding="utf-8")
		elif args.out:
			Path(args.out).write_text(tree.to_mermaid(world, walked), encoding="utf-8")
		data = tree.to_json(walked)
		print(f"paths up to depth {args.depth}: {data['paths']}")
		print(f"branches: {len(data['edges'])}")
		for state, path in zip(walked.dead_ends, walked.dead_end_paths):
			print(f"dead end: {state}\n  shortest path: {' -> '.join(path)}")
		for label in ("unreachable", "unused_events"):
			if data[label]:
				print(f"{label.replace('_', ' ')}: {data[label]}")
		for rule, path in walked.broken.items():
			print(f"model breaks {rule}\n  shortest path: {' -> '.join(path)}")
		return 1 if walked.broken else 0

	if args.command == "simulate":
		result = simulate.run(world, steps=args.steps)
		if result.failure is None:
			print(f"model rules hold; {len(result.edges)} branches visited")
			return 0
		print(f"model breaks its own rule: {result.message}")
		print("shortest story: " + " -> ".join(f"{e}{c or ''}" for e, c in result.failure))
		return 1

	if args.command == "generate":
		path = codegen.generate(world, test_path, mode=args.mode, max_examples=args.examples, steps=args.steps)
		print(f"wrote {path}")
		return 0

	if args.command == "run":
		Path(args.log).unlink(missing_ok=True)
		done = subprocess.run(command, env={**os.environ, "JOURNEY_LOG": str(Path(args.log).resolve())})
		return done.returncode

	steps, warnings = coverage.read_log(args.log, world) if Path(args.log).exists() else ([], [f"no log at {args.log}"])
	for warning in warnings:
		print(f"warning: {warning}")
	cov = coverage.report(world, steps, walked)

	if args.command == "coverage":
		print(coverage.to_markdown(world, cov, walked))
		return 0

	if args.command == "butterfly":
		if not steps:
			print("no stories in the log; run first")
			return 1
		number = args.story or max({s.story for s in steps}, key=lambda n: len(butterfly.story_of(steps, n)))
		found = butterfly.check(world, butterfly.story_of(steps, number), command)
		print("\n".join(found) if found else f"story {number}: every single flip ends where the model says")
		return 1 if found else 0

	print(next_items.to_markdown(next_items.rank(world, walked, cov)))
	return 0


if __name__ == "__main__":
	sys.exit(main())
