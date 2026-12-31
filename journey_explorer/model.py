"""The world model: actors, entities with states, events, rules, and the step semantics every other part reuses."""

from __future__ import annotations

import datetime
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
	actors: list[str]  # any of them may do it
	entity: str
	from_states: list[str]
	to: str | None = None
	to_by: dict | None = None
	params: dict[str, list] = field(default_factory=dict)
	creates: str | None = None
	also: dict[str, str | dict[str, str]] = field(default_factory=dict)  # a state, or {state before: state after}
	requires: dict[str, str | list[str]] = field(default_factory=dict)
	action: str | None = None  # the button; two events may share one
	wrong_moment: str | None = None  # refused (the default), or same: an answer that changes nothing is fine
	twice: str | None = None  # what must become of the same step done again at once: refused, or same (nothing changes)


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
	views: dict[str, list[str]] = field(default_factory=dict)
	carry: int = 1
	system: list[str] = field(default_factory=list)  # actors that are no people, such as a clock
	walk_on: int = 0  # random steps after a planned way
	wrong_actor: bool = False
	wrong_moment: bool = False
	together: list[str] = field(default_factory=list)  # events that two people may do at the same moment
	together_tries: int = 20
	step_limit: float | None = None  # seconds


def load(path) -> World:
	return from_dict(yaml.safe_load(Path(path).read_text(encoding="utf-8")))


def as_list(value) -> list:
	"""A single value may be written without brackets."""
	return list(value) if isinstance(value, (list, tuple, set, dict)) else [value]


def _plain(value):
	"""YAML reads an unquoted 2024-01-31 as a date; the log and the generated test need text."""
	if isinstance(value, dict):
		return {_plain(key): _plain(item) for key, item in value.items()}
	if isinstance(value, list):
		return [_plain(item) for item in value]
	return value.isoformat() if isinstance(value, (datetime.date, datetime.time)) else value


