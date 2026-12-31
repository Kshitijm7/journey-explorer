"""Neither green nor red without a reason."""

import re
from collections import Counter

import pytest

from journey_explorer import coverage, next as next_items, simulate, tree
from journey_explorer.__main__ import main
from journey_explorer.model import from_dict, problems

from .conftest import ROOT, WORLD


def look_at(world, log):
	walked = tree.walk(world)
	cov = coverage.report(world, coverage.read_log(log, world)[0], walked)
	return cov, coverage.to_markdown(world, cov, walked)


# --- 6. a try that was left out is no refusal


def test_step_the_adapter_leaves_out_is_not_tested(run_shop, world):
	world.sometimes, world.wrong_moment, world.wrong_actor = [], True, True
	code, out, log = run_shop(adapter="tests.adapters:NoTill", courier="on")
	assert code == 0, out
	cov, text = look_at(world, log)
	assert set(cov.skipped) == {"Order:placed-pay[amount=full]", "Order:placed-pay[amount=part]"} and not cov.refused
	assert "Not tested, left out by the adapter: Order:placed-pay[amount=full] x" in text and "(no till here)" in text
	assert cov.moments["pay", "cancelled"] == "left out" and cov.actors["pay"]["Picker"] == "left out"
	assert re.search(r"Wrong moments: \d+ exist, \d+ refused, 0 wrongly done, \d+ not tried, \d left out", text)


def test_run_says_what_was_not_tested(tmp_path, monkeypatch, capfd):
	monkeypatch.chdir(ROOT)
	path, out = tmp_path / "world.yaml", f"examples/toyshop/test_gen_till_{id(tmp_path)}.py"
	path.write_text(WORLD.read_text(encoding="utf-8").replace("examples.toyshop.adapter:ShopAdapter", "tests.adapters:NoTill"), encoding="utf-8")
	try:
		main(["generate", str(path), "--out", out])
		main(["run", str(path), "--out", out, "--log", str(tmp_path / "log.jsonl"), "--seed", "1"])
	finally:
		(ROOT / out).unlink(missing_ok=True)
	assert "Not tested, left out by the adapter: Order:placed-pay[amount=full]" in capfd.readouterr().out


# --- 7. two people, two sessions


@pytest.mark.parametrize("bugs, code", [("", 0), ("race", 1)])
def test_two_people_with_a_connection_each(run_shop, world, bugs, code):
	world.together, world.together_tries = ["pay"], 5
	got, out, log = run_shop(bugs, adapter="examples.toyshop.db_adapter:DbAdapter", courier="on")
	assert got == code, out
	assert "crashed" not in out and ("at the same moment: wrong" in out) == bool(code)


def test_whole_run_on_the_database(run_shop, world):
	world.wrong_moment = world.wrong_actor = True
	code, out, log = run_shop(adapter="examples.toyshop.db_adapter:DbAdapter", courier="on")
	assert code == 0, out
	assert len(look_at(world, log)[0].reached) == 11


def test_one_session_for_two_people_is_warned_about(run_shop, world):
	world.together, world.together_tries = ["pay"], 1
	assert "both people share one session" in run_shop(courier="on")[1]
	assert "both people share one session" in run_shop(adapter="tests.adapters:OneSession", courier="on")[1]
	assert "both people share one session" not in run_shop(adapter="examples.toyshop.db_adapter:DbAdapter", courier="on")[1]


# --- 8. one button, two events


def notes(**change):
	"""Today a note is changed at once, later the same button only asks for the change."""
	events = {
		"next_day": {"actor": "Ann", "entity": "Day", "from": "today", "to": "later"},
		"change": {"actor": "Ann", "entity": "Note", "from": "old", "to": "new", "requires": {"Day": "today"}},
		"ask": {"actor": ["Ann", "Bob"], "entity": "Note", "from": "old", "to": "asked", "requires": {"Day": "later"}},
	}
	for name in events:
		events[name] |= change.get(name, {})
	return from_dict({
		"actors": ["Ann", "Bob", "Cid"],
		"entities": {
			"Day": {"states": ["today", "later"], "initial": "today", "final": ["today", "later"]},
			"Note": {"states": ["old", "asked", "new"], "initial": "old", "final": ["old", "asked", "new"]},
		},
		"events": events, "wrong_moment": True, "wrong_actor": True,
	})


def tries(world, kind):
	steps = simulate.run(world, max_examples=60, seed=1).steps
	return {(step.event, step.actor, step.predicted["Day"], step.predicted["Note"]) for step in steps if step.kind == kind}


def test_same_button_is_not_tried_where_it_does_something_allowed():
	assert ("ask", "Ann", "today", "old") in tries(notes(), "moment")
	world = notes(change={"action": "change"}, ask={"action": "change"})
	assert problems(world) == []
	moments = tries(world, "moment")
	assert ("ask", "Ann", "today", "old") not in moments and ("change", "Ann", "later", "old") not in moments
	assert ("ask", "Ann", "today", "new") in moments and ("change", "Ann", "later", "new") in moments


def test_same_button_counts_for_the_person_who_presses_it():
	world = notes(change={"action": "change", "actor": "Bob"}, ask={"action": "change", "actor": "Ann", "requires": {}})
	probes = tries(world, "probe")  # today both are possible, each for somebody else
	assert ("change", "Ann", "today", "old") not in probes and ("ask", "Bob", "today", "old") not in probes
	assert ("change", "Cid", "today", "old") in probes


# --- 9. a repeat that changes nothing


