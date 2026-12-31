"""Variations of anything with options: a video, a page, a prompt, a price list, a configuration.

A small file names the options; this module decides which combinations to try, tries them, and says what the failures
have in common. It knows nothing about what is being varied.
"""

from __future__ import annotations

import glob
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

	def holds(self, group: dict) -> bool:
		return all(self.choice[name] == value for name, value in group.items())


@dataclass
class Space:
	values: dict[str, list]
	kinds: dict[str, str]  # option, order or subset
	never: list[dict] = field(default_factory=list)
	target: dict = field(default_factory=dict)
	weights: dict[str, float] = field(default_factory=dict)
	run: dict = field(default_factory=dict)
	notes: list[str] = field(default_factory=list)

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
		return Space(values, self.kinds, self.never, self.target, self.weights, self.run, self.notes)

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
	values, kinds, notes = {}, {}, []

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
		made, said, wrong = _choose_ideas(name, spec, ideas, seed)
		notes += said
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
	space = Space(values, kinds, never, d.get("target") or {}, d.get("weights") or {}, d.get("run") or {}, notes)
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
	found += [f"run: uses {name}, which does not exist" for name in as_list(space.run.get("uses") or []) if not glob.glob(name, recursive=True)]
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


def ask_for_ideas(d: dict, count: int = 10, taken: dict | None = None) -> str:
	"""What to ask a language model: several answers, each with its probability, instead of one."""
	lines = [
		f"For each request below, give {count} different answers. With each answer, give the probability from 0 to 1",
		"that you would have given this answer if you had been asked for only one.",
		"Do not stop at the answers that come to mind first; look for ones you would rarely give.",
		"Then go through your list once more and make the answers bolder and more different from each other.",
		"",
	]
	example = {}
	for name, spec in (d.get("ideas") or {}).items():
		most = spec.get("max_probability")
		lines.append(f"- {name}: {spec['ask']}" + (f" (only answers with a probability of at most {most})" if most else ""))
		lines += _taken(name, taken)
		example[name] = [{"text": "...", "probability": 0.05}]
	return "\n".join([*lines, "", "Answer with JSON only, in this form:", json.dumps(example, indent=2)])


def ask_for_angles(d: dict) -> str:
	"""The first of two questions: not answers yet, only the ways in which they can differ."""
	names = list(d.get("ideas") or {})
	lines = ["Do not answer the requests below yet. For each one, name 3 to 5 ways in which the answers can differ from each other,"]
	lines += ["such as feeling, speaker, form or theme, and 4 to 6 very different values for each way.", ""]
	lines += [f"- {name}: {d['ideas'][name]['ask']}" for name in names]
	example = {name: {"feeling": ["funny", "tender", "..."], "speaker": ["...", "..."]} for name in names}
	return "\n".join([*lines, "", "Answer with JSON only, in this form:", json.dumps(example, indent=2)])


def ask_for_each_angle(d: dict, angles: dict, count: int = 10, seed: int = 0, taken: dict | None = None) -> str:
	"""The second question: the tool, not the model, picks angles that lie far apart, and asks for one answer to each."""
	lines, example = ["Give one answer for each numbered angle. Take the angle seriously, even when it feels unusual.", ""], {}
	for name, spec in (d.get("ideas") or {}).items():
		if not isinstance(angles.get(name), dict) or not angles[name]:
			raise Mistakes([f"angles: {name} is missing; `journey-explorer ideas --angles` prints what to ask first"])
		space = from_dict({"options": angles[name]})
		lines.append(f"{name}: {spec['ask']}")
		lines += [f"  {n}. {space.show(choice)}" for n, choice in enumerate(spread(space, count, seed), start=1)]
		lines += [*_taken(name, taken), ""]
		example[name] = [{"angle": 1, "text": "..."}]
	return "\n".join([*lines, "Answer with JSON only, in this form:", json.dumps(example, indent=2)])


def taken_ideas(d: dict, tried: list[dict]) -> dict:
	"""From a log of vary: for each kind of idea, the texts that passed once and those that never did, with the reason."""
	found = {name: {} for name in d.get("ideas") or {}}
	for line in tried:
		for name, texts in found.items():
			if name in line["choice"]:
				texts.setdefault(line["choice"][name], []).append(line["problems"])
	return found


def _taken(name: str, taken: dict | None) -> list[str]:
	texts = (taken or {}).get(name)
	if not texts:
		return []
	lines = ["  Already taken, do not repeat them or say the same in other words:"]
	for text, all_problems in texts.items():
		failed = all(all_problems)
		lines.append(f"    {text}" + (f" ({all_problems[0][0]})" if failed else ""))
	return lines


ALIKE = 0.6


