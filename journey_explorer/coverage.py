"""Which branches of the tree the real runs reached, from the generated test's journey log."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .model import World, edge_id
from .tree import Tree

KEYS = ("story", "i", "event", "actor", "params", "pick", "outcome", "before", "after", "predicted")
OPTIONAL = ("kind", "round", "reason", "journey")


@dataclass
class Step:
	story: int
	i: int
	event: str
	actor: str
	params: dict
	pick: int
	outcome: str
	before: dict
	after: dict
	predicted: dict
	kind: str = "step"
	round: str | None = None
	reason: str | None = None
	journey: int = 1


@dataclass
class Coverage:
	"""Every branch of the tree stands in exactly one of drifted, reached, refused, unknown, off and unreached."""

	drifted: set[str] = field(default_factory=set)
	reached: set[str] = field(default_factory=set)
	refused: dict[str, int] = field(default_factory=dict)
	unknown: set[str] = field(default_factory=set)  # the answer never came: hung, crashed or lost
	off: set[str] = field(default_factory=set)
	unreached: set[str] = field(default_factory=set)
	reasons: dict[str, list[str]] = field(default_factory=dict)
	outside: set[str] = field(default_factory=set)
	drift: list[Step] = field(default_factory=list)
	sometimes_unmet: list[str] = field(default_factory=list)
	stories: int = 0
	walks: int = 0
	views: dict[tuple[str, str], str] = field(default_factory=dict)  # (actor, view): opened, crashed or never opened
	actors: dict[str, dict[str, str]] = field(default_factory=dict)  # event: {actor: what became of it}
	moments: dict[tuple[str, str], str] = field(default_factory=dict)  # (event, state): refused, wrongly done or not tried
	pairs: dict[tuple[str, str, str], str] = field(default_factory=dict)  # (state, step, step) done at once: broke or not seen to break


def read_log(path, world: World | None = None) -> tuple[list[Step], list[str]]:
	"""Steps of the log; with a world, steps of other worlds sharing the log are left out."""
	steps, warnings, others = [], [], []
	for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
		if not line.strip():
			continue
		try:
			item = json.loads(line)
			if {"finding", "butterfly", "begin", "planted"} & set(item):
				continue
			if world and not _mine(item, world):
				others.append(str(item["world"]))
				continue
			steps.append(Step(**{key: item[key] for key in KEYS}, **{key: item[key] for key in OPTIONAL if key in item}))
		except (json.JSONDecodeError, KeyError, TypeError):
			warnings.append(f"line {number} skipped: not a complete journey step")
	if others:
		warnings.append(f"{len(others)} steps skipped, they belong to another world: {', '.join(sorted(set(others)))}")
	if world:
		foreign = [step.event for step in steps if step.kind != "look" and step.event not in world.events]
		if foreign:
			steps = [step for step in steps if step.kind == "look" or step.event in world.events]
			warnings.append(f"{len(foreign)} steps skipped, their events are not in this world: {', '.join(sorted(set(foreign)))}")
	return steps, warnings


def _mine(item: dict, world: World) -> bool:
	"""A world is known by its adapter; a line that names none is taken as ours."""
	return item.get("world") is None or item["world"] == world.run.get("adapter")


def records(path, key: str, world: World) -> list[dict]:
	"""Lines of this world's log that hold this key instead of a journey step."""
	found = []
	for line in Path(path).read_text(encoding="utf-8").splitlines():
		try:
			item = json.loads(line)
		except json.JSONDecodeError:
			continue
		if isinstance(item, dict) and key in item and _mine(item, world):
			found.append(item)
	return found


def shortest_findings(path, world: World) -> list[dict]:
	"""What the last run found, one per distinct problem, each with its shortest story and that story's number."""
	shortest = {}
	for item in records(path, "finding", world):
		text = item["finding"]
		problem = text.split("\n", 1)[0]
		if problem not in shortest or text.count(" -> ") < shortest[problem]["finding"].count(" -> "):
			shortest[problem] = item
	return list(shortest.values())


