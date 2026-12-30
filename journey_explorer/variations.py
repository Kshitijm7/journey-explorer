"""Variations of anything with options: a video, a page, a prompt, a price list, a configuration.

A small file names the options; this module decides which combinations to try, tries them, and says what the failures
have in common. It knows nothing about what is being varied.
"""

from __future__ import annotations

import hashlib
import heapq
import importlib
import itertools
import json
import math
import os
import random
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .model import _plain, as_list

PARTS = {"options", "orders", "subsets", "ideas", "never", "target", "weights", "run"}
MOST_VALUES = 100_000  # of one option; also up to here every combination is counted one by one
MOST_TUPLES = 1_000_000
UNASKED = 10_000  # a brute force larger than this needs --limit


class Mistakes(ValueError):
	"""Everything wrong with the file, one plain sentence each."""


@dataclass
class Result:
	choice: dict
	problems: list[str]
	score: float | None = None


@dataclass
class Space:
	values: dict[str, list]
	kinds: dict[str, str]  # option, order or subset
	never: list[dict] = field(default_factory=list)
	target: dict = field(default_factory=dict)
	weights: dict[str, float] = field(default_factory=dict)
	run: dict = field(default_factory=dict)

	def total(self) -> int:
		return math.prod(len(values) for values in self.values.values())

	def allows(self, choice: dict) -> bool:
		"""False when a `never` line matches. A choice that is not complete yet is judged by what it has."""
		return not any(
			all(name in choice and _matches(self.kinds[name], want, choice[name]) for name, want in line.items()) for line in self.never
		)

	def only(self, wanted: dict[str, list]) -> Space:
		"""The same space with some options narrowed to the given values."""
		values = {name: [v for v in all_ if name not in wanted or v in wanted[name]] for name, all_ in self.values.items()}
		return Space(values, self.kinds, self.never, self.target, self.weights, self.run)

	def text(self, name: str, value) -> str:
		if self.kinds[name] == "order":
			return ">".join(map(str, value))
		if self.kinds[name] == "subset":
			return "+".join(map(str, value)) or "none"
		return str(value)

	def show(self, choice: dict) -> str:
		return ", ".join(f"{name}={self.text(name, value)}" for name, value in choice.items())

	def gap(self, name: str, one, two) -> float:
		"""How different two values of one option are, from 0 (the same) to 1."""
		if one == two:
			return 0.0
		if self.kinds[name] == "order":
			return _order_gap(one, two)
		if self.kinds[name] == "subset":
			return 1 - len(set(one) & set(two)) / len(set(one) | set(two))
		if all(_is_number(value) for value in [one, two, *self.values[name]]):
			reach = [one, two, *self.values[name]]
			return abs(one - two) / (max(reach) - min(reach))
		return 1.0

	def between(self, one: dict, two: dict) -> float:
		return sum(self.weights.get(name, 1) * self.gap(name, one[name], two[name]) for name in one if name in two)

	def distance(self, choice: dict) -> float:
		return self.between(self.target, choice)

	def completable(self, choice: dict) -> bool:
		"""Can this partial choice still become an allowed one?"""
		if not self.allows(choice):
			return False
		open_names = [name for name in dict.fromkeys(name for line in self.never for name in line) if name not in choice]
		if not open_names:
			return True
		return any(self.completable({**choice, open_names[0]: value}) for value in self.values[open_names[0]])


def id_of(choice: dict) -> str:
	return hashlib.sha256(json.dumps(choice, sort_keys=True).encode()).hexdigest()[:8]


# --- reading the file


def load(path, ideas=None, seed: int = 0) -> Space:
	return from_dict(yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}, ideas, seed)