def _alike(one: str, two: str) -> float:
	"""Share of three-letter pieces that two texts have in common."""

	def pieces(text):
		return {f"  {text} "[n : n + 3] for n in range(len(text) + 1)}

	a, b = pieces(one), pieces(two)
	return len(a & b) / len(a | b)


def _choose_ideas(name: str, spec: dict, answers: dict | None, seed: int) -> tuple[list[str], list[str], str | None]:
	"""Draw `keep` answers: one per angle first, each with the same chance, without those that say nearly the same.

	The stated probability only decides who takes part (`max_probability`). Drawing by it would pull back to the usual.
	"""
	if not answers or name not in answers:
		return [], [], f"ideas: {name} needs answers; `journey-explorer ideas` prints what to ask, --ideas reads the answers"
	most, pool, notes = spec.get("max_probability") or 1, [], []
	for answer in answers[name]:
		text = str((answer.get("text") if isinstance(answer, dict) else None) or "").strip()
		chance = answer.get("probability", 0 if "angle" in answer else None) if isinstance(answer, dict) else None
		if not (text and _is_number(chance) and 0 <= chance <= 1):
			return [], [], f"ideas: {name}: each answer needs text and a probability from 0 to 1"
		if chance > most:
			continue
		words = re.sub(r"\W+", " ", text.casefold()).strip() or text
		twin = next((other for other, known, _ in pool if known == words or _alike(known, words) >= ALIKE), None)
		if twin:
			notes.append(f'{name}: "{text}" left out, nearly the same as "{twin}"')
		else:
			pool.append((text, words, answer.get("angle")))
	if not pool:
		return [], [], f"ideas: {name} has no answer with a probability of at most {most}"
	dice, kept, used = random.Random(f"{seed} {name}"), [], set()
	dice.shuffle(pool)
	for text, _, angle in pool:
		if angle is None or json.dumps(angle) not in used:
			used.add(json.dumps(angle))
			kept.append(text)
	kept += [text for text, _, _ in pool if text not in kept]
	return kept[: spec.get("keep", 5)], notes, None


# --- which combinations to try


def everything(space: Space):
	"""Brute force."""
	for combo in itertools.product(*space.values.values()):
		choice = dict(zip(space.values, combo))
		if space.allows(choice):
			yield choice