def read_findings(path, world: World) -> list[str]:
	return [item["finding"] for item in shortest_findings(path, world)]


def unfinished(path, world: World) -> dict | None:
	"""The step during which the run ended, when a hanging step could not be interrupted."""
	lines = [line for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]
	try:
		last = json.loads(lines[-1]) if lines else {}
	except json.JSONDecodeError:
		return None
	return last if "begin" in last and _mine(last, world) else None


def log_finding(path, world: World, story: int, text: str) -> None:
	with open(path, "a", encoding="utf-8") as handle:
		handle.write("\n" + json.dumps({"finding": text, "story": story, "world": world.run.get("adapter")}) + "\n")


def log_mismatches(path, world: World, story: int, found: list[str]) -> None:
	"""Keep the result of a butterfly check; it replaces an earlier one of the same story."""
	with open(path, "a", encoding="utf-8") as handle:
		handle.write("\n" + json.dumps({"butterfly": found, "story": story, "world": world.run.get("adapter")}) + "\n")


def read_mismatches(path, world: World) -> list[str]:
	latest = {item["story"]: item["butterfly"] for item in records(path, "butterfly", world)}
	return [f"story {story}, {text}" for story, found in latest.items() for text in found]


def edge_of(world: World, step: Step) -> str:
	entity = world.events[step.event].entity
	return edge_id(entity, step.before.get(entity), step.event, step.params)


def report(world: World, steps: list[Step], tree: Tree) -> Coverage:
	cov = Coverage(stories=len({step.story for step in steps if step.round != "together"}))
	cov.walks = len({step.story for step in steps if step.round == "planned"})
	done, drifted, unknown, off, refused, reasons = set(), set(), set(), set(), Counter(), {}
	for step in steps:
		if step.kind not in ("step", "off"):
			continue
		edge = edge_of(world, step)
		if step.kind == "off":
			off.add(edge)
		elif any(step.after.get(key) != value for key, value in step.predicted.items()):
			cov.drift.append(step)
			drifted.add(edge)
		elif step.outcome == "done":
			done.add(edge)
		elif step.outcome in ("unknown", "crashed"):
			unknown.add(edge)
		else:
			refused[edge] += 1
			if step.reason:
				reasons.setdefault(edge, Counter())[step.reason] += 1
	left = set(tree.edges)
	cov.drifted = left & drifted
	left -= drifted
	cov.reached = left & done
	left -= done
	cov.refused = {edge: refused[edge] for edge in sorted(left & set(refused))}
	cov.reasons = {edge: [text for text, _ in reasons[edge].most_common(3)] for edge in cov.refused if edge in reasons}
	left -= set(refused)
	cov.unknown = left & unknown
	left -= unknown
	cov.off = left & off
	cov.unreached = left - off
	cov.outside = (done | drifted) - tree.edges
	looks = {(step.actor, step.event, step.outcome) for step in steps if step.kind == "look"}
	for actor, views in world.views.items():
		for view in views:
			crashed, opened = (actor, view, "crashed") in looks, (actor, view, "done") in looks
			cov.views[actor, view] = "crashed" if crashed else "opened" if opened else "never opened"
	if world.wrong_moment:
		cov.moments = _wrong_moments(world, steps, tree)
	for step in steps:
		if step.kind == "together":
			first = step.event + (json.dumps(step.params) if step.params else "")
			state = step.before.get(world.events[step.event].entity)
			cov.pairs[state, first, step.reason] = "broke" if step.outcome == "broke" else "not seen to break"
	if world.wrong_actor:
		cov.actors = _who_did_what(world, steps)
	cov.sometimes_unmet = [
		want for want in world.sometimes if not any(edge == want or edge.startswith(want + "[") for edge in done)
	]
	return cov


