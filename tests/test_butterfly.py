import os
import sys

import pytest

from journey_explorer import butterfly, codegen
from journey_explorer.coverage import Step

from .conftest import ROOT


def story():
	return [
		Step(1, 0, "win", "Salesperson", {}, 0, "done", {}, {}, {}),
		Step(1, 1, "pay", "Accounts", {"amount": "full"}, 0, "done", {}, {}, {}),
		Step(1, 2, "ship", "Picker", {}, 0, "done", {}, {}, {}),
	]


@pytest.fixture
def command(world):
	test = ROOT / "examples" / "toyshop" / f"test_bf_{os.getpid()}.py"
	codegen.generate(world, test)
	yield [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test), "-k", "replay"]
	test.unlink(missing_ok=True)


def test_flips_list_every_other_choice(world):
	assert butterfly.flips(world, story()) == [(1, {"amount": "part"})]


def test_flipped_path_predicted(world):
	path = butterfly.predict(world, story(), 1, {"amount": "part"})
	assert [state["Order"] for state in path] == ["placed", "part_paid", "part_paid"]


def test_clean_shop_has_no_mismatch(world, command, monkeypatch):
	monkeypatch.setenv("SHOP_BUGS", "")
	assert butterfly.check(world, story(), command, cwd=ROOT) == []


def test_part_pay_bug_caught_by_the_flip(world, command, monkeypatch):
	monkeypatch.setenv("SHOP_BUGS", "part_pay")
	found = butterfly.check(world, story(), command, cwd=ROOT)
	assert len(found) == 1 and "flipped to amount=part" in found[0] and "paths split at step 2" in found[0]


def story_with_a_refusal():
	steps = [*story(), Step(1, 3, "cancel", "Salesperson", {}, 0, "done", {}, {}, {})]
	steps[2].outcome = "refused"
	return steps


def test_recorded_refusal_is_expected_again(world):
	path = butterfly.predict(world, story_with_a_refusal())
	assert [state["Order"] for state in path] == ["placed", "paid", "paid", "cancelled"]


def test_recorded_refusal_does_not_carry_over_to_another_state(world):
	steps = story_with_a_refusal()
	steps[1].params = {"amount": "part"}
	path = butterfly.predict(world, steps, 1, {"amount": "full"})
	assert path[2]["Order"] == "shipped"


def test_only_real_steps_belong_to_a_story():
	off = Step(1, 3, "deliver", "Courier", {}, 0, "off", {}, {}, {}, kind="off")
	assert butterfly.story_of([*story(), off], 1) == story()