class _Cover:
	"""Which groups of values have to meet, and which of them a variation holds.

	A plain value counts as itself. An order counts as what it says: a before b, a first, a last. So one order meets many
	groups at once, and not every whole order has to meet every other value. On its own, every three things of an order
	stand in every order.
	"""

	def __init__(self, space: Space, strength: int, seed: int):
		self.space, self.names, self.dice = space, list(space.values), random.Random(seed)
		self.strength = min(strength, len(self.names))
		self._said, threes, universe = {}, [], {}
		for name in self.names:
			if space.kinds[name] != "order":
				universe[name] = [("is", number) for number in range(len(space.values[name]))]
				continue
			universe[name], triples = self._all_said(name)
			threes += [((name, triple),) for triple in triples]
		groups = list(itertools.combinations(self.names, self.strength))
		if sum(math.prod(len(universe[name]) for name in group) for group in groups) > MOST_TUPLES:
			raise Mistakes([f"more than {MOST_TUPLES:,} groups of values to cover; use --strength 2, --only or --pick random"])
		self.left = dict.fromkeys(
			tuple(zip(group, said)) for group in groups for said in itertools.product(*(universe[name] for name in group))
		)
		self.left.update(dict.fromkeys(threes))

	def _all_said(self, name):
		values = self.space.values[name]
		count = len({json.dumps(item) for value in values for item in value}) if len(values) <= 1000 else len({json.dumps(i) for v in values[:1] + values[-1:] for i in v})
		same_size = len({len(value) for value in values}) == 1 and len(values[0]) == count
		most = count * (count - 1) + 2 * count + (0 if same_size else count)
		said, threes = {}, {}
		numbers = list(range(len(values)))
		random.Random(0).shuffle(numbers)  # a mix shows everything early; a sorted list would show the last "first" very late
		for number in numbers:
			for each in self.said(name, number):
				(threes if each[0] == "sequence" else said)[each] = None
			if len(values) > 1000 and len(said) >= most and len(threes) >= count * (count - 1) * (count - 2):
				break
		if same_size:
			said = {each: None for each in said if each[0] != "has"}
		return list(said), list(threes)

	def said(self, name, number) -> tuple:
		"""What one value of an option says. Things of an order are named by their JSON, because lists cannot stand in a set."""
		if self.space.kinds[name] != "order":
			return (("is", number),)
		key = (name, number)
		if key not in self._said:
			items = [json.dumps(item) for item in self.space.values[name][number]]
			made = [("before", *two) for two in itertools.combinations(items, 2)]
			made += [("sequence", *three) for three in itertools.combinations(items, 3)] + [("has", item) for item in items]
			self._said[key] = tuple([*made, *([("first", items[0]), ("last", items[-1])] if items else [])])
		return self._said[key]

	def gained(self, row: dict, only=None) -> set:
		"""Open groups that this row holds; with `only`, those that need this option."""
		found = set()
		names = [name for name in self.names if name in row]
		for name in [only] if only else names:
			found |= {((name, said),) for said in self.said(name, row[name]) if ((name, said),) in self.left}
		for group in itertools.combinations(names, self.strength):
			if only and only not in group:
				continue
			for said in itertools.product(*(self.said(name, row[name]) for name in group)):
				if tuple(zip(group, said)) in self.left:
					found.add(tuple(zip(group, said)))
		return found

	def real(self, row: dict) -> dict:
		return {name: self.space.values[name][number] for name, number in row.items()}

	def _fitting(self, name, said, most=None):
		"""Values of an option that say this, in random order."""
		if said and said[0] == "is":
			return [said[1]]
		numbers = range(len(self.space.values[name]))
		if most and len(numbers) > 20 * most:
			numbers = self.dice.sample(numbers, 20 * most)
		else:
			numbers = self.dice.sample(numbers, len(numbers))
		fitting = (number for number in numbers if not said or said in self.said(name, number))
		return list(itertools.islice(fitting, most))

	def _fitting_soon(self, name, said):
		"""All fitting values, but a few first, because sorting through a long list of orders takes time."""
		yield from self._fitting(name, said, 20)
		if len(self.space.values[name]) > 20:
			yield from self._fitting(name, said)

	def start(self, group) -> dict | None:
		"""Values that hold this group and can become an allowed variation, or None when `never` rules it out."""

		def go(rest, row):
			if not rest:
				return row if self.space.completable(self.real(row)) else None
			name, said = rest[0]
			for number in self._fitting_soon(name, said):
				if self.space.allows(self.real({**row, name: number})):
					found = go(rest[1:], {**row, name: number})
					if found:
						return found
			return None

		return go(list(group), {})

	def fill(self, group, row: dict) -> dict:
		must = dict(group)
		rest = [name for name in self.names if name not in row or self.space.kinds[name] == "order"]
		self.dice.shuffle(rest)
		for name in rest:
			before = row.pop(name, None)
			numbers = self._fitting(name, must.get(name), 60 if self.space.kinds[name] == "order" else None)
			numbers.sort(key=lambda number: -len(self.gained({**row, name: number}, name)))
			fits = (number for number in numbers if self.space.completable(self.real({**row, name: number})))
			row[name] = next(fits, before)
			if row[name] is None:  # the sample held no allowed one
				row[name] = next(n for n in self._fitting(name, must.get(name)) if self.space.completable(self.real({**row, name: n})))
		return {name: row[name] for name in self.names}

	def tell(self, group) -> dict:
		"""A group in the words of the file."""
		told = {}
		for name, said in group:
			things = [json.loads(item) for item in said[1:]] if said[0] != "is" else []
			told[name] = self.space.values[name][said[1]] if said[0] == "is" else {said[0]: things if len(things) > 1 else things[0]}
		return told


def pairs(space: Space, strength: int = 2, seed: int = 0) -> tuple[list[dict], list[dict]]:
	"""Few variations in which every pair (or triple, ...) of values meets at least once, and the pairs `never` rules out."""
	cover = _Cover(space, strength, seed)
	picked, impossible = [], []
	while cover.left:
		group = next(iter(cover.left))
		if cover.start(group) is None:
			impossible.append(cover.tell(group))
			del cover.left[group]
			continue
		best, most = None, set()
		for _attempt in range(5):
			row = cover.fill(group, cover.start(group))
			gained = cover.gained(row)
			if len(gained) > len(most):
				best, most = row, gained
		for each in most:
			del cover.left[each]
		picked.append(cover.real(best))
	return picked, impossible


def met(space: Space, choices: list[dict], strength: int = 2, impossible: int = 0) -> tuple[int, int]:
	"""How many groups of values met in these variations, and how many there are."""
	cover = _Cover(space, strength, 0)
	total, held = len(cover.left) - impossible, set()
	for choice in choices:
		held |= cover.gained({name: space.values[name].index(choice[name]) for name in cover.names})
	return len(held), total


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


PATIENCE = 5  # jumps in a row that lead to nothing better