def from_dict(d: dict, ideas: dict | None = None, seed: int = 0) -> Space:
	d = _plain(d)
	found = [f"unknown part: {name}" for name in d if name not in PARTS]
	found += [f"{part}: must be names with their values" for part in sorted(PARTS - {"never"}) if not isinstance(d.get(part) or {}, dict)]
	found += [f"ideas: {name} needs `ask`" for name, spec in _items(d, "ideas") if not (isinstance(spec, dict) and spec.get("ask"))]
	for part in ("orders", "subsets"):
		found += [f"{part}: {name} needs `of`, the list to choose from" for name, spec in _items(d, part) if isinstance(spec, dict) and not spec.get("of")]
	never = as_list(d.get("never") or []) if not isinstance(d.get("never"), dict) else [d["never"]]
	found += [f"never: each line must be names with their values, not {line!r}" for line in never if not isinstance(line, dict)]
	if found:
		raise Mistakes(found)
	values, kinds = {}, {}

	def add(name, kind, made):
		if name in values:
			found.append(f"{name} is listed twice")
		elif not made:
			found.append(f"{name} has no values")
		else:
			# 1 and true are different here, though Python calls them equal
			values[name], kinds[name] = list({json.dumps(value): value for value in made}.values()), kind

	asked = d.get("ideas") or {}
	for name, listed in (d.get("options") or {}).items():
		add(name, "option", as_list(listed))
	for name, spec in asked.items():
		made, wrong = _choose_ideas(name, spec, ideas, seed)
		if wrong:
			found.append(wrong)
		elif name in values:
			values[name] = [*values[name], *(text for text in made if text not in values[name])]
		else:
			add(name, "option", made)
	for name, spec in (d.get("orders") or {}).items():
		of, size = (spec["of"], spec.get("size")) if isinstance(spec, dict) else (as_list(spec), None)
		sizes = as_list(size) if size is not None else [len(of)]
		if sum(math.perm(len(of), n) for n in sizes) > MOST_VALUES:
			found.append(f"orders: {name} has more than {MOST_VALUES} orders; give a smaller size")
		else:
			add(name, "order", [list(order) for n in sizes for order in itertools.permutations(of, n)])
	for name, spec in (d.get("subsets") or {}).items():
		of, size = (spec["of"], spec.get("size")) if isinstance(spec, dict) else (as_list(spec), None)
		sizes = as_list(size) if size is not None else range(len(of) + 1)
		if sum(math.comb(len(of), n) for n in sizes) > MOST_VALUES:
			found.append(f"subsets: {name} has more than {MOST_VALUES} subsets; give a smaller size")
		else:
			add(name, "subset", [list(chosen) for n in sizes for chosen in itertools.combinations(of, n)])

	if not values and not found:
		found.append("nothing to vary: give options, orders, subsets or ideas")
	space = Space(values, kinds, never, d.get("target") or {}, d.get("weights") or {}, d.get("run") or {})
	if not found:
		found = _wrong_references(space)
	if found:
		raise Mistakes(found)
	return space


def _items(d: dict, part: str):
	return d[part].items() if isinstance(d.get(part), dict) else ()


def _wrong_references(space: Space) -> list[str]:
	found = []
	for part, lines in (("never", space.never), ("target", [space.target]), ("weights", [space.weights])):
		for line in lines:
			for name, want in line.items():
				if name not in space.values:
					found.append(f"{part}: unknown option {name}")
				elif part == "weights" and not (_is_number(want) and want >= 0):
					found.append(f"weights: {name} needs a number from 0, not {want!r}")
				elif part == "never":
					found += [f"never: {name} has no value {wrong}" for wrong in _unknown(space, name, want)]
				elif part == "target" and want not in space.values[name]:
					if not (space.kinds[name] == "option" and all(map(_is_number, [want, *space.values[name]]))):
						found.append(f"target: {name} has no value {want}")
	if space.run.get("check") and space.run.get("command"):
		found.append("run: give check or command, not both")
	return found


def _unknown(space: Space, name: str, want) -> list:
	kind = space.kinds[name]
	if kind == "option":
		return [value for value in as_list(want) if value not in space.values[name]]
	if isinstance(want, dict):
		items = {item for value in space.values[name] for item in value}
		keys = {"first", "last", "before", "has"} if kind == "order" else {"has"}
		return [key for key in want if key not in keys] or [item for part in want.values() for item in as_list(part) if item not in items]
	return [] if want in space.values[name] else [want]


def _matches(kind: str, want, value) -> bool:
	if kind == "option":
		return value in as_list(want)
	if not isinstance(want, dict):
		return value == want
	tests = {
		"has": lambda item: item in value,
		"first": lambda item: value[:1] == [item],
		"last": lambda item: value[-1:] == [item],
		"before": lambda pair: pair[0] in value and pair[1] in value and value.index(pair[0]) < value.index(pair[1]),
	}
	return all(tests[key](item) for key, item in want.items())


def _is_number(value) -> bool:
	return isinstance(value, (int, float)) and not isinstance(value, bool)


