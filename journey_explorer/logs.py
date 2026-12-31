"""Real events: do they fit the model, and what would a first model look like that is drawn from them?"""

from __future__ import annotations

import csv
import json
from collections import Counter, defaultdict
from dataclasses import dataclass, field
from pathlib import Path

import yaml

from .model import World, apply, choices, edge_id, enabled, start

NAMES = ("case", "time", "event", "actor", "from", "to")


class BadLog(ValueError):
	pass


@dataclass
class Row:
	case: str
	time: str
	event: str
	actor: str = ""
	came: str = ""
	to: str = ""
	extra: dict = field(default_factory=dict)


@dataclass
class Compared:
	cases: int = 0
	fitting: int = 0
	mismatches: dict[str, list[str]] = field(default_factory=dict)  # what does not fit: the cases
	used: Counter = field(default_factory=Counter)  # branch: how often


def read(path, columns: dict[str, str] | None = None) -> list[Row]:
	"""Rows of a CSV or JSON-lines file, by case and time. `columns` maps case, time, event, actor, from and to to other names."""
	text = Path(path).read_text(encoding="utf-8-sig")
	if text.lstrip().startswith("{"):
		items = [json.loads(line) for line in text.splitlines() if line.strip()]
		if items and "story" in items[0] and "case" not in items[0]:
			items = _own(items)
	else:
		items = list(csv.DictReader(text.splitlines()))
	if not items:
		raise BadLog("the file has no events")
	names = {name: (columns or {}).get(name, name) for name in NAMES}
	for name in ("case", "event"):
		if names[name] not in items[0]:
			raise BadLog(f"no column {names[name]}; the file has: {', '.join(map(str, items[0]))}. Use --columns case=...,event=...")
	rows = []
	for number, item in enumerate(items):
		value = {name: "" if item.get(names[name]) is None else str(item.get(names[name])).strip() for name in NAMES}
		extra = {key: item[key] for key in item if key not in names.values() and item[key] not in (None, "")}
		rows.append(Row(value["case"], value["time"] or str(number), value["event"], value["actor"], value["from"], value["to"], extra))
	return sorted(rows, key=_moment(rows))


def _own(items: list[dict]) -> list[dict]:
	"""The tool's own journey log."""
	return [
		{"case": f"{item['story']}.{item.get('journey', 1)}", "time": item["i"], "event": item["event"], "actor": item["actor"], **item["params"]}
		for item in items
		if item.get("kind", "step") == "step" and item.get("outcome") == "done"
	]


def _moment(rows: list[Row]):
	try:
		numbers = {row.time: float(row.time) for row in rows}
	except ValueError:
		return lambda row: row.time
	return lambda row: numbers[row.time]


def by_case(rows: list[Row]) -> dict[str, list[Row]]:
	cases = defaultdict(list)
	for row in rows:
		cases[row.case].append(row)
	return cases


def compare(world: World, rows: list[Row]) -> Compared:
	"""Step every case through the model. After a step that does not fit, go on as if it had been right."""
	found = Compared()
	for case, events in by_case(rows).items():
		found.cases += 1
		wrong, possible = [], [start(world)]
		for row in events:
			event = world.events.get(row.event)
			if not event:
				wrong.append(f"unknown event {row.event}")
				continue
			if row.actor and row.actor not in event.actors:
				wrong.append(f"{row.event} by {row.actor}, which only {' or '.join(event.actors)} may do")
			moves = [(state, choice) for state in possible for name, choice in enabled(world, state) if name == row.event]
			moves = [(state, choice) for state, choice in moves if _fits(world, state, choice, row)]
			if not moves:
				wrong.append(f"{row.event} when {event.entity} is {possible[0][event.entity]}")
				assumed = [{**state, event.entity: came} for state in possible for came in event.from_states]
				moves = [(state, choice) for state in assumed for choice in choices(event) if _fits(world, state, choice, row)]
				moves = moves or [(state, choice) for state in assumed for choice in choices(event)]
			found.used.update({edge_id(event.entity, state[event.entity], row.event, choice) for state, choice in moves})
			after = [apply(world, state, row.event, choice) for state, choice in moves]
			possible = list({json.dumps(state, sort_keys=True): state for state in after}.values())
		for text in dict.fromkeys(wrong):
			found.mismatches.setdefault(text, []).append(case)
		found.fitting += not wrong
	return found


