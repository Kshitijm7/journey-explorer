import importlib.util
import random

import pytest

from journey_explorer import codegen, coverage, tree
from journey_explorer.coverage import KEYS, read_findings, read_log
from journey_explorer.model import apply, enabled, start


def test_generated_model_matches(world, tmp_path):
	path = codegen.generate(world, tmp_path / "gen.py", adapter="examples.toyshop.adapter:ShopAdapter")
	spec = importlib.util.spec_from_file_location("gen", path)
	gen = importlib.util.module_from_spec(spec)
	spec.loader.exec_module(gen)
	rng = random.Random(1)
	for _ in range(30):
		state = start(world)
		assert gen._start() == state
		for _ in range(8):
			moves = enabled(world, state)
			assert gen._enabled(state) == moves
			if not moves:
				break
			name, choice = rng.choice(moves)
			state = apply(world, state, name, choice)
			assert gen._apply(gen._start() | {k: v for k, v in state.items()}, name, choice) == apply(world, state, name, choice)


def test_clean_shop_passes(run_shop):
	code, out, _ = run_shop(courier="on")
	assert code == 0, out


@pytest.mark.parametrize("planned", ["on", "off"])
def test_refund_bug_found_and_shrunk(run_shop, planned):
	code, out, _ = run_shop("refund", planned=planned)
	assert code == 1
	assert "rule R2 broken" in out and 'story: win -> pay{"amount": "full"} -> cancel' in out


def test_part_pay_bug_is_drift(run_shop):
	code, out, _ = run_shop("part_pay")
	assert code == 1 and "drift after Order:placed-pay[amount=part]" in out


def test_explore_mode_collects_instead_of_failing(run_shop):
	code, out, _ = run_shop("refund", mode="explore")
	assert code == 1 and "==== FINDINGS" in out and "rule R2 broken" in out


def test_log_has_every_key(run_shop):
	_, _, log = run_shop()
	steps, warnings = read_log(log)
	assert steps and not warnings
	assert all(hasattr(steps[0], key) for key in KEYS)


def test_adapter_that_forgets_to_return_an_outcome_fails(run_shop):
	code, out, _ = run_shop(adapter="tests.adapters:NoReturn")
	assert code == 1 and "returned None" in out and 'it must return "done", "refused" or ("refused", "why")' in out


def test_refused_step_that_changed_the_system_is_drift(run_shop):
	code, out, _ = run_shop(adapter="tests.adapters:ChangesThenRefuses")
	assert code == 1 and "drift after refused Order:" in out and "-cancel: model expected vs real" in out


def test_rule_broken_before_the_first_step_is_found(run_shop):
	code, out, _ = run_shop(adapter="tests.adapters:BrokenAtTheStart")
	assert code == 1 and "rule R2 broken: ['left over from yesterday']\nstory: (start)" in out.replace("E   ", "").replace("  ", "")


def test_failure_is_written_to_the_log(run_shop, world):
	_, _, log = run_shop("refund")
	found = read_findings(log, world)
	assert found == ["rule R2 broken: ['cancelled order still holds 100']\nstory: win -> pay{\"amount\": \"full\"} -> cancel"]
	assert read_log(log, world)[1] == []


def test_explore_findings_are_written_to_the_log(run_shop, world):
	_, _, log = run_shop("refund", mode="explore")
	assert [text.splitlines()[0] for text in read_findings(log, world)] == ["rule R2 broken: ['cancelled order still holds 100']"]


@pytest.mark.parametrize("mode", ["guard", "explore"])
def test_must_happen_step_that_never_did_fails_the_run(run_shop, mode):
	code, out, _ = run_shop(mode=mode)
	assert code == 1 and "must happen but never did: Order:shipped-deliver" in out


def test_one_seed_repeats_exactly_and_another_does_not(run_shop):
	first, again, other = (run_shop(courier="on", seed=seed)[2].read_text() for seed in (5, 5, 6))
	assert first == again != other


def test_without_a_seed_the_generated_test_uses_zero(run_shop):
	assert run_shop(courier="on")[2].read_text() == run_shop(courier="on", seed=0)[2].read_text()


def test_reason_of_a_refusal_is_shown_in_coverage(run_shop, world):
	_, _, log = run_shop(adapter="tests.adapters:NoStock")
	walked = tree.walk(world)
	cov = coverage.report(world, read_log(log, world)[0], walked)
	assert cov.reasons["Order:paid-ship"] == ["no stock"]
	assert "Always refused: Order:paid-ship" in coverage.to_markdown(world, cov, walked) and "no stock" in coverage.to_markdown(world, cov, walked)


def test_only_a_refusal_may_carry_a_reason(run_shop):
	code, out, _ = run_shop(adapter="tests.adapters:OddPair")
	assert code == 1 and "returned ('done', 'all good')" in out


def test_switched_off_branch_is_logged_once_per_story(run_shop, world):
	_, _, log = run_shop()
	steps, warnings = read_log(log, world)
	off = [step for step in steps if step.kind == "off"]
	assert off and not warnings
	assert {step.event for step in off} == {"deliver"} and {step.outcome for step in off} == {"off"}
	assert len({step.story for step in off}) == len(off)
