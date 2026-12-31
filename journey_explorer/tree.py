"""The tree of every choice: walk the model until nothing new appears, count paths, find dead ends and unreachable parts."""

from __future__ import annotations

from collections import Counter, deque
from dataclasses import dataclass, field

from .model import World, apply, edge_id, enabled, start, target, violations, wrong_moments

MAX_STATES = 100_000


@dataclass
class Tree:
	depth: int
	paths: int
	edges: set[str] = field(default_factory=set)
	moves: dict[str, tuple[str, str, str, str]] = field(default_factory=dict)  # edge: entity, from, label, to
	states: set[tuple[str, str]] = field(default_factory=set)
	dead_ends: list[dict] = field(default_factory=list)
	unreachable: list[tuple[str, str]] = field(default_factory=list)
	unused_events: list[str] = field(default_factory=list)
	broken: dict[str, list[str]] = field(default_factory=dict)
	dead_end_paths: list[list[str]] = field(default_factory=list)
	stuck: list[list[str]] = field(default_factory=list)
	forbidden: set[tuple[str, str]] = field(default_factory=set)  # (event, state) that can be tried at the wrong moment
	complete: bool = True
	situations: int = 0
	not_checked: list[tuple[str, str]] = field(default_factory=list)
	events_not_checked: list[str] = field(default_factory=list)


def _key(state: dict) -> tuple:
	return tuple(sorted(state.items()))


def walk(world: World, depth: int = 8, start_state: dict | None = None, max_states: int = MAX_STATES) -> Tree:
	"""Visit every situation the model can reach. `depth` limits only the counting of paths; `max_states` stops a walk
	that grows too large, and what it did not get to is then "not checked", never "unreachable"."""
	first = start_state or start(world)
	seen = {_key(first): first}
	route = {_key(first): []}
	broken = {rule: [] for rule in violations(world, first)}
	parent, after = {_key(first): None}, {}
	edges, moved, used, complete = set(), {}, set(), True
	forbidden, queue = set(), deque([first])
	while queue:
		state = queue.popleft()
		here, following, whole = _key(state), set(), True
		if world.wrong_moment:
			forbidden |= wrong_moments(world, state)
		for event, choice in enabled(world, state):
			entity = world.events[event].entity
			edge = edge_id(entity, state[entity], event, choice)
			edges.add(edge)
			used.add(event)
			new = apply(world, state, event, choice)
			moved[edge] = (entity, state[entity], _step(event, choice), target(world.events[event], choice))
			key = _key(new)
			if key not in seen:
				if len(seen) >= max_states:
					whole = complete = False
					continue
				seen[key] = new
				parent[key] = here
				route[key] = [*route[here], _step(event, choice)]
				for rule in violations(world, new):
					broken.setdefault(rule, route[key])
				queue.append(new)
			following.add(key)
		if whole:
			after[here] = following
	dead = _dead_ends(world, seen, parent, after)

	states = {(name, value) for state in seen.values() for name, value in state.items() if value is not None}
	missing = [(name, value) for name, entity in world.entities.items() for value in entity.states if (name, value) not in states]
	unused = sorted(set(world.events) - used)
	return Tree(
		depth=depth,
		paths=_count_paths(world, first, depth),
		edges=edges,
		moves=moved,
		states=states,
		dead_ends=[seen[key] for key, _ in dead],
		unreachable=missing if complete else [],
		unused_events=unused if complete else [],
		broken=broken,
		dead_end_paths=[route[key] for key, _ in dead],
		stuck=[[f"{name}:{seen[key][name]}" for name in names] for key, names in dead],
		forbidden=forbidden,
		complete=complete,
		situations=len(seen),
		not_checked=[] if complete else missing,
		events_not_checked=[] if complete else unused,
	)


def _count_paths(world: World, first: dict, depth: int) -> int:
	"""Paths up to a depth: those that end earlier, plus those still going when it is reached."""
	ended, ways, following = 0, Counter({_key(first): 1}), {}
	for _level in range(depth):
		longer = Counter()
		for key, count in ways.items():
			if key not in following:
				state = dict(key)
				following[key] = [_key(apply(world, state, event, choice)) for event, choice in enabled(world, state)]
			if not following[key]:
				ended += count
			for new in following[key]:
				longer[new] += count
		ways = longer
	return ended + sum(ways.values())


def _step(event: str, choice: dict) -> str:
	suffix = ",".join(f"{key}={choice[key]}" for key in sorted(choice))
	return event + (f"[{suffix}]" if suffix else "")


def dead_ends(tree: Tree) -> list[tuple[str, int, dict, list[str]]]:
	"""Each kind of dead end once: which records are stuck, in how many situations, the first of them and its path."""
	found = {}
	for state, stuck, path in zip(tree.dead_ends, tree.stuck, tree.dead_end_paths, strict=True):
		name = ", ".join(stuck)
		count, first, shortest = found.get(name, (0, state, path))
		found[name] = (count + 1, *((state, path) if len(path) < len(shortest) else (first, shortest)))
	return [(name, *rest) for name, rest in found.items()]


def _dead_ends(world: World, seen: dict, parent: dict, after: dict) -> list[tuple[tuple, list[str]]]:
	"""States where an unfinished record gets stuck: nothing that can still happen moves it. A state not in `after` was not walked to the end, so its records count as movable."""
	before = {key: set() for key in seen}
	for key, following in after.items():
		for new in following:
			before[new].add(key)
	stuck = {key: [] for key in seen}
	for name, entity in world.entities.items():
		movable = {key for key in seen if key not in after or any(seen[new][name] != seen[key][name] for new in after[key])}
		queue = list(movable)
		while queue:
			for key in before[queue.pop()] - movable:
				movable.add(key)
				queue.append(key)
		for key, state in seen.items():
			if key not in movable and state[name] is not None and state[name] not in entity.final:
				stuck[key].append(name)
	out = []
	for key, names in stuck.items():
		new = [name for name in names if parent[key] is None or name not in stuck[parent[key]]]
		if new:
			out.append((key, new))
	return out


def to_json(tree: Tree) -> dict:
	return {
		"depth": tree.depth,
		"paths": tree.paths,
		"edges": sorted(tree.edges),
		"dead_ends": tree.dead_ends,
		"stuck": tree.stuck,
		"unreachable": [f"{name}:{state}" for name, state in tree.unreachable],
		"unused_events": tree.unused_events,
		"broken": tree.broken,
		"complete": tree.complete,
		"situations": tree.situations,
		"not_checked": [f"{name}:{state}" for name, state in tree.not_checked],
		"events_not_checked": tree.events_not_checked,
	}


def to_mermaid(world: World, tree: Tree) -> str:
	"""One state diagram per entity, every reached edge drawn, unreachable states dashed."""
	lines = ["flowchart LR"]
	for name, entity in world.entities.items():
		lines.append(f"  subgraph {name}")
		for state in entity.states:
			node = f"{name}_{state}"
			if (name, state) in tree.not_checked:
				lines.append(f"    {node}[/{state}: not checked/]")
			elif (name, state) in tree.unreachable:
				lines.append(f"    {node}[/{state}: unreachable/]")
			else:
				lines.append(f"    {node}([{state}])" if state in entity.final else f"    {node}[{state}]")
		lines.append("  end")
	for _edge, (entity, from_state, label, to) in sorted(tree.moves.items()):
		lines.append(f"  {entity}_{from_state} -->|{label}| {entity}_{to}")
	return "\n".join(lines)