def climb(space: Space, attempt, limit: int, seed: int = 0) -> tuple[list[Result], bool]:
	"""Follow the score: start near the target, move to the first single change that is better, and when there is none,
	jump a few changes away from the best and climb again.

	The answer is a good one, not surely the best of all. The second value is False when the limit ended the search.
	"""
	dice, tried = random.Random(seed), {}
	here = next(nearest(space), None) if space.target else next(iter(at_random(space, 1, seed)), None)
	if here is None:
		return [], True

	class Limit(Exception):
		pass

	def rate(choice):
		key = id_of(choice)
		if key not in tried:
			if len(tried) >= limit:
				raise Limit
			tried[key] = attempt(choice)
		return _rank(tried[key])

	def jump(choice):
		for _attempt in range(100):
			names = dice.sample(list(space.values), min(len(space.values), dice.randint(2, 3)))
			there = {**choice, **{name: dice.choice(space.values[name]) for name in names}}
			if space.allows(there) and id_of(there) not in tried:
				return there
		return None

	best, top, patience = here, None, 0
	try:
		while here is not None:
			height = rate(here)
			while True:
				around = [choice for choice in _neighbours(space, here) if space.allows(choice)]
				dice.shuffle(around)
				better = next((choice for choice in around if rate(choice) > height), None)
				if better is None:
					break
				here, height = better, rate(better)
			if top is None or height > top:
				best, top, patience = here, height, 0
			else:
				patience += 1
			here = jump(best) if patience < PATIENCE else None
	except Limit:
		return list(tried.values()), False
	return list(tried.values()), True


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


def fingerprint(space: Space) -> str:
	"""Changes when the way of judging changes: the `run` part, or a file that `run.uses` names."""
	made = hashlib.sha256(json.dumps({key: space.run.get(key) for key in ("check", "command")}).encode())
	for name in sorted({file for name in as_list(space.run.get("uses") or []) for file in glob.glob(name, recursive=True)}):
		if os.path.isfile(name):
			made.update(name.encode() + Path(name).read_bytes())
	return made.hexdigest()[:12]


def read_log(path) -> list[dict]:
	"""Lines of an earlier run; a line that was cut off is left out."""
	found = []
	for line in Path(path).read_text(encoding="utf-8").splitlines():
		try:
			item = json.loads(line)
		except json.JSONDecodeError:
			continue
		if isinstance(item, dict) and {"id", "choice", "problems"} <= set(item):
			found.append(item)
	return found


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


class _Spent(Exception):
	"""The budget for extra tries is used up."""


def confirm(space: Space, results: list[Result], attempt, budget: int = 20, seed: int = 0) -> tuple[list[tuple[dict, int]], list[Result]]:
	"""Settle suspects with a few more tries: put each into variations that passed.

	It is a cause when (1) such a variation fails, (2) it passes again when any one part of the suspect is changed, and
	(3) a second one fails that has nothing else in common with the first. Otherwise the suspect is dropped.
	Returns the causes, with how many of the failures each explains, and the extra results.
	"""
	dice, known, extra, causes, dropped = random.Random(seed), {id_of(r.choice): r for r in results}, [], [], []

	def fails(choice) -> bool:
		key = id_of(choice)
		if key not in known:
			if len(extra) >= budget:
				raise _Spent
			known[key] = attempt(choice)
			extra.append(known[key])
		return bool(known[key].problems)

	def needed(choice, name) -> bool:
		"""Does another value of this option repair the variation?"""
		others = [{**choice, name: value} for value in space.values[name] if value != choice[name]]
		others = [other for other in others if space.allows(other)]
		dice.shuffle(others)
		others.sort(key=lambda other: id_of(other) not in known)  # what is known costs nothing
		return any(not fails(other) for other in others[:3])

	def is_cause(group, lenders) -> bool:
		tries = [made for made in ({**choice, **group} for choice in lenders) if space.allows(made)]
		if not tries or not fails(tries[0]) or not all(needed(tries[0], name) for name in group):
			return False
		shared = {name: value for name, value in tries[0].items() if name not in group and len(space.values[name]) > 1}
		while shared:
			tries.sort(key=lambda made: sum(made[name] == value for name, value in shared.items()))
			left = {name: value for name, value in shared.items() if tries[0][name] == value}
			if len(left) == len(shared) or not fails(tries[0]):
				return False
			shared = left
		return True

	try:
		while True:
			open_ = [r for r in known.values() if not any(r.holds(cause) for cause in causes)]
			group = next((group for group, _ in suspects(open_) if group not in dropped), None)
			if group is None:
				break
			lenders = [r.choice for r in open_ if not r.problems]
			dice.shuffle(lenders)
			(causes if is_cause(group, lenders) else dropped).append(group)
	except _Spent:
		pass
	return [(cause, sum(1 for r in results if r.problems and r.holds(cause))) for cause in causes], extra