def from_dict(d: dict) -> World:
	d = _plain(d)
	created = {spec["creates"]: name for name, spec in (d.get("events") or {}).items() if spec.get("creates")}
	entities = {}
	for name, spec in (d.get("entities") or {}).items():
		entities[name] = Entity(
			name=name,
			states=as_list(spec["states"]),
			initial=spec["initial"],
			final=as_list(spec.get("final") or []),
			created_by=created.get(name),
		)
	events = {}
	for name, spec in (d.get("events") or {}).items():
		events[name] = Event(
			name=name,
			actors=as_list(spec["actor"]),
			entity=spec["entity"],
			from_states=as_list(spec.get("from") or []),
			to=spec.get("to"),
			to_by=spec.get("to_by"),
			params={key: as_list(values) for key, values in (spec.get("params") or {}).items()},
			creates=spec.get("creates"),
			also=dict(spec.get("also") or {}),
			requires={key: as_list(states) for key, states in (spec.get("requires") or {}).items()},
			twice=spec.get("twice"),
			action=spec.get("action"),
			wrong_moment=spec.get("wrong_moment"),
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
	together = d.get("together") or []
	tries = 20
	if isinstance(together, dict):
		together, tries = together.get("events", True), together.get("tries", 20)
	return World(
		actors=as_list(d.get("actors") or []),
		entities=entities,
		events=events,
		rules=rules,
		sometimes=as_list(d.get("sometimes") or []),
		chains={name: as_list(chain or []) for name, chain in (d.get("chains") or {}).items()},
		differs=list(d.get("differs") or []),
		run=dict(d.get("run") or {}),
		views={actor: as_list(views or []) for actor, views in (d.get("views") or {}).items()},
		carry=d.get("carry", 1),
		system=as_list(d.get("system") or []),
		walk_on=d.get("walk_on", 0),
		wrong_actor=bool(d.get("wrong_actor")),
		wrong_moment=bool(d.get("wrong_moment")),
		together=list(events) if together is True else as_list(together),
		together_tries=tries,
		step_limit=d.get("step_limit"),
	)


def problems(world: World) -> list[str]:
	"""Errors in the model, one plain sentence each."""
	found = []
	for event in world.events.values():
		if not event.actors:
			found.append(f"event {event.name}: needs an actor")
		found += [f"event {event.name}: unknown actor {actor}" for actor in event.actors if actor not in world.actors]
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
		found += _choice_problems(event)
		if event.twice not in (None, "refused", "same"):
			found.append(f"event {event.name}: twice must be refused or same, not {event.twice!r}")
		if event.wrong_moment not in (None, "refused", "same"):
			found.append(f"event {event.name}: wrong_moment must be refused or same, not {event.wrong_moment!r}")
		for name, wanted in event.requires.items():
			for state in as_list(wanted):
				if name not in world.entities or (state is not None and state not in world.entities[name].states):
					found.append(f"event {event.name}: requires unknown {name}: {state}")
		for name, state in event.also.items():
			if name not in world.entities:
				found.append(f"event {event.name}: also names unknown entity {name}")
				continue
			for each in [*state, *state.values()] if isinstance(state, dict) else [state]:
				if each not in world.entities[name].states:
					found.append(f"event {event.name}: unknown state {each} of {name}")
		if event.creates and event.creates not in world.entities:
			found.append(f"event {event.name}: creates unknown entity {event.creates}")
	for entity in world.entities.values():
		for state in [entity.initial, *entity.final]:
			if state not in entity.states:
				found.append(f"entity {entity.name}: unknown state {state}")
	for rule in world.rules:
		for part in (rule.when or {}, rule.forbid or {}):
			for name, wanted in part.items():
				for state in as_list(wanted):
					if name not in world.entities or state not in world.entities[name].states:
						found.append(f"rule {rule.id}: unknown {name}: {state}")
	found += [f"views: unknown actor {actor}" for actor in world.views if actor not in world.actors]
	found += [f"system: unknown actor {actor}" for actor in world.system if actor not in world.actors]
	if type(world.walk_on) is not int or world.walk_on < 0:
		found.append(f"walk_on: must be a whole number from 0, not {world.walk_on!r}")
	if type(world.carry) is not int or world.carry < 1:
		found.append(f"carry: must be a whole number from 1, not {world.carry!r}")
	found += [f"together: unknown event {name}" for name in world.together if name not in world.events]
	if type(world.together_tries) is not int or world.together_tries < 1:
		found.append(f"together: tries must be a whole number from 1, not {world.together_tries!r}")
	if world.step_limit is not None and (type(world.step_limit) not in (int, float) or world.step_limit <= 0):
		found.append(f"step_limit: must be a number of seconds above 0, not {world.step_limit!r}")
	for chain, names in world.chains.items():
		found += [f"chain {chain}: unknown event {name}" for name in names if name not in world.events]
	branches = set()
	for event in world.events.values():
		for state in event.from_states:
			branches.add(edge_id(event.entity, state, event.name, {}))
			branches.update(edge_id(event.entity, state, event.name, choice) for choice in choices(event))
	found += [f"sometimes: no such branch {want}" for want in world.sometimes if str(want) not in branches]
	return found


def warnings(world: World) -> list[str]:
	"""What someone should look at, though the model works without it."""
	return [f"rule {rule.id} has no decision ref" for rule in world.rules if not rule.ref]


def _choice_problems(event: Event) -> list[str]:
	"""Choices of an event that lead nowhere, or whose effect would be ignored."""
	deciding = event.to_by or {}
	if len(deciding) > 1:
		return [f"event {event.name}: to_by has several params ({', '.join(map(str, deciding))}), but only one can decide the target"]
	found = []
	for key, mapping in deciding.items():
		if key not in event.params:
			found.append(f"event {event.name}: to_by names unknown param {key}")
		for value in event.params.get(key, []):
			if value not in list(mapping):
				found.append(f"event {event.name}: to_by has no target for {key}={value}")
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
	return all(state.get(name) in as_list(want) for name, want in requires.items())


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
	for name, after in event.also.items():
		if new.get(name) is not None:
			new[name] = after.get(new[name], new[name]) if isinstance(after, dict) else after
	return new


def same_button(world: World, name: str, actor: str, allowed: list[tuple[str, dict]]) -> bool:
	"""Would this actor's try do something else that is allowed here, because two events share one button?"""
	action = world.events[name].action
	return action is not None and any(
		other != name and world.events[other].action == action and actor in world.events[other].actors for other, _ in allowed
	)


def wrong_moments(world: World, state: dict) -> set[tuple[str, str]]:
	"""(event, state of its record) for the steps that the model does not allow in this situation."""
	allowed = enabled(world, state)
	return {
		(name, state[event.entity])
		for name, event in world.events.items()
		if state.get(event.entity) is not None and not same_button(world, name, event.actors[0], allowed)
		and any((name, choice) not in allowed for choice in choices(event))
	}


def edge_id(entity: str, from_state: str, event: str, choice: dict) -> str:
	suffix = ",".join(f"{key}={choice[key]}" for key in sorted(choice))
	return f"{entity}:{from_state}-{event}" + (f"[{suffix}]" if suffix else "")


def violations(world: World, state: dict) -> list[str]:
	"""Declarative rules broken by this state."""
	broken = []
	for rule in world.rules:
		if not rule.when or not rule.forbid:
			continue
		if all(state.get(name) in as_list(wanted) for name, wanted in [*rule.when.items(), *rule.forbid.items()]):
			broken.append(f"{rule.id}: {rule.text}")
	return broken
