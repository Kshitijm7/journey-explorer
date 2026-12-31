"""Runs that take long: they can be cut off, stopped, split, continued, and they say how far they are."""

import json
import os
import re
import subprocess
import sys
import time

import pytest

from journey_explorer import codegen, coverage, keep, simulate, tree
from journey_explorer.__main__ import main
from journey_explorer.model import from_dict

from .conftest import ROOT, WORLD


def lines(log, key=None):
	found = [json.loads(line) for line in log.read_text(encoding="utf-8").splitlines() if line.strip()]
	return [line for line in found if key in line] if key else found


def independent(count, **extra):
	"""Records that have nothing to do with each other: 4 ** count situations."""
	events = {}
	for n in range(count):
		for event, came, to in (("one", "a", "b"), ("two", "b", "c"), ("three", "c", "d")):
			events[f"{event}{n}"] = {"actor": "Ann", "entity": f"R{n}", "from": came, "to": to}
	return from_dict({
		"actors": ["Ann"],
		"entities": {f"R{n}": {"states": ["a", "b", "c", "d"], "initial": "a", "final": ["d"]} for n in range(count)},
		"events": events, **extra,
	})


@pytest.fixture
def cut_off(world, tmp_path):
	"""Start the slow shop, kill it when the log says it is time, return the log."""

	def go(mode, when, bugs="refund", **env):
		world.sometimes = []
		test, log = ROOT / "examples" / "toyshop" / f"test_gen_cut_{os.getpid()}.py", tmp_path / "cut.jsonl"
		codegen.generate(world, test, adapter="tests.adapters:Slow", mode=mode)
		command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test)]
		env = {**os.environ, "SHOP_BUGS": bugs, "TOYSHOP_COURIER": "on", "JOURNEY_LOG": str(log), "JOURNEY_SEED": "1", **env}
		process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
		try:
			for _ in range(400):
				time.sleep(0.05)
				if log.exists() and when(log.read_text(encoding="utf-8")):
					break
			assert process.poll() is None, "the run ended before it could be cut off"
		finally:
			process.kill()
			process.wait()
			test.unlink(missing_ok=True)
		return log

	return go


# --- 1. nothing found is lost


def paid_order_cancelled(text):
	return re.search(r'"event": "cancel"[^\n]*"before": \{[^}]*"Order": "paid"[^\n]*\n[^\n]+\n[^\n]*\n[^\n]*\n', text)


def test_finding_is_in_the_log_when_the_run_is_killed(cut_off, world, tmp_path):
	log = cut_off("explore", paid_order_cancelled)
	assert [text.splitlines()[0] for text in coverage.read_findings(log, world)] == ["rule R2 broken: ['cancelled order still holds 100']"]
	assert keep.keep(world, log, tmp_path / "test_kept.py")[0] == ["test_rule_r2_broken_win_pay_cancel"]


def test_finding_is_in_the_log_when_it_is_killed_while_shrinking(cut_off, world):
	log = cut_off("guard", lambda text: text.count('"finding"') >= 3, JOURNEY_PLANNED="off")
	assert len(coverage.read_findings(log, world)) == 1


@pytest.mark.parametrize("mode", ["guard", "explore"])
@pytest.mark.parametrize("planned", ["on", "off"])
def test_a_finding_counts_once_when_the_run_ends_by_itself(run_shop, world, mode, planned):
	_, _, log = run_shop("refund", mode=mode, planned=planned, courier="on")
	assert len(coverage.read_findings(log, world)) == 1


def test_a_cut_off_run_is_recognised_and_never_green(cut_off, world, capsys):
	log = cut_off("explore", lambda text: text.count('"story_end"') >= 3, bugs="")
	ended = len(lines(log, "story_end"))
	assert coverage.how_it_ended(log, world) == [f"cut off after {ended} stories"]
	main(["coverage", str(WORLD), "--log", str(log)])
	assert f"CUT OFF AFTER {ended} STORIES" in capsys.readouterr().out.upper()


def test_a_run_that_ends_by_itself_is_not_cut_off(run_shop, world):
	assert coverage.how_it_ended(run_shop(courier="on")[2], world) == []


