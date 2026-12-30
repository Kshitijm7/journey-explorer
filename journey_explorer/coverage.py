"""Which branches of the tree the real runs reached, from the generated test's journey log."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .model import World, edge_id
from .tree import Tree

KEYS = ("story", "i", "event", "actor", "params", "pick", "outcome", "before", "after", "predicted")
OPTIONAL = ("kind", "round", "reason")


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


@dataclass
class Coverage:
	"""Every branch of the tree stands in exactly one of drifted, reached, refused, off and unreached."""

	drifted: set[str] = field(default_factory=set)
	reached: set[str] = field(default_factory=set)
	refused: dict[str, int] = field(default_factory=dict)
	off: set[str] = field(default_factory=set)
	unreached: set[str] = field(default_factory=set)
	reasons: dict[str, list[str]] = field(default_factory=dict)
	outside: set[str] = field(default_factory=set)
	drift: list[Step] = field(default_factory=list)
	sometimes_unmet: list[str] = field(default_factory=list)
	stories: int = 0
	walks: int = 0


def read_log(path, world: World | None = None) -> tuple[list[Step], list[str]]:
	"""Steps of the log; with a world, steps of other worlds sharing the log are left out."""
	steps, warnings, others = [], [], []
	for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
		if not line.strip():
			continue
		try:
			item = json.loads(line)
			if "finding" in item or "butterfly" in item:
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
		foreign = [step.event for step in steps if step.event not in world.events]
		if foreign:
			steps = [step for step in steps if step.event in world.events]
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


def read_findings(path, world: World) -> list[str]:
	"""What the last run found, one per distinct problem, each with its shortest story."""
	shortest = {}
	for item in records(path, "finding", world):
		text = item["finding"]
		problem = text.split("\n", 1)[0]
		if problem not in shortest or text.count(" -> ") < shortest[problem].count(" -> "):
			shortest[problem] = text
	return list(shortest.values())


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
	cov = Coverage(stories=len({step.story for step in steps}))
	cov.walks = len({step.story for step in steps if step.round == "planned"})
	done, drifted, off, refused, reasons = set(), set(), set(), Counter(), {}
	for step in steps:
		edge = edge_of(world, step)
		if step.kind == "off":
			off.add(edge)
		elif any(step.after.get(key) != value for key, value in step.predicted.items()):
			cov.drift.append(step)
			drifted.add(edge)
		elif step.outcome == "done":
			done.add(edge)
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
	cov.off = left & off
	cov.unreached = left - off
	cov.outside = (done | drifted) - tree.edges
	cov.sometimes_unmet = [
		want for want in world.sometimes if not any(edge == want or edge.startswith(want + "[") for edge in done)
	]
	return cov


def summary(cov: Coverage, tree: Tree) -> str:
	"""The honest count: what exists, and what became of it."""
	exist = f"{len(tree.edges)} branches exist" if tree.complete else f"at least {len(tree.edges)} branches exist (the model was not walked to the end)"
	return (
		f"Stories: {cov.stories} ({cov.walks} planned), attempts to shorten a failure included.\n"
		f"{exist}: {len(cov.reached)} played ({100 * len(cov.reached) // (len(tree.edges) or 1)}%), {len(cov.drifted)} drifted, "
		f"{len(cov.refused)} always refused, {len(cov.off)} switched off, {len(cov.unreached)} never tried."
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
		("Switched off by the adapter", sorted(cov.off)),
		("Never tried", sorted(cov.unreached)),
		("Played outside the tree", sorted(cov.outside)),
	):
		if entries:
			lines.append(f"{label}: " + ", ".join(entries))
	return "\n".join(lines)