def _order_gap(one: list, two: list) -> float:
	"""Share of pairs that stand the other way round; for different things, share of places that differ."""
	if sorted(map(str, one)) == sorted(map(str, two)) and len(set(map(str, one))) == len(one) > 1:
		place = {str(item): n for n, item in enumerate(two)}
		pairs_ = list(itertools.combinations([place[str(item)] for item in one], 2))
		return sum(a > b for a, b in pairs_) / len(pairs_)
	longest = max(len(one), len(two))
	return sum(a != b for a, b in itertools.zip_longest(one, two)) / longest


# --- ideas: verbalized sampling


def ask_for_ideas(d: dict, count: int = 10) -> str:
	"""What to ask a language model: several answers, each with its probability, instead of one."""
	lines = [
		f"For each request below, give {count} different answers. With each answer, give the probability from 0 to 1",
		"that you would have given this answer if you had been asked for only one.",
		"Do not stop at the answers that come to mind first; look for ones you would rarely give.",
		"",
	]
	example = {}
	for name, spec in (d.get("ideas") or {}).items():
		most = spec.get("max_probability")
		lines.append(f"- {name}: {spec['ask']}" + (f" (only answers with a probability of at most {most})" if most else ""))
		example[name] = [{"text": "...", "probability": 0.05}]
	return "\n".join([*lines, "", "Answer with JSON only, in this form:", json.dumps(example, indent=2)])


def _choose_ideas(name: str, spec: dict, answers: dict | None, seed: int) -> tuple[list[str], str | None]:
	"""Draw `keep` answers, each as likely as the model said it is, without those that say the same."""
	if not answers or name not in answers:
		return [], f"ideas: {name} needs answers; `journey-explorer ideas` prints what to ask, --ideas reads the answers"
	most, pool = spec.get("max_probability") or 1, {}
	for answer in answers[name]:
		chance = answer.get("probability") if isinstance(answer, dict) else None
		if not (_is_number(chance) and 0 <= chance <= 1 and str(answer.get("text") or "").strip()):
			return [], f"ideas: {name}: each answer needs text and a probability from 0 to 1"
		same = re.sub(r"\W+", " ", str(answer["text"]).casefold()).strip() or str(answer["text"])
		if chance <= most:
			pool.setdefault(same, (str(answer["text"]).strip(), chance))
	if not pool:
		return [], f"ideas: {name} has no answer with a probability of at most {most}"
	dice, left, kept = random.Random(f"{seed} {name}"), list(pool.values()), []
	while left and len(kept) < spec.get("keep", 5):
		chosen = dice.choices(left, [chance + 1e-9 for _, chance in left])[0]
		left.remove(chosen)
		kept.append(chosen[0])
	return kept, None


# --- which combinations to try


def everything(space: Space):
	"""Brute force."""
	for combo in itertools.product(*space.values.values()):
		choice = dict(zip(space.values, combo))
		if space.allows(choice):
			yield choice


def pairs(space: Space, strength: int = 2, seed: int = 0) -> tuple[list[dict], list[dict]]:
	"""Few variations in which every pair (or triple, ...) of values meets at least once, and the pairs `never` rules out."""
	names, dice = list(space.values), random.Random(seed)
	strength = min(strength, len(names))
	groups = list(itertools.combinations(names, strength))
	if sum(math.prod(len(space.values[name]) for name in group) for group in groups) > MOST_TUPLES:
		raise Mistakes([f"more than {MOST_TUPLES:,} groups of values to cover; use --strength 2, --only or --pick random"])
	# values are handled by their number, because lists cannot stand in a set
	left = {
		tuple(zip(group, numbers)): None for group in groups for numbers in itertools.product(*(range(len(space.values[name])) for name in group))
	}

	def real(row):
		return {name: space.values[name][number] for name, number in row.items()}

	def gain(row, name, number):
		others = [other for other in names if other in row]
		full = {**row, name: number}
		return sum(
			tuple((n, full[n]) for n in names if n in group or n == name) in left for group in itertools.combinations(others, strength - 1)
		)

	picked, impossible = [], []
	while left:
		first = next(iter(left))
		if not space.completable(real(dict(first))):
			impossible.append(real(dict(first)))
			del left[first]
			continue
		best, most = None, -1
		for _attempt in range(5):
			row = dict(first)
			rest = [name for name in names if name not in row]
			dice.shuffle(rest)
			for name in rest:
				numbers = list(range(len(space.values[name])))
				dice.shuffle(numbers)
				numbers.sort(key=lambda number: -gain(row, name, number))
				row[name] = next(number for number in numbers if space.completable(real({**row, name: number})))
			covered = [group for group in (tuple((n, row[n]) for n in group) for group in groups) if group in left]
			if len(covered) > most:
				best, most, gone = row, len(covered), covered
		for group in gone:
			del left[group]
		picked.append(real({name: best[name] for name in names}))
	return picked, impossible


