"""The tree of every choice: walk the model up to a depth, count paths, find dead ends and unreachable parts."""

from __future__ import annotations

from dataclasses import dataclass, field
from functools import lru_cache

from .model import World, apply, edge_id, enabled, start, target


@dataclass
class Tree:
	depth: int
	paths: int
	edges: set[str] = field(default_factory=set)
	states: set[tuple[str, str]] = field(default_factory=set)
	dead_ends: list[dict] = field(default_factory=list)
	unreachable: list[tuple[str, str]] = field(default_factory=list)
	unused_events: list[str] = field(default_factory=list)


def _key(state: dict) -> tuple:
	return tuple(sorted(state.items()))


def walk(world: World, depth: int = 8, start_state: dict | None = None) -> Tree:
	first = start_state or start(world)
	seen = {_key(first): first}
	frontier = [first]
	edges, used, dead = set(), set(), []
	for _level in range(depth):
		nxt = []
		for state in frontier:
			moves = enabled(world, state)
			if not moves and _open(world, state):
				dead.append(state)
			for event, choice in moves:
				entity = world.events[event].entity
				edges.add(edge_id(entity, state[entity], event, choice))
				used.add(event)
				new = apply(world, state, event, choice)
				if _key(new) not in seen:
					seen[_key(new)] = new
					nxt.append(new)
		frontier = nxt
	for state in frontier:
		if not enabled(world, state) and _open(world, state):
			dead.append(state)

	states = {(name, value) for state in seen.values() for name, value in state.items() if value is not None}
	unreachable = [
		(name, value)
		for name, entity in world.entities.items()
		for value in entity.states
		if (name, value) not in states
	]

	@lru_cache(maxsize=None)
	def count(key: tuple, left: int) -> int:
		state = dict(key)
		moves = enabled(world, state)
		if left == 0 or not moves:
			return 1
		return sum(count(_key(apply(world, state, event, choice)), left - 1) for event, choice in moves)

	return Tree(
		depth=depth,
		paths=count(_key(first), depth),
		edges=edges,
		states=states,
		dead_ends=_unique(dead),
		unreachable=unreachable,
		unused_events=sorted(set(world.events) - used),
	)


def _open(world: World, state: dict) -> bool:
	return any(value is not None and value not in world.entities[name].final for name, value in state.items())


def _unique(states: list[dict]) -> list[dict]:
	out, keys = [], set()
	for state in states:
		if _key(state) not in keys:
			keys.add(_key(state))
			out.append(state)
	return out


def to_json(tree: Tree) -> dict:
	return {
		"depth": tree.depth,
		"paths": tree.paths,
		"edges": sorted(tree.edges),
		"dead_ends": tree.dead_ends,
		"unreachable": [f"{name}:{state}" for name, state in tree.unreachable],
		"unused_events": tree.unused_events,
	}


def to_mermaid(world: World, tree: Tree) -> str:
	"""One state diagram per entity, every reached edge drawn, unreachable states dashed."""
	lines = ["flowchart LR"]
	for name, entity in world.entities.items():
		lines.append(f"  subgraph {name}")
		for state in entity.states:
			node = f"{name}_{state}"
			if (name, state) in tree.unreachable:
				lines.append(f"    {node}[/{state}: unreachable/]")
			else:
				lines.append(f"    {node}([{state}])" if state in entity.final else f"    {node}[{state}]")
		lines.append("  end")
	for edge in sorted(tree.edges):
		entity, rest = edge.split(":", 1)
		from_state, label = rest.split("-", 1)
		event_name = label.split("[", 1)[0]
		event = world.events[event_name]
		choice = _parse_choice(label)
		lines.append(f"  {entity}_{from_state} -->|{label}| {entity}_{target(event, choice)}")
	return "\n".join(lines)


def _parse_choice(label: str) -> dict:
	if "[" not in label:
		return {}
	inner = label.split("[", 1)[1].rstrip("]")
	return dict(part.split("=", 1) for part in inner.split(","))