def _fits(world: World, state: dict, choice: dict, row: Row) -> bool:
	"""Does this choice agree with what the row says? What it does not say can be anything."""
	if any(name in row.extra and str(row.extra[name]) != str(value) for name, value in choice.items()):
		return False
	entity = world.events[row.event].entity
	return row.to not in world.entities[entity].states or apply(world, state, row.event, choice)[entity] == row.to


def draft(rows: list[Row]) -> str:
	"""A first world.yaml. It says what was seen, not what is allowed."""
	cases = by_case(rows)
	names = list(dict.fromkeys(row.event for row in rows))
	seen = {name: sorted({row.actor for row in rows if row.event == name and row.actor}) or ["Somebody"] for name in names}
	came, to, last = defaultdict(dict), defaultdict(dict), {}
	if any(row.to for row in rows):  # a history of states: nothing has to be guessed
		for events in cases.values():
			state = "start"
			for row in events:
				came[row.event][row.came or state] = to[row.event][row.to or row.came or state] = None
				state = row.to or row.came or state
			last[state] = None
	else:  # the state is what can happen next, and steps with the same future lead to the same state
		future = defaultdict(set)
		for events in cases.values():
			for row, after in zip(events, [*events[1:], None]):
				future[row.event].add(after.event if after else None)
		alike = defaultdict(list)
		for name in names:
			alike[frozenset(future[name])].append(name)
		after_of = {name: "after_" + "_or_".join(group) for group in alike.values() for name in group}
		for events in cases.values():
			state = "start"
			for row in events:
				came[row.event][state] = to[row.event][after_of[row.event]] = None
				state = after_of[row.event]
			last[state] = None
	states = list(dict.fromkeys(["start", *(state for name in names for state in [*came[name], *to[name]])]))
	if not any("start" in came[name] for name in names):
		states.remove("start")
	first = "start" if "start" in states else Counter(events[0].came for events in cases.values()).most_common(1)[0][0]
	events = {}
	for name in names:
		targets = list(to[name])
		events[name] = {"actor": seen[name] if len(seen[name]) > 1 else seen[name][0], "entity": "Record", "from": list(came[name])}
		if len(targets) == 1:
			events[name]["to"] = targets[0]
		else:
			events[name] |= {"params": {"to": targets}, "to_by": {"to": {target: target for target in targets}}}
	usual = Counter(tuple(row.event for row in events_) for events_ in cases.values()).most_common(3)
	made = {
		"actors": sorted({actor for actors in seen.values() for actor in actors}),
		"entities": {"Record": {"states": states, "initial": first, "final": list(last)}},
		"events": events,
		"rules": [],
		"chains": {f"seen_{times}_times_{n}": list(dict.fromkeys(way)) for n, (way, times) in enumerate(usual, start=1)},
		"differs": [{"question": "This draft shows what people did. Which of it is allowed, and what must never happen?"}],
	}
	head = (
		f"# A draft from {len(cases)} cases and {len(rows)} events. It shows what was seen, not what is allowed.\n"
		"# Rename the states, ask the owner about each step and actor, and write the rules. Cases that are still open look finished.\n"
	)
	return head + yaml.safe_dump(made, sort_keys=False, allow_unicode=True, width=120)


def to_text(world: World, found: Compared, exist: set[str], played: set[str] | None = None) -> str:
	lines = [f"{found.fitting} of {found.cases} cases fit the model"]
	for text, cases in sorted(found.mismatches.items(), key=lambda item: -len(item[1])):
		lines.append(f"  {text}: {len(cases)} case{'s' if len(cases) > 1 else ''}, such as {cases[0]}")
	if found.mismatches:
		lines.append("Each can mean: the model is wrong, the system has a fault, the log is incomplete, or somebody changed the data by hand.")
	unused = sorted(exist - set(found.used))
	if unused:
		lines.append("used by nobody: " + ", ".join(unused))
	if played is not None:
		missing = sorted(set(found.used) & exist - played, key=lambda edge: -found.used[edge])
		if missing:
			lines.append("used by people, not played in the last run: " + ", ".join(f"{edge} x{found.used[edge]}" for edge in missing))
	return "\n".join(lines)