def nearest(space: Space):
	"""Every allowed variation, the one closest to the target first. Looks only as far as it is asked to."""
	names = list(space.values)
	ranked = []
	for name in names:
		weight = space.weights.get(name, 1) if name in space.target else 0
		gaps = [(weight * space.gap(name, space.target[name], value) if weight else 0, n) for n, value in enumerate(space.values[name])]
		ranked.append(sorted(gaps))
	first = (0,) * len(names)
	queue, seen = [(sum(option[0][0] for option in ranked), first)], {first}
	while queue:
		_, places = heapq.heappop(queue)
		choice = {name: space.values[name][option[place][1]] for name, option, place in zip(names, ranked, places)}
		if space.allows(choice):
			yield choice
		for n, place in enumerate(places):
			after = (*places[:n], place + 1, *places[n + 1 :])
			if place + 1 < len(ranked[n]) and after not in seen:
				seen.add(after)
				heapq.heappush(queue, (sum(option[p][0] for option, p in zip(ranked, after)), after))


def at_random(space: Space, count: int, seed: int = 0) -> list[dict]:
	dice = random.Random(seed)
	if space.total() <= UNASKED:
		found = list(everything(space))
		return dice.sample(found, min(count, len(found)))
	picked = {}
	for _attempt in range(count * 100):
		if len(picked) == count:
			break
		choice = {name: dice.choice(values) for name, values in space.values.items()}
		if space.allows(choice):
			picked.setdefault(id_of(choice), choice)
	return list(picked.values())


def spread(space: Space, count: int, seed: int = 0) -> list[dict]:
	"""Variations as different from each other as possible: each next one is the farthest from all chosen so far."""
	pool = at_random(space, 2000, seed)
	picked, far = [], [math.inf] * len(pool)
	while pool and len(picked) < min(count, len(pool)):
		at = max(range(len(pool)), key=far.__getitem__)
		picked.append(pool[at])
		far = [min(gap, space.between(pool[at], other)) if n != at else -1 for n, (gap, other) in enumerate(zip(far, pool))]
	return picked


def climb(space: Space, attempt, limit: int, seed: int = 0) -> tuple[list[Result], bool]:
	"""Follow the score: start near the target, try every single change, move to the best one, until none is better.

	The answer is the best near the start, not surely the best of all. The second value is False when the limit ended it.
	"""
	dice, tried = random.Random(seed), {}
	here = next(nearest(space), None) if space.target else next(iter(at_random(space, 1, seed)), None)
	if here is None:
		return [], True

	def rate(choice):
		key = id_of(choice)
		if key not in tried:
			tried[key] = attempt(choice)
		return _rank(tried[key])

	best = rate(here)
	while True:
		around = [choice for choice in _neighbours(space, here) if space.allows(choice)]
		dice.shuffle(around)
		better = None
		for choice in around:
			if len(tried) >= limit and id_of(choice) not in tried:
				return list(tried.values()), False
			if rate(choice) > best:
				better, best = choice, rate(choice)
		if better is None:
			return list(tried.values()), True
		here = better


def _rank(result: Result) -> float:
	return -math.inf if result.problems or result.score is None else result.score


def _neighbours(space: Space, choice: dict):
	for name, values in space.values.items():
		now = choice[name]
		for value in values:
			if value == now:
				continue
			if space.kinds[name] == "order" and len(value) == len(now) and sum(a != b for a, b in zip(now, value)) > 2:
				continue  # one swap at a time
			if space.kinds[name] == "subset" and len(set(now) ^ set(value)) > 2:
				continue  # one thing in, out or replaced
			yield {**choice, name: value}


def best_of(results: list[Result]) -> Result | None:
	scored = [result for result in results if _rank(result) > -math.inf]
	return max(scored, key=_rank, default=None)


# --- trying them


