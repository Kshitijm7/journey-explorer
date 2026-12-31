"""Write a self-contained Hypothesis test into the target project. It needs only hypothesis, not this package."""

from __future__ import annotations

import pprint
from pathlib import Path

from .model import World, as_list, choices

TEMPLATE = Path(__file__).parent / "templates" / "journeys_test.py.tmpl"


def model_dict(world: World) -> dict:
	return {
		"entities": {
			name: {"initial": e.initial, "final": e.final, "created_by": e.created_by}
			for name, e in world.entities.items()
		},
		"events": {
			name: {
				"actors": e.actors,
				"entity": e.entity,
				"from": e.from_states,
				"to": e.to,
				"to_by": e.to_by,
				"creates": e.creates,
				"also": e.also,
				"twice": e.twice,
				"action": e.action,
				"wrong_moment": e.wrong_moment,
				"requires": {k: as_list(v) for k, v in e.requires.items()},
				"choices": choices(e),
			}
			for name, e in world.events.items()
		},
		"actors": world.actors,
		"system": world.system,
		"views": world.views,
		"wrong_actor": world.wrong_actor,
		"wrong_moment": world.wrong_moment,
		"together": world.together,
		"chain_events": sorted({name for chain in world.chains.values() for name in chain}),
		"sometimes": [str(want) for want in world.sometimes],
		"rules": [rule.id for rule in world.rules],
		"state_rules": [
			{"id": rule.id, "when": _lists(rule.when), "forbid": _lists(rule.forbid)}
			for rule in world.rules
			if rule.when and rule.forbid
		],
	}


def _lists(part: dict) -> dict:
	return {name: as_list(wanted) for name, wanted in part.items()}


def generate(
	world: World,
	out_path,
	adapter: str | None = None,
	mode: str = "guard",
	max_examples: int = 50,
	steps: int = 12,
	base_class: str | None = None,
) -> Path:
	adapter = adapter or world.run.get("adapter")
	if not adapter:
		raise ValueError("no adapter: pass one or set run.adapter in world.yaml")
	if mode not in ("guard", "explore"):
		raise ValueError("mode must be guard or explore")
	text = TEMPLATE.read_text(encoding="utf-8")
	for token, value in (
		("__MODEL__", pprint.pformat(model_dict(world), indent=4, width=110, sort_dicts=True)),
		("__WORLD__", repr(world.run.get("adapter"))),
		("__ADAPTER__", repr(adapter)),
		("__MODE__", repr(mode)),
		("__MAX_EXAMPLES__", str(int(max_examples))),
		("__STEPS__", str(int(steps))),
		("__LIMIT__", repr(world.step_limit)),
		("__TRIES__", str(int(world.together_tries))),
		("__WALK_ON__", str(int(world.walk_on))),
		("__CARRY__", str(int(world.carry))),
		("__BASE__", repr(base_class or world.run.get("base_class") or "unittest:TestCase")),
	):
		text = text.replace(token, value)
	out = Path(out_path)
	out.parent.mkdir(parents=True, exist_ok=True)
	out.write_text(text, encoding="utf-8")
	return out
