"""The commands `vary` and `ideas`: read the arguments, try the variations, tell what came out."""

from __future__ import annotations

import itertools
import json
import os
import shlex
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import yaml

from . import variations as v


def ideas(args, seed: int) -> int:
	wanted = yaml.safe_load(Path(args.world).read_text(encoding="utf-8")) or {}
	if not wanted.get("ideas"):
		print(f"{args.world} has no ideas part")
		return 1
	taken = v.taken_ideas(wanted, _read(args.after, v.read_log)) if args.after else None
	if args.angles is None:
		print(v.ask_for_ideas(wanted, args.count, taken))
	elif not args.angles:
		print(v.ask_for_angles(wanted))
	else:
		print(v.ask_for_each_angle(wanted, _read(args.angles, _json), args.count, seed, taken))
	return 0


def vary(args, seed: int) -> int:
	for name, least in (("limit", 0), ("strength", 1), ("jobs", 1), ("confirm", 1)):
		if getattr(args, name) is not None and getattr(args, name) < least:
			raise v.Mistakes([f"--{name} must be {least} or more"])
	answers = {}
	for path in args.ideas:
		for name, listed in _read(path, _json).items():
			answers.setdefault(name, []).extend(listed)
	space = v.load(args.world, answers or None, seed)
	for note in space.notes:
		print(note)
	if args.only:
		space = space.only(_narrowed(space, args.only))
	limit, exist, ruled_out, impossible = args.limit, space.total(), 0, []
	if exist <= v.MOST_VALUES:
		ruled_out = exist - sum(1 for _ in v.everything(space))
	if args.pick == "all" and limit is None and exist > v.UNASKED:
		print(f"{exist:,} combinations are too many to try without asking; add --limit, narrow with --only, or --pick another way")
		return 1
	count = 20 if limit is None else limit
	if args.pick == "all":
		plan = itertools.islice(v.everything(space), limit)
	elif args.pick == "pairs":
		plan, impossible = v.pairs(space, args.strength, seed)
		plan = plan[:limit]
	elif args.pick == "nearest":
		if not space.target:
			raise v.Mistakes(["--pick nearest needs a target in the file"])
		plan = itertools.islice(v.nearest(space), count)
	elif args.pick in ("random", "spread"):
		plan = (v.at_random if args.pick == "random" else v.spread)(space, count, seed)
	else:
		plan = []  # decided while trying

	with v.current_folder():
		attempt = None if args.list else v.attempt_with(space)
		if attempt is None:
			if args.pick == "best":
				raise v.Mistakes(["--pick best follows a score, so it needs run.check or run.command and no --list"])
			plan = list(plan)
			for choice in plan:
				print(f"{v.id_of(choice)}  {space.show(choice)}")
			print(f"{exist:,} combinations exist{_ruled_out(ruled_out)}, {len(plan)} listed ({args.pick}, seed {seed}), none tried.")
			_tell_met(space, args, plan, impossible)
			_write_plan(args.out, plan)
			return 0

		causes, extra, finished = None, [], True
		with _Log(space, args.log or "variations.jsonl", args.resume, attempt) as log:
			if args.pick == "best":
				results, finished = v.climb(space, log.tried, count, seed)
			elif args.jobs > 1 and space.run.get("command"):
				pool = ThreadPoolExecutor(args.jobs)
				try:
					results = list(pool.map(log.tried, plan))
				finally:
					pool.shutdown(cancel_futures=True)  # after an interruption, start nothing new
			else:
				results = [log.tried(choice) for choice in plan]
			if args.confirm and any(r.problems for r in results) and exist - ruled_out > len(results):
				causes, extra = v.confirm(space, results, log.tried, args.confirm, seed)
	if args.jobs > 1 and (args.pick == "best" or not space.run.get("command")):
		print("--jobs is for commands with a plan known beforehand; these were tried one after another")
	_write_plan(args.out, [result.choice for result in [*results, *extra]])
	_tell(space, args, seed, log, results, extra, causes, exist, ruled_out, impossible, finished)
	return 1 if any(result.problems for result in results) else 0