@contextmanager
def current_folder():
	"""Python code next to the file can be imported, as with `python -m`."""
	folder = os.getcwd()
	sys.path.insert(0, folder)
	try:
		yield
	finally:
		if folder in sys.path:
			sys.path.remove(folder)


def attempt_with(space: Space):
	"""A function that tries one variation with the file's `run`, or None when there is nothing to run."""
	if space.run.get("check"):
		module, _, name = space.run["check"].partition(":")
		try:
			check = getattr(importlib.import_module(module), name)
		except Exception as error:
			raise Mistakes([f"run: cannot load {space.run['check']} ({type(error).__name__}: {error})"]) from error
		return lambda choice: _check(check, choice)
	if space.run.get("command"):
		return lambda choice: _command(space, choice)
	return None


def _check(check, choice: dict) -> Result:
	try:
		answer = check(json.loads(json.dumps(choice)))
	except Exception as error:
		return Result(choice, [f"{type(error).__name__}: {error}"])
	if isinstance(answer, dict) and "problems" in answer:
		return _result(choice, answer["problems"], answer.get("score"))
	if isinstance(answer, list):
		return Result(choice, [str(text) for text in answer])
	return Result(choice, [f'check returned {answer!r}; it must return a list of problems, or {{"problems": [...], "score": number}}'])


def _command(space: Space, choice: dict) -> Result:
	"""Run any program: exit code 0 is a pass. It may print a last line of JSON with "problems" and "score"."""
	with tempfile.TemporaryDirectory() as folder:
		file = Path(folder) / "variation.json"
		file.write_text(json.dumps(choice), encoding="utf-8")
		filled = {"file": str(file), "id": id_of(choice), **{name: space.text(name, value) for name, value in choice.items()}}
		words = [re.sub(r"\{([^{}]+)\}", lambda m: filled.get(m[1], m[0]), word) for word in shlex.split(space.run["command"])]
		words[0] = shutil.which(words[0]) or words[0]
		env = {**os.environ, "VARIATION": json.dumps(choice), "VARIATION_ID": id_of(choice)}
		try:
			done = subprocess.run(words, env=env, capture_output=True, text=True, timeout=space.run.get("timeout"))
		except subprocess.TimeoutExpired:
			return Result(choice, [f"not ready after {space.run['timeout']} seconds"])
		except OSError as error:
			return Result(choice, [f"cannot start {words[0]}: {error}"])
	told = {}
	for line in reversed(done.stdout.splitlines()):
		if line.strip():
			try:
				last = json.loads(line)
				told = last if isinstance(last, dict) else {}
			except json.JSONDecodeError:
				pass
			break
	problems = as_list(told.get("problems") or [])
	if done.returncode and not problems:
		said = (done.stderr.strip() or done.stdout.strip()).splitlines()
		problems = [f"exit {done.returncode}" + (f": {said[-1]}" if said else "")]
	return _result(choice, problems, told.get("score"))


def _result(choice: dict, problems, score) -> Result:
	problems = [str(text) for text in as_list(problems or [])]
	if score is not None and not (_is_number(score) and math.isfinite(score)):
		return Result(choice, [*problems, f"score must be a number, not {score!r}"])
	return Result(choice, problems, score)


def suspects(results: list[Result], most: int = 3) -> list[tuple[dict, int]]:
	"""The smallest groups of values that stand in failures and in no pass, with how many failures each explains.

	Without a pass there is nothing to compare with, so nobody is suspected. After a brute force such a group always fails. After a selection it is a suspicion to check.
	"""
	size = most if len(results) <= 2000 else 2

	def groups(result, n):
		items = [(name, json.dumps(value, sort_keys=True)) for name, value in result.choice.items()]
		return map(frozenset, itertools.combinations(items, n))

	passed, failed = [r for r in results if not r.problems], [r for r in results if r.problems]
	found = {}
	if not passed:
		return []
	for n in range(1, size + 1):
		good = {group for result in passed for group in groups(result, n)}
		count = Counter(group for result in failed for group in groups(result, n) if group not in good)
		found |= {group: times for group, times in count.items() if not any(smaller < group for smaller in found)}
	ranked = sorted(found.items(), key=lambda item: (-item[1], len(item[0]), sorted(item[0])))
	order = list(results[0].choice) if results else []
	return [({name: json.loads(value) for name, value in sorted(group, key=lambda item: order.index(item[0]))}, times) for group, times in ranked]
