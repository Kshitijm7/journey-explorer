"""The world model: actors, entities with states, events, rules, and the step semantics every other part reuses."""

from __future__ import annotations

import itertools
from dataclasses import dataclass, field
from pathlib import Path

import yaml


@dataclass
class Entity:
	name: str
	states: list[str]
	initial: str
	final: list[str]
	created_by: str | None = None


@dataclass
class Event:
	name: str
	actor: str
	entity: str
	from_states: list[str]
	to: str | None = None
	to_by: dict | None = None
	params: dict[str, list] = field(default_factory=dict)
	creates: str | None = None
	also: dict[str, str] = field(default_factory=dict)
	requires: dict[str, str | list[str]] = field(default_factory=dict)


@dataclass
class Rule:
	id: str
	text: str
	ref: str | None = None
	when: dict | None = None
	forbid: dict | None = None


@dataclass
class World:
	actors: list[str]
	entities: dict[str, Entity]
	events: dict[str, Event]
	rules: list[Rule]
	sometimes: list[str] = field(default_factory=list)
	chains: dict[str, list[str]] = field(default_factory=dict)
	differs: list[dict] = field(default_factory=list)
	run: dict = field(default_factory=dict)


def load(path) -> World:
	return from_dict(yaml.safe_load(Path(path).read_text(encoding="utf-8")))


def from_dict(d: dict) -> World:
	created = {spec["creates"]: name for name, spec in (d.get("events") or {}).items() if spec.get("creates")}
	entities = {}
	for name, spec in (d.get("entities") or {}).items():
		entities[name] = Entity(
			name=name,
			states=list(spec["states"]),
			initial=spec["initial"],
			final=list(spec.get("final") or []),
			created_by=created.get(name),
		)
	events = {}
	for name, spec in (d.get("events") or {}).items():
		from_states = spec.get("from") or []
		events[name] = Event(
			name=name,
			actor=spec["actor"],
			entity=spec["entity"],
			from_states=[from_states] if isinstance(from_states, str) else list(from_states),
			to=spec.get("to"),
			to_by=spec.get("to_by"),
			params={key: list(values) for key, values in (spec.get("params") or {}).items()},
			creates=spec.get("creates"),
			also=dict(spec.get("also") or {}),
			requires=dict(spec.get("requires") or {}),
		)
	rules = [
		Rule(
			id=str(spec["id"]),
			text=spec.get("text", ""),
			ref=spec.get("ref"),
			when=spec.get("when"),
			forbid=spec.get("forbid"),
		)
		for spec in d.get("rules") or []
	]
	return World(
		actors=list(d.get("actors") or []),
		entities=entities,
		events=events,
		rules=rules,
		sometimes=list(d.get("sometimes") or []),
		chains=dict(d.get("chains") or {}),
		differs=list(d.get("differs") or []),
		run=dict(d.get("run") or {}),
	)


def problems(world: World) -> list[str]:
	"""Everything wrong with the model, one plain sentence each."""
	found = []
	for event in world.events.values():
		if event.actor not in world.actors:
			found.append(f"event {event.name}: unknown actor {event.actor}")
		entity = world.entities.get(event.entity)
		if not entity:
			found.append(f"event {event.name}: unknown entity {event.entity}")
			continue
		targets = list(_targets(event))
		if not targets:
			found.append(f"event {event.name}: needs 'to' or 'to_by'")
		for state in [*event.from_states, *targets]:
			if state not in entity.states:
				found.append(f"event {event.name}: unknown state {state} of {entity.name}")
		for name, wanted in event.requires.items():
			for state in [wanted] if isinstance(wanted, str) else wanted:
				if name not in world.entities or (state is not None and state not in world.entities[name].states):
					found.append(f"event {event.name}: requires unknown {name}: {state}")
		for name, state in event.also.items():
			if name not in world.entities:
				found.append(f"event {event.name}: also names unknown entity {name}")
			elif state not in world.entities[name].states:
				found.append(f"event {event.name}: unknown state {state} of {name}")
		if event.creates and event.creates not in world.entities:
			found.append(f"event {event.name}: creates unknown entity {event.creates}")
	for entity in world.entities.values():
		for state in [entity.initial, *entity.final]:
			if state not in entity.states:
				found.append(f"entity {entity.name}: unknown state {state}")
	for rule in world.rules:
		if not rule.ref:
			found.append(f"rule {rule.id} has no decision ref")
		for part in (rule.when or {}, rule.forbid or {}):
			for name, state in part.items():
				if name not in world.entities or state not in world.entities[name].states:
					found.append(f"rule {rule.id}: unknown {name}: {state}")
	return found


def _targets(event: Event):
	if event.to:
		yield event.to
	for mapping in (event.to_by or {}).values():
		yield from mapping.values()


def start(world: World) -> dict[str, str | None]:
	return {name: None if entity.created_by else entity.initial for name, entity in world.entities.items()}


def choices(event: Event) -> list[dict]:
	keys = sorted(event.params)
	return [dict(zip(keys, combo)) for combo in itertools.product(*(event.params[key] for key in keys))]


def enabled(world: World, state: dict) -> list[tuple[str, dict]]:
	out = []
	for name in sorted(world.events):
		event = world.events[name]
		if state.get(event.entity) in event.from_states and _meets(event.requires, state):
			out.extend((name, choice) for choice in choices(event))
	return out


def _meets(requires: dict, state: dict) -> bool:
	return all(state.get(name) in ([want] if isinstance(want, str) else want) for name, want in requires.items())


def target(event: Event, choice: dict) -> str:
	for key, mapping in (event.to_by or {}).items():
		if key in choice:
			return mapping[choice[key]]
	return event.to


def apply(world: World, state: dict, event_name: str, choice: dict) -> dict:
	event = world.events[event_name]
	new = dict(state)
	new[event.entity] = target(event, choice)
	if event.creates:
		new[event.creates] = world.entities[event.creates].initial
	for name, state in event.also.items():
		if new.get(name) is not None:
			new[name] = state
	return new


def edge_id(entity: str, from_state: str, event: str, choice: dict) -> str:
	suffix = ",".join(f"{key}={choice[key]}" for key in sorted(choice))
	return f"{entity}:{from_state}-{event}" + (f"[{suffix}]" if suffix else "")


def violations(world: World, state: dict) -> list[str]:
	"""Declarative rules broken by this state."""
	broken = []
	for rule in world.rules:
		if not rule.when or not rule.forbid:
			continue
		if all(state.get(name) == value for name, value in rule.when.items()) and all(
			state.get(name) == value for name, value in rule.forbid.items()
		):
			broken.append(f"{rule.id}: {rule.text}")
	return broken