# --- 2. wrong moments


def test_wrong_moments_walk_only_where_something_is_open():
	world = independent(4, wrong_moment=True)
	result = simulate.run(world, max_examples=1, seed=1)
	walks = {step.story for step in result.steps if step.round == "moments"}
	tried = {(step.event, step.predicted[world.events[step.event].entity]) for step in result.steps if step.kind == "moment"}
	assert len(tried) == 36  # 12 events, 3 wrong states each
	assert 0 < len(walks) <= 40 and tree.walk(world).situations == 256


def test_switched_off_step_is_not_open_for_ever(run_shop, world):
	world.wrong_moment = True
	_, _, log = run_shop()  # without a courier
	steps = coverage.read_log(log, world)[0]
	assert len({step.story for step in steps if step.round == "moments"}) <= 8  # one for each situation at most
	cov = coverage.report(world, steps, tree.walk(world))
	assert cov.moments["deliver", "placed"] == "switched off"
	assert {state for (_, state), what in cov.moments.items() if what == "not tried"} == {"delivered"}  # nobody gets there


def test_another_situation_gets_its_turn_when_a_way_fails(run_shop, world):
	"""A paid order can be reached by paying in full, which this shop refuses, or in two parts."""
	world.wrong_moment, world.sometimes = True, []
	_, _, log = run_shop(adapter="tests.adapters:OnlyParts", courier="on")
	cov = coverage.report(world, coverage.read_log(log, world)[0], tree.walk(world))
	assert cov.moments["win", "won"] == "refused" and cov.moments["ship", "part_paid"] == "refused"


# --- 3. parts


def test_parts_are_played_alone_and_read_together(tmp_path, monkeypatch, capsys):
	monkeypatch.chdir(ROOT)
	monkeypatch.setenv("TOYSHOP_COURIER", "on")
	path, log, out = tmp_path / "world.yaml", tmp_path / "all.jsonl", f"examples/toyshop/test_gen_parts_{os.getpid()}.py"
	path.write_text(WORLD.read_text(encoding="utf-8") + "\nwrong_moment: true\ntogether: {events: [pay], tries: 2}\n", encoding="utf-8")
	run = ["run", str(path), "--out", out, "--log", str(log), "--seed", "1"]
	try:
		main(["generate", str(path), "--out", out])
		assert main([*run, "--part", "together"]) == 0  # deliver never happens here, and that is no fault of this part
		assert main([*run, "--part", "random", "--part", "moments"]) == 0
		assert main([*run, "--part", "planned"]) == 0
	finally:
		(ROOT / out).unlink(missing_ok=True)
	assert sorted(file.name for file in tmp_path.glob("*.jsonl")) == ["all.moments+random.jsonl", "all.planned.jsonl", "all.together.jsonl"]
	capsys.readouterr()
	main(["coverage", str(path), "--log", str(log)])
	out = capsys.readouterr().out
	assert "11 branches exist: 11 played" in out and "Wrong moments: 21 exist, 21 refused" in out and "Two at once: " in out
	assert "Must happen but never did" not in out and "Parts not played" not in out
	main(["coverage", str(path), "--log", str(tmp_path / "all.together.jsonl")])
	assert "Parts not played: planned, moments, random" in capsys.readouterr().out


@pytest.mark.parametrize("part, rounds", [("planned", {"planned"}), ("random", {"random"}), ("moments,random", {"moments", "random"})])
def test_part_as_environment_variable(run_shop, world, part, rounds):
	world.wrong_moment = True
	code, out, log = run_shop(courier="on", JOURNEY_PART=part)
	assert code == 0, out
	assert {step.round for step in coverage.read_log(log, world)[0]} == rounds


def test_unknown_part_is_named(run_shop):
	code, out, _ = run_shop(JOURNEY_PART="plannd")
	assert code == 1 and "unknown part plannd" in out


def test_stories_of_two_logs_do_not_mix(world, run_shop, tmp_path):
	_, _, log = run_shop(courier="on", JOURNEY_PART="planned")
	copy = tmp_path / "copy.jsonl"
	copy.write_text(log.read_text())
	alone = coverage.read_log(log, world)[0]
	both = coverage.read_log([log, copy], world)[0]
	assert len({step.story for step in both}) == 2 * len({step.story for step in alone})


