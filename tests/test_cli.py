"""The command line as a user meets it."""

import json

import pytest

from journey_explorer import butterfly, coverage, simulate
from journey_explorer.__main__ import main

from .conftest import WORLD


@pytest.fixture
def log(tmp_path):
	"""One story: win, pay in full, ship."""
	path = tmp_path / "log.jsonl"
	states = [("new", None), ("won", "placed"), ("won", "paid"), ("won", "shipped")]
	lines = []
	for i, (event, params) in enumerate([("win", {}), ("pay", {"amount": "full"}), ("ship", {})]):
		before, after = ({"Lead": lead, "Order": order} for lead, order in states[i : i + 2])
		lines.append({"story": 1, "i": i, "event": event, "actor": "A", "params": params, "pick": 0,
			"outcome": "done", "before": before, "after": after, "predicted": after})
	path.write_text("".join(json.dumps(line) + "\n" for line in lines), encoding="utf-8")
	return path


@pytest.fixture
def perfect_system(world, monkeypatch):
	monkeypatch.setattr(butterfly, "replay", lambda story, command, cwd=None: butterfly.predict(world, story))


@pytest.mark.parametrize("story", ["0", "540"])
def test_butterfly_on_a_story_that_does_not_exist_fails(log, capsys, story):
	assert main(["butterfly", str(WORLD), "--log", str(log), "--story", story]) == 1
	assert f"no story {story} in the log" in capsys.readouterr().out


def test_butterfly_says_how_many_flips_it_skipped(log, capsys, perfect_system):
	assert main(["butterfly", str(WORLD), "--log", str(log), "--limit", "0"]) == 0
	out = capsys.readouterr().out
	assert "1 of 1 flips not checked" in out and "every single flip" not in out


def test_butterfly_with_nothing_skipped_gives_the_all_clear(log, capsys, perfect_system):
	assert main(["butterfly", str(WORLD), "--log", str(log)]) == 0
	assert "every single flip ends where the model says" in capsys.readouterr().out


def test_next_lists_failures_then_butterfly_mismatches(log, capsys, monkeypatch):
	with log.open("a", encoding="utf-8") as handle:
		handle.write(json.dumps({"finding": "rule R2 broken\nstory: win -> cancel"}) + "\n")
	monkeypatch.setattr(butterfly, "check", lambda *args, **kwargs: ["paths split at step 2"])
	assert main(["butterfly", str(WORLD), "--log", str(log)]) == 1
	capsys.readouterr()
	main(["next", str(WORLD), "--log", str(log)])
	lines = capsys.readouterr().out.splitlines()
	assert lines[:2] == ["1. [fix] rule R2 broken; story: win -> cancel", "2. [fix] butterfly: story 1, paths split at step 2"]


def test_a_later_clean_butterfly_check_replaces_the_mismatch(log, world):
	coverage.log_mismatches(log, world, 1, ["paths split at step 2"])
	coverage.log_mismatches(log, world, 1, [])
	assert coverage.read_mismatches(log, world) == []


def test_simulate_passes_on_examples(monkeypatch):
	seen = []
	monkeypatch.setattr(simulate, "run", lambda world, **kwargs: seen.append(kwargs) or simulate.SimResult())
	main(["simulate", str(WORLD), "--examples", "7"])
	main(["simulate", str(WORLD)])
	assert [kwargs["max_examples"] for kwargs in seen] == [7, 200]


def test_check_explains_a_model_too_broken_to_walk(tmp_path, capsys):
	path = tmp_path / "world.yaml"
	path.write_text(WORLD.read_text(encoding="utf-8").replace("creates: Order", "creates: Ordr"), encoding="utf-8")
	assert main(["check", str(path)]) == 1
	assert "event win: creates unknown entity Ordr" in capsys.readouterr().out


def test_tree_says_when_it_stopped_early(capsys):
	main(["tree", str(WORLD), "--max-states", "2"])
	out = capsys.readouterr().out
	assert "stopped after 2 situations" in out and "not checked" in out and "unreachable" not in out


@pytest.mark.parametrize("command", ["tree", "simulate", "generate", "run", "coverage", "next"])
def test_a_model_with_errors_is_named_not_crashed_on(tmp_path, capsys, command):
	path = tmp_path / "world.yaml"
	path.write_text(WORLD.read_text(encoding="utf-8").replace("full: paid}", "ful: paid}"), encoding="utf-8")
	assert main([command, str(path)]) == 1
	assert "event pay: to_by has no target for amount=full" in capsys.readouterr().out
