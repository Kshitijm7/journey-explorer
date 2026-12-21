"""Which branches of the tree the real runs reached, from the generated test's journey log."""

from __future__ import annotations

import json
from collections import Counter
from dataclasses import dataclass, field
from pathlib import Path

from .model import World, edge_id
from .tree import Tree

KEYS = ("story", "i", "event", "actor", "params", "pick", "outcome", "before", "after", "predicted")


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


@dataclass
class Coverage:
	reached: set[str] = field(default_factory=set)
	refused: dict[str, int] = field(default_factory=dict)
	drift: list[Step] = field(default_factory=list)
	unreached: set[str] = field(default_factory=set)
	sometimes_unmet: list[str] = field(default_factory=list)
	stories: int = 0


def read_log(path, world: World | None = None) -> tuple[list[Step], list[str]]:
	"""Steps of the log; with a world, steps of other worlds sharing the log are left out."""
	steps, warnings = [], []
	for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
		if not line.strip():
			continue
		try:
			item = json.loads(line)
			steps.append(Step(**{key: item[key] for key in KEYS}))
		except (json.JSONDecodeError, KeyError, TypeError):
			warnings.append(f"line {number} skipped: not a complete journey step")
	if world:
		foreign = [step.event for step in steps if step.event not in world.events]
		if foreign:
			steps = [step for step in steps if step.event in world.events]
			warnings.append(f"{len(foreign)} steps skipped, their events are not in this world: {', '.join(sorted(set(foreign)))}")
	return steps, warnings


def edge_of(world: World, step: Step) -> str:
	entity = world.events[step.event].entity
	return edge_id(entity, step.before.get(entity), step.event, step.params)


def report(world: World, steps: list[Step], tree: Tree) -> Coverage:
	cov = Coverage(stories=len({step.story for step in steps}))
	refused = Counter()
	for step in steps:
		edge = edge_of(world, step)
		if step.outcome != "done":
			refused[edge] += 1
		elif all(step.after.get(key) == value for key, value in step.predicted.items()):
			cov.reached.add(edge)
		else:
			cov.drift.append(step)
	cov.refused = dict(refused)
	cov.unreached = set(tree.edges) - cov.reached
	cov.sometimes_unmet = [
		want for want in world.sometimes if not any(edge == want or edge.startswith(want + "[") for edge in cov.reached)
	]
	return cov


def to_markdown(world: World, cov: Coverage, tree: Tree) -> str:
	total = len(tree.edges) or 1
	lines = [
		f"Stories: {cov.stories}. Branches reached: {len(cov.reached)} of {len(tree.edges)} "
		f"({100 * len(cov.reached) // total}%).",
		"",
	]
	if cov.sometimes_unmet:
		lines.append("Must happen but never did: " + ", ".join(cov.sometimes_unmet))
	if cov.drift:
		lines.append(f"Drift (real state differs from the model): {len(cov.drift)} steps")
	if cov.refused:
		lines.append("Refused by the system: " + ", ".join(f"{edge} x{n}" for edge, n in sorted(cov.refused.items())))
	if cov.unreached:
		lines.append("Never reached: " + ", ".join(sorted(cov.unreached)))
	return "\n".join(lines)
