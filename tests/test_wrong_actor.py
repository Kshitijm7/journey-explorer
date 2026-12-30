"""Somebody who may not do it tries it."""

import pytest

from journey_explorer import butterfly, coverage, simulate, tree
from journey_explorer.model import from_dict, problems


@pytest.fixture
def strict(world):
	world.wrong_actor = True
	return world


@pytest.mark.parametrize("planned", ["on", "off"])
def test_missing_role_check_is_found(run_shop, strict, planned):
	code, out, log = run_shop("roles", courier="on", planned=planned)
	assert code == 1 and "did cancel, which only Salesperson may do" in out
	assert "did cancel" in coverage.read_findings(log, strict)[0]


def test_shop_with_role_checks_is_green_and_the_table_shows_it(run_shop, strict):
	code, out, log = run_shop(courier="on")
	assert code == 0, out
	steps = coverage.read_log(log, strict)[0]
	walked = tree.walk(strict)
	cov = coverage.report(strict, steps, walked)
	assert cov.actors["cancel"]["Salesperson"] == "allowed" and cov.actors["cancel"]["Picker"] == "refused"
	text = coverage.to_markdown(strict, cov, walked)
	assert "| cancel | allowed | refused |" in text


def test_missing_role_check_is_not_looked_for_unless_asked(run_shop, world):
	code, out, log = run_shop("roles", courier="on")
	assert code == 0, out
	steps = coverage.read_log(log, world)[0]
	assert not [step for step in steps if step.kind == "probe"]
	assert "| cancel |" not in coverage.to_markdown(world, coverage.report(world, steps, tree.walk(world)), tree.walk(world))


def test_explore_mode_ends_the_story_but_still_reaches_every_branch(run_shop, strict):
	code, out, log = run_shop("roles", mode="explore", courier="on")
	assert code == 1 and "did cancel" in out and "drift" not in out
	steps = coverage.read_log(log, strict)[0]
	wrong = {step.story: step.i for step in steps if step.kind == "probe" and step.outcome == "done"}
	assert wrong and not [step for step in steps if step.kind == "step" and step.i >= wrong.get(step.story, 99)]
	cov = coverage.report(strict, steps, tree.walk(strict))
	assert len(cov.reached) == 11 and "wrongly done" in cov.actors["cancel"].values()


def test_probes_are_left_out_of_branches_and_replays(run_shop, strict):
	_, _, log = run_shop(courier="on")
	steps = coverage.read_log(log, strict)[0]
	assert any(step.kind == "probe" for step in steps)
	assert all(step.kind == "step" for step in butterfly.story_of(steps, steps[0].story))
	assert coverage.report(strict, steps, tree.walk(strict)).refused == {}


def test_refused_probe_that_changed_the_system_is_a_finding(run_shop, strict):
	code, out, _ = run_shop(adapter="tests.adapters:RefusesTooLate", courier="on")
	assert code == 1 and "was refused, but changed the system" in out


def test_several_actors_may_share_an_event():
	def world_with(actor):
		return from_dict({
			"actors": ["Ann", "Bob", "Cid"],
			"entities": {"X": {"states": ["a", "b"], "initial": "a", "final": ["b"]}},
			"events": {"go": {"actor": actor, "entity": "X", "from": "a", "to": "b"}},
			"wrong_actor": True,
		})

	assert problems(world_with(["Ann", "Bbo"])) == ["event go: unknown actor Bbo"]
	assert problems(world_with([])) == ["event go: needs an actor"]
	world = world_with(["Ann", "Bob"])
	assert problems(world) == []
	assert {step.actor for step in simulate.run(world, max_examples=40, seed=1).steps if step.kind == "step"} == {"Ann", "Bob"}
	assert {step.actor for step in simulate.run(world, max_examples=40, seed=1).steps if step.kind == "probe"} == {"Cid"}
