"""A failure becomes a readable test of its own."""

import os
import subprocess
import sys

import pytest

from journey_explorer import keep
from journey_explorer.__main__ import main

from .conftest import ROOT, WORLD


@pytest.fixture
def kept(run_shop, world, tmp_path):
	def go(bugs, **options):
		_, _, log = run_shop(bugs, courier="on", **options)
		path = tmp_path / "test_kept.py"
		names, notes = keep.keep(world, log, path)
		return path, names, notes

	return go


def run(path, bugs=""):
	env = {**os.environ, "SHOP_BUGS": bugs, "TOYSHOP_COURIER": "on", "PYTHONPATH": str(ROOT)}
	done = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(path)], cwd=ROOT, env=env, capture_output=True, text=True)
	return done.returncode, done.stdout


@pytest.mark.parametrize("bugs, switch", [
	("refund", {}),
	("part_pay", {}),
	("roles", {"wrong_actor": True}),
	("early_ship", {"wrong_moment": True}),
	("old_orders", {"views": {"Accounts": ["open_orders"]}, "carry": 2}),
])
def test_kept_failure_is_red_with_the_bug_and_green_without(kept, world, bugs, switch):
	for name, value in switch.items():
		setattr(world, name, value)
	path, names, _ = kept(bugs)
	assert len(names) == 1
	assert run(path, bugs)[0] == 1
	code, out = run(path)
	assert code == 0, out


def test_twice_is_kept_too(kept, world):
	world.events["cancel"].twice = "same"
	path, names, _ = kept("refund_twice")
	assert run(path, "refund_twice")[0] == 1 and run(path)[0] == 0


def test_kept_test_is_easy_to_read(kept):
	path, names, _ = kept("refund")
	text = path.read_text()
	assert names == ["test_rule_r2_broken_win_pay_cancel"]
	assert 'do("pay", "Accounts", {"amount": "full"}' in text and 'assert shop.check("R2") == []' not in text
	assert "rule R2 broken" in text and len(text.splitlines()) < 60


def test_a_second_failure_is_added_and_the_same_one_is_not(kept, run_shop, world):
	path, _, _ = kept("refund")
	again, names, notes = kept("refund")
	assert names == [] and "test_rule_r2_broken_win_pay_cancel is there already" in notes
	_, names, _ = kept("part_pay")
	assert len(names) == 1 and path.read_text().count("def test_") == 2 and run(path)[0] == 0


def test_two_at_once_cannot_be_kept(kept, world):
	world.together, world.together_tries = ["pay"], 5
	path, names, notes = kept("race")
	assert names == [] and "depends on the exact moment" in notes[0]


def test_cli_keep(run_shop, tmp_path, capsys):
	_, _, log = run_shop("refund", courier="on")
	out = tmp_path / "test_kept.py"
	assert main(["keep", str(WORLD), "--log", str(log), "--out", str(out)]) == 0
	assert "kept test_rule_r2_broken_win_pay_cancel" in capsys.readouterr().out and out.exists()