# --- 4. how long, how far


def test_plan_and_progress_are_shown_although_output_is_captured(run_shop, world):
	world.wrong_moment = True
	code, out, _ = run_shop(courier="on")
	assert code == 0, out
	assert re.search(r"to play: planned 7, moments \d+, random up to 60 stories", out)
	assert re.search(r"story 1 of about \d+: planned, \d+ steps?, \d+\.\d s", out)


def test_progress_can_be_switched_off(run_shop):
	assert "story 1 of" not in run_shop(courier="on", JOURNEY_PROGRESS="off")[1]


@pytest.mark.parametrize("planned", ["on", "off"])
def test_time_limit_stops_between_two_stories_and_is_not_green(run_shop, world, planned):
	code, out, log = run_shop(adapter="tests.adapters:Slow", courier="on", planned=planned, JOURNEY_MINUTES="0.02")
	assert code == 1 and "incomplete: stopped after 0.02 minutes, not played: " in out and "random stories" in out
	assert "must happen but never did: Order" not in out
	assert coverage.how_it_ended(log, world)[0].startswith("stopped after 0.02 minutes, not played: ")
	last = lines(log, "story_end")[-1]["story_end"]
	assert last == max(step.story for step in coverage.read_log(log, world)[0])  # the last story was played to its end


def test_a_finding_is_not_hidden_by_the_time_limit(run_shop):
	code, out, _ = run_shop("refund", adapter="tests.adapters:Slow", mode="explore", courier="on", JOURNEY_MINUTES="0.03")
	assert code == 1 and "rule R2 broken" in out and "incomplete" in out


def test_teardown_runs_for_every_story(run_shop):
	_, _, log = run_shop(adapter="tests.adapters:Slow", courier="on", JOURNEY_MINUTES="0.02")
	played = {step["story"] for step in lines(log, "event")}
	assert played <= {line["story_end"] for line in lines(log, "story_end")}


def test_seconds_are_logged_and_the_slowest_steps_shown(run_shop, world):
	_, _, log = run_shop(adapter="tests.adapters:Slow", courier="on", JOURNEY_PART="planned")
	steps = [step for step in coverage.read_log(log, world)[0] if step.kind == "step"]
	assert all(0.1 <= step.seconds < 5 for step in steps)
	text = coverage.to_markdown(world, coverage.report(world, steps, tree.walk(world)), tree.walk(world))
	slowest = re.search(r"Slowest steps: (.*)", text)[1].split(", ")
	assert len(slowest) == 5 and re.match(r"\w+ 0\.1 s \(x\d+\)", slowest[0])


def test_forecast_uses_the_times_of_the_last_run(run_shop, world):
	_, _, log = run_shop(adapter="tests.adapters:Slow", courier="on", JOURNEY_PART="planned")
	times = coverage.times(coverage.read_log(log, world)[0], log, world)
	assert times["steps"]["pay"] >= 0.1
	_, out, _ = run_shop(courier="on", JOURNEY_PART="planned", JOURNEY_TIMES=json.dumps({"steps": {"pay": 60}, "step": 60, "story": 0}))
	assert re.search(r"to play: planned 7 stories, about (1\d|2\d) minutes", out)


# --- 5. resume


def test_resume_plays_only_what_is_missing(cut_off, run_shop, world, tmp_path):
	log = cut_off("explore", lambda text: text.count('"story_end"') >= 4, bugs="")
	before = coverage.read_log(log, world)[0]
	ended = {line["story_end"] for line in lines(log, "story_end")}
	(tmp_path / "journeys.jsonl").write_text(log.read_text())
	code, out, log = run_shop(mode="explore", courier="on", seed=1, again=True, JOURNEY_RESUME="1")
	assert code == 0, out
	after = coverage.read_log(log, world)[0]
	assert after[: len(before)] == before or len(after) > len(before)
	walked = tree.walk(world)
	done = coverage.report(world, [step for step in before if step.story in ended], walked).reached
	again = [step for step in after if step.round == "planned" and step.story > max(ended) + 1]
	assert coverage.report(world, after, walked).reached == walked.edges
	assert not {coverage.edge_of(world, story[-1]) for story in stories(again)} & done
	assert coverage.how_it_ended(log, world) == []