def _wrong_moments(world: World, steps: list[Step], tree: Tree) -> dict[tuple[str, str], str]:
	"""For each event, the reachable states of its record from which the model never allows it."""
	tried = {}
	for step in steps:
		if step.kind == "moment":
			key = (step.event, step.predicted.get(world.events[step.event].entity))
			tried[key] = "wrongly done" if step.outcome == "done" or tried.get(key) == "wrongly done" else "refused"
	found = {
		(name, state): "not tried"
		for name, event in world.events.items()
		for entity, state in sorted(tree.states)
		if entity == event.entity and state not in event.from_states
	}
	return found | tried


def _who_did_what(world: World, steps: list[Step]) -> dict[str, dict[str, str]]:
	seen = {(step.kind, step.event, step.actor, step.outcome) for step in steps}
	table = {}
	for name, event in world.events.items():
		row = table[name] = {}
		for actor in world.actors:
			if actor in event.actors:
				tried = any(("step", name, actor, outcome) in seen for outcome in ("done", "refused"))
				row[actor] = "allowed" if tried else "allowed, not tried"
			elif ("probe", name, actor, "done") in seen:
				row[actor] = "wrongly done"
			else:
				row[actor] = "refused" if ("probe", name, actor, "refused") in seen else "not tried"
	return table


def summary(cov: Coverage, tree: Tree) -> str:
	"""The honest count: what exists, and what became of it."""
	exist = f"{len(tree.edges)} branches exist" if tree.complete else f"at least {len(tree.edges)} branches exist (the model was not walked to the end)"
	return (
		f"Stories: {cov.stories} ({cov.walks} planned), attempts to shorten a failure included.\n"
		f"{exist}: {len(cov.reached)} played ({100 * len(cov.reached) // (len(tree.edges) or 1)}%), {len(cov.drifted)} drifted, "
		f"{len(cov.refused)} always refused, {len(cov.off)} switched off, {len(cov.unreached)} never tried"
		+ (f", {len(cov.unknown)} never answered." if cov.unknown else ".")
	)


def refusal(cov: Coverage, edge: str) -> str:
	why = cov.reasons.get(edge)
	return f"{edge} x{cov.refused[edge]}" + (f" ({'; '.join(why)})" if why else "")


def to_markdown(world: World, cov: Coverage, tree: Tree) -> str:
	lines = [summary(cov, tree), ""]
	for label, entries in (
		("Must happen but never did", cov.sometimes_unmet),
		("Drifted (the real state differs from the model)", sorted(cov.drifted)),
		("Always refused", [refusal(cov, edge) for edge in cov.refused]),
		("Never answered (hung, crashed or lost)", sorted(cov.unknown)),
		("Switched off by the adapter", sorted(cov.off)),
		("Never tried", sorted(cov.unreached)),
		("Played outside the tree", sorted(cov.outside)),
	):
		if entries:
			lines.append(f"{label}: " + ", ".join(entries))
	if cov.views:
		lines.append("Views: " + ", ".join(f"{view} of {actor} {what}" for (actor, view), what in cov.views.items()))
	if cov.moments:
		what = Counter(cov.moments.values())
		lines.append(
			f"Wrong moments: {len(cov.moments)} exist, {what['refused']} refused, {what['wrongly done']} wrongly done, {what['not tried']} not tried"
		)
		for label in ("wrongly done", "not tried"):
			if what[label]:
				lines.append(f"  {label}: " + ", ".join(f"{name} when {state}" for (name, state), text in cov.moments.items() if text == label))
	if cov.pairs:
		broke = [f"{one} + {two} when {state}" for (state, one, two), text in cov.pairs.items() if text == "broke"]
		lines.append(f"Two at once: {len(cov.pairs)} pairs tried, {len(broke)} broke" + (": " + ", ".join(broke) if broke else " (not seen, which is not a proof)"))
	if cov.actors:
		lines += ["", "| event | " + " | ".join(world.actors) + " |", "|---" * (len(world.actors) + 1) + "|"]
		lines += [f"| {name} | " + " | ".join(row.values()) + " |" for name, row in cov.actors.items()]
	return "\n".join(lines)
