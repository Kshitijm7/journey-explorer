"""The wrong moment, the same step twice, two at once, steps that hang, and stories that leave steps out."""

import time
from collections import Counter, defaultdict

import pytest

from journey_explorer import butterfly, coverage, simulate, tree
from journey_explorer.__main__ import main
from journey_explorer.model import from_dict, problems

from .conftest import WORLD


def text_of(world, log):
	walked = tree.walk(world)
	cov = coverage.report(world, coverage.read_log(log, world)[0], walked)
	return cov, coverage.to_markdown(world, cov, walked)


# --- the wrong moment


@pytest.mark.parametrize("planned", ["on", "off"])
def test_step_at_the_wrong_moment_is_found(run_shop, world, planned):
	assert run_shop("early_ship", courier="on")[0] == 0  # nobody ever tried it
	world.wrong_moment = True
	code, out, log = run_shop("early_ship", courier="on", planned=planned)
	assert code == 1 and "ship was done at the wrong moment: the model does not allow it when Order is placed" in out
	assert "story: win -> Picker tries ship" in out


def test_every_wrong_moment_is_tried_and_counted(run_shop, world):
	world.wrong_moment = True
	code, out, log = run_shop(courier="on")
	assert code == 0, out
	cov, text = text_of(world, log)
	assert set(cov.moments.values()) == {"refused"} and ("cancel", "delivered") in cov.moments
	assert f"Wrong moments: {len(cov.moments)} exist, {len(cov.moments)} refused, 0 wrongly done, 0 not tried" in text


def test_explore_mode_finds_every_wrong_moment(run_shop, world):
	world.wrong_moment = True
	code, out, log = run_shop("early_ship,refund_twice", mode="explore", courier="on")
	cov, text = text_of(world, log)
	assert {pair for pair, what in cov.moments.items() if what == "wrongly done"} == {("ship", "placed"), ("cancel", "cancelled")}
	assert "not tried" not in set(cov.moments.values()) and len(cov.reached) == 11


# --- twice


def test_step_done_twice_that_should_count_once(run_shop, world):
	world.events["cancel"].twice = "same"
	assert run_shop(courier="on")[0] == 0
	code, out, _ = run_shop("refund_twice", courier="on")
	assert code == 1 and "rule R2 broken" in out and "cancel -> cancel again" in out


def test_second_time_must_be_refused(run_shop, world):
	world.events["cancel"].twice = "refused"
	code, out, _ = run_shop("refund_twice", courier="on")
	assert code == 1 and "cancel again was done, but the second time must be refused" in out


def test_second_time_must_change_nothing(run_shop, world):
	world.events["pay"].twice = "same"
	code, out, _ = run_shop(courier="on")  # a second part payment is taken again, so the model asks too much
	assert code == 0, out  # the state stays part_paid; only a rule on the money would see it
	world.events["ship"].twice = "same"
	assert problems(world) == []


# --- two at once


def test_two_payments_at_the_same_moment(run_shop, world):
	assert run_shop("race", courier="on")[0] == 0
	world.together, world.together_tries = ["pay", "cancel"], 10
	code, out, log = run_shop("race", courier="on")
	assert code == 1 and 'cancel and pay{"amount": "part"} at the same moment: wrong ' in out and "of 10 times" in out
	assert "at the same moment" in coverage.read_findings(log, world)[0]


def test_good_shop_stands_two_at_once(run_shop, world):
	world.together, world.together_tries = list(world.events), 5
	code, out, log = run_shop(courier="on")
	assert code == 0, out
	cov, text = text_of(world, log)
	assert cov.pairs and set(cov.pairs.values()) == {"not seen to break"}
	assert f"Two at once: {len(cov.pairs)} pairs tried, 0 broke" in text
	assert cov.stories < 100  # these short stories are not counted as stories


# --- steps that hang or never answer