def test_harmless_answer_at_the_wrong_moment(run_shop, world):
	world.wrong_moment = True
	assert run_shop(adapter="tests.adapters:AlreadyDone", courier="on")[0] == 1
	world.events["cancel"].wrong_moment = "same"
	code, out, log = run_shop(adapter="tests.adapters:AlreadyDone", courier="on")
	assert code == 0, out
	cov, text = look_at(world, log)
	assert cov.moments["cancel", "cancelled"] == "changed nothing" and ", 1 changed nothing" in text


def test_same_still_means_that_nothing_changes(run_shop, world):
	world.wrong_moment = True
	world.events["ship"].wrong_moment = "same"
	code, out, _ = run_shop("early_ship", courier="on")
	assert code == 1 and "ship was done at the wrong moment" in out
	assert problems(notes(ask={"wrong_moment": "never"})) == ["event ask: wrong_moment must be refused or same, not 'never'"]


# --- 10. the clock


def with_clock(**extra):
	return from_dict({
		"actors": ["Ann", "Bob", "Clock"], "system": "Clock",
		"entities": {"Order": {"states": ["open", "late", "done"], "initial": "open", "final": ["done"]}},
		"events": {
			"finish": {"actor": "Ann", "entity": "Order", "from": ["open", "late"], "to": "done"},
			"remind": {"actor": "Clock", "entity": "Order", "from": "open", "to": "late"},
		},
		"wrong_actor": True, **extra,
	})


def test_clock_does_only_its_own_events(monkeypatch):
	world = with_clock()
	assert problems(world) == []
	steps = simulate.run(world, max_examples=30, seed=1).steps
	assert {(step.event, step.actor) for step in steps if step.kind == "probe"} == {("finish", "Bob")}
	monkeypatch.setattr(simulate.ModelAdapter, "offers", lambda self, event, actor: actor == "Bob", raising=False)
	steps = simulate.run(world, max_examples=30, seed=1).steps
	assert {(step.event, step.actor) for step in steps if step.kind == "probe"} == {("finish", "Bob"), ("remind", "Bob")}
	cov = coverage.report(world, steps, tree.walk(world))
	assert cov.actors["finish"]["Clock"] == "-" and cov.actors["remind"]["Ann"] == "not offered"


def test_unknown_system_actor_is_named():
	assert problems(with_clock(system=["Clok"])) == ["system: unknown actor Clok"]


# --- 11. behind a fault


@pytest.mark.parametrize("adapter, bugs, why", [
	("tests.adapters:RefusesToPay", "", "was refused"), (None, "part_pay", "drifted"),
])
def test_what_lies_behind_a_fault_is_not_called_never_tried(run_shop, world, adapter, bugs, why):
	del world.events["cancel"]
	world.events["pay"].params = {"amount": ["part"]}
	world.events["pay"].to_by = {"amount": {"part": "part_paid"}}
	world.events["ship"].from_states = ["part_paid"]
	_, _, log = run_shop(bugs, mode="explore", adapter=adapter, courier="on")
	cov, text = look_at(world, log)
	assert cov.unreached == set()
	assert cov.behind["Order:shipped-deliver"] == ("Order:placed-pay[amount=part]", why)
	assert f"Not reached, because Order:placed-pay[amount=part] {why}: " in text and "Never tried" not in text
	items = [item.text for item in next_items.rank(world, tree.walk(world), cov)]
	assert any(text.startswith(f"not reached: Order:shipped-deliver, because Order:placed-pay[amount=part] {why}") for text in items)


def test_every_branch_still_stands_in_exactly_one_list(run_shop, world):
	_, _, log = run_shop(mode="explore", adapter="tests.adapters:RefusesToPay")
	cov, _ = look_at(world, log)
	lists = [cov.drifted, cov.reached, cov.refused, cov.unknown, cov.skipped, cov.off, cov.behind, cov.unreached]
	assert sorted(edge for each in lists for edge in each) == sorted(tree.walk(world).edges)
	assert cov.behind and not cov.unreached


# --- 15, 16, 14


def test_actor_who_never_did_an_allowed_step_is_named(run_shop, world):
	world.events["pay"].actors = ["Accounts", "Courier"]
	_, _, log = run_shop(adapter="tests.adapters:CourierRefusedToPay", courier="on")
	assert "Allowed, but never did it: pay by Courier" in look_at(world, log)[1]


def test_planned_walk_goes_on_for_a_few_steps(world):
	assert Counter(len(story) for story in planned(world))[1] >= 1
	world.walk_on = 3
	longer = planned(world)
	assert min(len(story) for story in longer) > 1 or not any(story == ["win"] for story in longer)
	assert sum(map(len, longer)) > sum(map(len, planned_without(world)))


def planned(world):
	steps = [step for step in simulate.run(world, max_examples=1, seed=1).steps if step.round == "planned" and step.kind == "step"]
	return [[step.event for step in steps if step.story == number] for number in dict.fromkeys(step.story for step in steps)]


def planned_without(world):
	before, world.walk_on = world.walk_on, 0
	try:
		return planned(world)
	finally:
		world.walk_on = before


def test_simulate_does_not_race_against_the_model(world, monkeypatch):
	world.together = list(world.events)
	assert not [step for step in simulate.run(world, max_examples=5, seed=1).steps if step.round == "together"]


def test_simulate_shows_that_it_is_alive(capfd, monkeypatch):
	monkeypatch.setattr(simulate, "PROGRESS", "0")
	main(["simulate", str(WORLD), "--examples", "5", "--seed", "1"])
	assert "story 3 of about" in capfd.readouterr().err