class _Log:
	"""Tries variations and writes each result down at once, so an interruption loses nothing."""

	def __init__(self, space, path, resume, attempt):
		self.space, self.path, self.attempt, self.lock = space, Path(path), attempt, threading.Lock()
		self.key, self.known, self.taken_over, self.failures = v.fingerprint(space), {}, 0, 0
		if self.path.exists() and self.path.stat().st_size:
			if resume:
				for line in v.read_log(self.path):  # a later line of the same variation counts
					self.known[line["id"]] = line
			else:
				os.replace(self.path, f"{self.path}.old")
		self.resume = resume

	def __enter__(self):
		self.file = open(self.path, "a", encoding="utf-8")
		if self.resume:
			self.file.write("\n")  # the last line may have been cut off
		return self

	def __exit__(self, *_error):
		self.file.close()

	def tried(self, choice):
		name = v.id_of(choice)
		known = self.known.get(name)
		if known and not known["problems"] and known.get("key") == self.key:
			with self.lock:
				self.taken_over += 1
			return v.Result(choice, [], known.get("score"))
		result = self.attempt(choice)
		line = {"id": name, "choice": choice, "problems": result.problems, "score": result.score, "key": self.key}
		with self.lock:
			self.file.write(json.dumps(line) + "\n")
			self.file.flush()
			if result.problems:
				self.failures += 1
				if self.failures <= 10:
					print(f"failed {name}  {self.space.show(choice)}\n    " + "\n    ".join(result.problems))
		return result


def _tell(space, args, seed, log, results, extra, causes, exist, ruled_out, impossible, finished) -> None:
	every = [*results, *extra]
	failed = [result for result in every if result.problems]
	if len(failed) > 10:
		print(f"... and {len(failed) - 10} more failures in {log.path}")
	print(
		f"{exist:,} combinations exist{_ruled_out(ruled_out)}, {len(every)} tried: {len(every) - len(failed)} passed, "
		f"{len(failed)} failed, {exist - ruled_out - len(every):,} not tried."
	)
	print(f"picked by {args.pick}, seed {seed}")
	if args.resume:
		print(f"{log.taken_over} passes taken over from {log.path}")
		if log.taken_over and not space.run.get("uses"):
			print("the file has no run.uses, so changes in your program are not noticed")
	_tell_met(space, args, [result.choice for result in every], impossible)
	if failed and len(failed) == len(every):
		print("everything failed, so the failures cannot be compared with a pass")
	for cause, times in causes or []:
		print(f"cause: {space.show(cause)}: confirmed, explains {times} of {sum(1 for r in results if r.problems)} failures")
	found = v.suspects([result for result in every if not any(result.holds(cause) for cause, _ in causes or [])])
	if causes is not None and found:
		print(f"not settled after {len(extra)} extra tries; --confirm {2 * args.confirm} goes further")
	for group, times in found[:5]:
		print(f"suspect: {space.show(group)}: in {times} of {len(failed)} failures and in no pass")
	if found and exist - ruled_out > len(every):
		only = " --only ".join(shlex.quote(f"{name}={space.text(name, value)}") for name, value in found[0][0].items())
		print(f"a suspect is a guess: --confirm settles it with a few more tries, --pick all --only {only} tries every one")
	best = v.best_of(every)
	if best:
		print(f"best: score {best.score} {v.id_of(best.choice)}  {space.show(best.choice)}")
	if args.pick == "best":
		if not best:
			print("nothing passed with a score, so there is no best")
		elif finished:
			print(f"no single change makes it better, and {v.PATIENCE} jumps away from it led to nothing better")
		else:
			print("stopped at the limit; raise --limit to go on")


def _tell_met(space, args, choices, impossible) -> None:
	if args.pick == "pairs":
		held, total = v.met(space, choices, args.strength, len(impossible))
		print(f"groups of {args.strength} values met: {held} of {total}" + (f"; never makes {len(impossible)} more impossible" if impossible else ""))


def _ruled_out(count: int) -> str:
	return f" ({count:,} ruled out by never)" if count else ""


def _json(path):
	return json.loads(Path(path).read_text(encoding="utf-8"))


def _read(path, how):
	try:
		return how(path)
	except (OSError, json.JSONDecodeError) as error:
		raise v.Mistakes([f"cannot read {path}: {error}"]) from error


def _write_plan(path, plan: list[dict]) -> None:
	if path:
		text = json.dumps([{"id": v.id_of(choice), "choice": choice} for choice in plan], indent=2)
		Path(path).write_text(text, encoding="utf-8")


def _narrowed(space, wanted: list[str]) -> dict[str, list]:
	"""--only size=s,m; a value that holds a comma itself is taken whole."""
	narrowed = {}
	for item in wanted:
		name, _, texts = item.partition("=")
		if name not in space.values:
			raise v.Mistakes([f"--only: unknown option {name}"])
		by_text = {space.text(name, value): value for value in space.values[name]}
		for text in [texts] if texts in by_text else texts.split(","):
			if text not in by_text:
				raise v.Mistakes([f"--only: {name} has no value {text}"])
			narrowed.setdefault(name, []).append(by_text[text])
	return narrowed
