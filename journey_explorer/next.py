"""The ranked "what to test or fix next" list."""

from __future__ import annotations

from dataclasses import dataclass

from .coverage import Coverage, edge_of, leaving_out, refusal
from .model import World, as_list
from .tree import Tree, dead_ends


@dataclass
class Item:
	priority: int
	kind: str
	text: str


def rank(
	world: World,
	tree: Tree,
	cov: Coverage | None = None,
	failures: list[str] | None = None,
	mismatches: list[str] | None = None,
) -> list[Item]:
	items = [Item(1, "fix", text.replace("\n", "; ")) for text in failures or []]
	items += [Item(1, "model", f"model breaks {rule}: {' -> '.join(path) or '(start)'}") for rule, path in tree.broken.items()]
	items += [Item(2, "fix", f"butterfly: {text}") for text in mismatches or []]
	if cov:
		first = {}
		for step in cov.drift:
			first.setdefault(edge_of(world, step), step)
		items += [Item(3, "fix", f"drift: {edge}, first in story {step.story}, step {step.i + 1}") for edge, step in first.items()]
		items += [Item(4, "test", f"must happen but never did: {want}") for want in cov.sometimes_unmet]
		items += [Item(5, "test", f"always refused: {refusal(cov, edge)}") for edge in cov.refused]
		items += [Item(5, "test", f"never answered: {edge}") for edge in sorted(cov.unknown)]
		items += [Item(5, "test", f"wrong moment not tried: {name} when {state}") for (name, state), what in cov.moments.items() if what == "not tried"]
		items += [Item(5, "test", f"not tested, left out by the adapter: {leaving_out(cov, edge)}") for edge in cov.skipped]
		items += [Item(5, "test", f"not reached: {edge}, because {fault} {why}") for edge, (fault, why) in sorted(cov.behind.items())]
		items += [Item(6, "test", f"allowed, but never did it: {who}") for who in cov.idle]
		items += [Item(5, "test", f"switched off by the adapter: {edge}") for edge in sorted(cov.off)]
		items += [Item(5, "test", f"never tried: {edge}") for edge in sorted(cov.unreached)]
	for rule in world.rules:
		watched = [*(rule.when or {}).items(), *(rule.forbid or {}).items()]
		if tree.complete and not all(any((name, state) in tree.states for state in as_list(wanted)) for name, wanted in watched):
			items.append(Item(6, "test", f"rule {rule.id} can never be broken by any path: {rule.text}"))
	items += [Item(7, "ask", f"owner question: {d.get('question', d)}") for d in world.differs]
	items += [Item(8, "model", f"unreachable state: {name}:{state}") for name, state in tree.unreachable]
	items += [Item(8, "model", f"dead end: {stuck} in {count} situations" if count > 1 else f"dead end: {stuck} in {state}") for stuck, count, state, _ in dead_ends(tree)]
	items += [Item(8, "model", f"event never possible: {name}") for name in tree.unused_events]
	if not tree.complete:
		items.append(Item(8, "model", f"the walk stopped after {tree.situations} situations; raise --max-states to check the rest"))
	return sorted(items, key=lambda item: item.priority)


def to_markdown(items: list[Item], top: int = 10) -> str:
	if not items:
		return "Nothing left: every branch reached, every rule held, no open questions."
	lines = [f"{n}. [{item.kind}] {item.text}" for n, item in enumerate(items[:top], start=1)]
	if len(items) > top:
		lines.append(f"... and {len(items) - top} more")
	return "\n".join(lines)
