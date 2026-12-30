"""Views that are opened after every step, and stories that go on with used data."""

import json
from collections import Counter

import pytest

from journey_explorer import butterfly, coverage, simulate, tree
from journey_explorer.coverage import Step
from journey_explorer.model import from_dict, problems

VIEWS = {"Accounts": ["open_orders"]}


def test_bug_that_needs_a_list_and_an_earlier_journey(run_shop, world):
	world.views, world.carry = VIEWS, 2
	code, out, log = run_shop("old_orders", courier="on")
	assert code == 1 and "view open_orders of Accounts crashed: KeyError" in out and "(next journey)" in out
	assert "view open_orders of Accounts crashed" in coverage.read_findings(log, world)[0]


@pytest.mark.parametrize("views, carry", [(VIEWS, 1), ({}, 2)])
def test_either_half_alone_misses_it(run_shop, world, views, carry):
	world.views, world.carry = views, carry
	code, out, _ = run_shop("old_orders", courier="on")
	assert code == 0, out


def test_good_shop_stays_green_with_both(run_shop, world):
	world.views, world.carry = VIEWS, 3
	code, out, log = run_shop(courier="on")
	assert code == 0, out
	steps, warnings = coverage.read_log(log, world)
	assert not warnings
	assert {step.journey for step in steps if step.kind == "step" and step.round == "random"} == {1, 2, 3}
	assert {step.journey for step in steps if step.round == "planned"} == {1}
	assert coverage.report(world, steps, tree.walk(world)).views == {("Accounts", "open_orders"): "opened"}


def test_one_journey_is_never_longer_than_the_steps(run_shop, world):
	world.carry = 2
	_, _, log = run_shop(courier="on")
	per_journey = Counter((step.story, step.journey) for step in coverage.read_log(log, world)[0] if step.kind == "step")
	assert max(per_journey.values()) <= 12


def two_journeys():
	plan = [(1, "win", {}), (1, "pay", {"amount": "full"}), (1, "cancel", {}), (2, "win", {}), (2, "pay", {"amount": "full"})]
	actors = {"win": "Salesperson", "pay": "Accounts", "cancel": "Salesperson"}
	return [Step(1, i, name, actors[name], params, 0, "done", {}, {}, {}, journey=journey) for i, (journey, name, params) in enumerate(plan)]


def test_prediction_starts_again_with_each_journey(world):
	assert [state["Order"] for state in butterfly.predict(world, two_journeys())] == ["placed", "paid", "cancelled", "placed", "paid"]


def test_butterfly_replays_a_story_of_two_journeys(shop_command, world, monkeypatch):
	world.views, world.carry = VIEWS, 2
	command = shop_command()
	assert butterfly.check(world, two_journeys(), command) == []
	monkeypatch.setenv("SHOP_BUGS", "old_orders")
	found = butterfly.check(world, two_journeys(), command)
	assert "as recorded: view open_orders of Accounts crashed: KeyError" in found[0] and "at step 4 (win)" in found[0]


def small(**extra):
	return from_dict({
		"actors": ["A"],
		"entities": {"X": {"states": ["a", "b"], "initial": "a", "final": ["b"]}},
		"events": {"go": {"actor": "A", "entity": "X", "from": "a", "to": "b"}},
		**extra,
	})


def test_views_of_an_unknown_actor_and_a_bad_carry_are_errors():
	assert problems(small(views={"B": ["list"]})) == ["views: unknown actor B"]
	for carry in (0, "two", True):
		assert problems(small(carry=carry)) == [f"carry: must be a whole number from 1, not {carry!r}"]


def test_simulate_plays_several_journeys(world):
	world.carry = 2
	result = simulate.run(world, max_examples=20, seed=1)
	assert result.failure is None and len(result.edges) == 11


def test_view_lines_do_not_count_as_foreign_steps(world, tmp_path):
	log = tmp_path / "log.jsonl"
	line = dict.fromkeys(coverage.KEYS, 0) | {"event": "open_orders", "kind": "look", "actor": "Accounts", "outcome": "done", "params": {}}
	log.write_text(json.dumps(line), encoding="utf-8")
	steps, warnings = coverage.read_log(log, world)
	assert len(steps) == 1 and not warnings and butterfly.story_of(steps, 0) == []