@pytest.mark.parametrize("adapter", [None, "tests.adapters:NoSignals"])
def test_hanging_step_is_a_finding_with_its_story(tmp_path, monkeypatch, capfd, adapter):
	monkeypatch.setenv("SHOP_BUGS", "hang")
	monkeypatch.setenv("TOYSHOP_COURIER", "on")
	text = WORLD.read_text(encoding="utf-8") + "\nstep_limit: 0.5\n"
	if adapter:
		text = text.replace("examples.toyshop.adapter:ShopAdapter", adapter)
	path, test, log = tmp_path / "world.yaml", WORLD.parent / f"test_gen_hang_{id(tmp_path)}.py", tmp_path / "log.jsonl"
	path.write_text(text, encoding="utf-8")
	monkeypatch.chdir(WORLD.parents[2])
	try:
		main(["generate", str(path), "--out", str(test)])
		began = time.time()
		assert main(["run", str(path), "--out", str(test), "--log", str(log), "--seed", "1"]) != 0
		assert time.time() - began < 20
	finally:
		test.unlink(missing_ok=True)
	capfd.readouterr()
	main(["next", str(path), "--log", str(log)])
	first = capfd.readouterr().out.splitlines()[0]
	assert "cancel was not done after 0.5 seconds" in first and 'win -> pay{"amount": "full"} -> cancel' in first


def test_lost_answer_ends_the_story_without_blame(run_shop, world):
	world.sometimes = []
	code, out, log = run_shop(adapter="tests.adapters:Unsure", courier="on")
	assert code == 0, out
	cov, text = text_of(world, log)
	assert "Order:placed-pay[amount=full]" in cov.unknown and "never answered" in text
	steps = [step for step in coverage.read_log(log, world)[0] if step.kind == "step"]
	last = {step.story: step for step in steps}
	assert all(last[step.story] is step for step in steps if step.outcome == "unknown")


# --- stories that leave steps out


def test_some_stories_leave_steps_out(world, monkeypatch):
	"""Five part payments in a row are rare when full payment and cancelling are always possible too."""
	world.chains = {}

	def runs_with_five():
		found = 0
		for seed in range(8):
			stories = defaultdict(str)
			for step in simulate.run(world, max_examples=60, seed=seed, planned=False).steps:
				if step.kind == "step":
					stories[step.story] += step.params.get("amount", step.event) + " "
			found += any("part " * 5 in text for text in stories.values())
		return found

	mixed = runs_with_five()
	monkeypatch.setenv("JOURNEY_SWARM", "off")
	assert mixed >= 3 > runs_with_five()


# --- butterfly


def test_butterfly_starts_the_test_once(world, shop_command, monkeypatch, tmp_path):
	from .test_butterfly import story

	starts = []
	real = butterfly.subprocess.run
	monkeypatch.setattr(butterfly.subprocess, "run", lambda *args, **kwargs: starts.append(1) or real(*args, **kwargs))
	assert butterfly.check(world, story(), shop_command()) == []
	assert len(starts) == 1


def test_butterfly_reports_a_crash_and_goes_on(world, shop_command):
	from .test_butterfly import story

	world.run["adapter"] = "tests.adapters:CrashesOnPart"
	found = butterfly.check(world, story(), shop_command())
	assert found == ["step 2 (pay) flipped to amount=part: RuntimeError: no change for that, at step 2 (pay)"]


# --- the file


def test_new_parts_are_read_and_checked():
	def world_with(event=None, **extra):
		return from_dict({
			"actors": ["A"], "entities": {"X": {"states": ["a", "b"], "initial": "a", "final": ["b"]}},
			"events": {"go": {"actor": "A", "entity": "X", "from": "a", "to": "b", **(event or {})}}, **extra,
		})

	assert world_with(together=True).together == ["go"] and world_with(together="go").together == ["go"]
	made = world_with(together={"events": ["go"], "tries": 5}, wrong_moment=True, step_limit=30)
	assert (made.together_tries, made.wrong_moment, made.step_limit) == (5, True, 30) and problems(made) == []
	assert problems(world_with({"twice": "never"})) == ["event go: twice must be refused or same, not 'never'"]
	assert problems(world_with(together=["og"])) == ["together: unknown event og"]
	assert problems(world_with(together={"events": ["go"], "tries": 0})) == ["together: tries must be a whole number from 1, not 0"]
	assert problems(world_with(step_limit=-1)) == ["step_limit: must be a number of seconds above 0, not -1"]


def test_simulated_system_refuses_the_wrong_moment(world):
	world.wrong_moment, world.together = True, ["pay"]
	result = simulate.run(world, max_examples=20, seed=1)
	assert result.failure is None
	assert Counter(step.outcome for step in result.steps if step.kind == "moment").keys() == {"refused"}