def stories(steps):
	numbers = dict.fromkeys(step.story for step in steps)
	return [[step for step in steps if step.story == number] for number in numbers]


def test_resume_keeps_what_was_found(cut_off, run_shop, world, tmp_path):
	log = cut_off("explore", paid_order_cancelled)
	(tmp_path / "journeys.jsonl").write_text(log.read_text())
	code, out, log = run_shop(mode="explore", courier="on", seed=1, again=True, JOURNEY_RESUME="1")  # no bug any more
	assert code == 1 and "rule R2 broken" in out
	assert len(coverage.read_findings(log, world)) == 1


def test_resume_of_another_model_is_refused(cut_off, run_shop, world, tmp_path):
	log = cut_off("explore", lambda text: text.count('"story_end"') >= 1, bugs="")
	(tmp_path / "journeys.jsonl").write_text(log.read_text())
	del world.events["lose"]
	code, out, _ = run_shop(mode="explore", courier="on", again=True, JOURNEY_RESUME="1")
	assert code == 1 and "the model has changed since the run that was cut off" in out


def test_random_stories_count_too(run_shop, world):
	_, _, log = run_shop(adapter="tests.adapters:Slow", courier="on", planned="off", JOURNEY_MINUTES="0.03")
	first = len({step.story for step in coverage.read_log(log, world)[0]})
	assert 0 < first < 60
	code, out, log = run_shop(courier="on", again=True, planned="off", JOURNEY_RESUME="1")
	assert code == 0, out
	assert 55 <= len({step.story for step in coverage.read_log(log, world)[0]}) <= 70
	assert coverage.how_it_ended(log, world) == []


def test_cli_resume(tmp_path, monkeypatch, capfd):
	monkeypatch.chdir(ROOT)
	monkeypatch.setenv("TOYSHOP_COURIER", "on")
	out, log = f"examples/toyshop/test_gen_resume_{os.getpid()}.py", tmp_path / "log.jsonl"
	run = ["run", str(WORLD), "--out", out, "--log", str(log)]
	try:
		main(["generate", str(WORLD), "--out", out])
		assert main([*run, "--minutes", "0.0001", "--seed", "4"]) == 1
		assert "stopped after 0.0001 minutes" in capfd.readouterr().out
		assert main([*run, "--resume"]) == 0
		assert "seed 4" in capfd.readouterr().out
		size = log.stat().st_size
		assert main([*run, "--resume"]) == 0
		assert "nothing to go on with: the last run was played to its end" in capfd.readouterr().out and log.stat().st_size == size
	finally:
		(ROOT / out).unlink(missing_ok=True)


# --- the generated test started directly, several times into one log


def test_parts_started_directly_into_one_log(run_shop, world):
	_, _, log = run_shop(courier="on", JOURNEY_PART="planned")
	first = {step.story for step in coverage.read_log(log, world)[0]}
	_, _, log = run_shop(courier="on", again=True, JOURNEY_PART="random")
	steps = coverage.read_log(log, world)[0]
	assert not first & {step.story for step in steps if step.round == "random"}
	assert coverage.parts_left(log, world) == [] and coverage.how_it_ended(log, world) == []


def test_a_later_part_does_not_hide_that_an_earlier_one_was_cut_off(cut_off, run_shop, world, tmp_path):
	log = cut_off("guard", lambda text: text.count('"finding"') >= 2, JOURNEY_PART="random")
	(tmp_path / "journeys.jsonl").write_text(log.read_text())
	_, _, log = run_shop("part_pay", courier="on", again=True, JOURNEY_PART="planned")
	assert [text.split(" after ")[0] for text in coverage.how_it_ended(log, world)] == ["random: cut off"]
	assert {text.split(":")[0] for text in coverage.read_findings(log, world)} == {"rule R2 broken", "drift after Order"}
