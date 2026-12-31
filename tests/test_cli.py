"""The command line as a user meets it."""

import json
import os
import re
import sys

import pytest

from journey_explorer import butterfly, coverage, simulate
from journey_explorer.__main__ import main

from .conftest import ROOT, WORLD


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
	monkeypatch.setattr(butterfly, "replay", lambda stories, command, cwd=None: [{"states": butterfly.predict(world, story), "crashes": [], "error": None} for story in stories])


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


@pytest.fixture
def shop(tmp_path, monkeypatch):
	"""Run commands on the toy shop with its own log and test file."""
	monkeypatch.chdir(ROOT)
	test = ROOT / "examples" / "toyshop" / f"test_gen_cli_{os.getpid()}.py"
	log = tmp_path / "shop.jsonl"
	yield lambda command, *more: main([command, str(WORLD), "--out", str(test), "--log", str(log), *more])
	test.unlink(missing_ok=True)


@pytest.mark.parametrize("courier, code", [("on", 0), ("", 1)])
def test_run_prints_seed_and_counts_red_or_green(shop, capsys, monkeypatch, courier, code):
	monkeypatch.setenv("TOYSHOP_COURIER", courier)
	shop("generate")
	assert shop("run", "--seed", "7") == code
	out = capsys.readouterr().out
	assert "seed 7" in out and "11 branches exist" in out


def test_run_picks_a_seed_when_none_is_given(shop, capsys, monkeypatch):
	shop("generate")
	monkeypatch.setattr("random.randrange", lambda *args: 4321)
	shop("run")
	assert "seed 4321" in capsys.readouterr().out


def check_with(tmp_path, capsys, adapter):
	path = tmp_path / "world.yaml"
	path.write_text(WORLD.read_text(encoding="utf-8").replace("examples.toyshop.adapter:ShopAdapter", adapter), encoding="utf-8")
	assert main(["check", str(path)]) == 0
	return capsys.readouterr().out


def test_check_warns_about_a_rule_nobody_checks(tmp_path, capsys):
	assert "warning: nobody checks rule R2" in check_with(tmp_path, capsys, "tests.adapters:ForgetsARule")


def test_check_warns_when_the_adapter_does_not_list_its_rules(tmp_path, capsys):
	out = check_with(tmp_path, capsys, "tests.adapters:ListsNoRules")
	assert "warning: rules not verified: the adapter has no rules() that lists what it checks" in out


def test_check_warns_when_the_adapter_cannot_be_imported(tmp_path, capsys):
	assert "warning: rules not verified: cannot load no.such:Adapter" in check_with(tmp_path, capsys, "no.such:Adapter")


def test_check_finds_an_adapter_in_the_current_folder(tmp_path, capsys, monkeypatch):
	(tmp_path / "adapter_next_door.py").write_text("class Mine:\n\tdef rules(self):\n\t\treturn ['R2']\n", encoding="utf-8")
	monkeypatch.chdir(tmp_path)
	monkeypatch.setattr("sys.path", [path for path in sys.path if path])
	out = check_with(tmp_path, capsys, "adapter_next_door:Mine")
	assert "not verified" not in out and "nobody checks" not in out


def test_simulate_prints_how_many_stories_reached_each_branch(capsys):
	assert main(["simulate", str(WORLD), "--examples", "50", "--seed", "3"]) == 0
	out = capsys.readouterr().out
	assert "seed 3" in out and re.search(r"^ +\d+ +Order:shipped-deliver$", out, re.M)


def test_simulate_fails_when_a_must_happen_step_is_not_met(capsys):
	assert main(["simulate", str(WORLD), "--examples", "5", "--steps", "1", "--planned", "off"]) == 1
	assert "must happen but never did: Order:shipped-deliver" in capsys.readouterr().out


def test_run_plays_no_planned_round_when_told_so(shop, capsys):
	shop("generate")
	shop("run", "--seed", "1")
	assert re.search(r"\([1-9]\d* planned\)", capsys.readouterr().out)
	shop("run", "--seed", "1", "--planned", "off")
	assert "(0 planned)" in capsys.readouterr().out


def test_carry_needs_an_adapter_that_can_start_the_next_journey(tmp_path, capsys):
	path = tmp_path / "world.yaml"
	text = WORLD.read_text(encoding="utf-8").replace("examples.toyshop.adapter:ShopAdapter", "tests.adapters:CannotGoOn")
	path.write_text(text + "\ncarry: 2\nviews: {Accounts: [open_orders]}\n", encoding="utf-8")
	assert main(["check", str(path)]) == 1
	out = capsys.readouterr().out
	assert "carry: 2 needs an adapter with next_journey()" in out
	assert "warning: views are listed, but the adapter has no look()" in out


def test_same_dead_end_is_printed_once(tmp_path, capsys):
	entities = {f"R{n}": {"states": ["a", "b"], "initial": "a", "final": ["a", "b"]} for n in range(3)}
	entities["Order"] = {"states": ["open", "stuck", "done"], "initial": "open", "final": ["done"]}
	events = {f"go{n}": {"actor": "A", "entity": f"R{n}", "from": "a", "to": "b"} for n in range(3)}
	events |= {"lose": {"actor": "A", "entity": "Order", "from": "open", "to": "stuck"}, "end": {"actor": "A", "entity": "Order", "from": "open", "to": "done"}}
	path = tmp_path / "world.yaml"
	path.write_text(json.dumps({"actors": ["A"], "entities": entities, "events": events}), encoding="utf-8")
	main(["tree", str(path)])
	out = capsys.readouterr().out
	assert out.count("dead end") == 1 and "dead end: Order:stuck in 8 situations\n  shortest path: lose\n" in out
	main(["next", str(path), "--log", str(tmp_path / "none")])
	assert capsys.readouterr().out.count("dead end") <= 1


def test_rules_are_read_from_the_text_when_the_adapter_cannot_be_loaded(tmp_path, capsys, monkeypatch):
	(tmp_path / "far_adapter.py").write_text(
		"import not_installed_here\n\nclass Far:\n\tdef rules(self):\n\t\treturn ['R1']\n", encoding="utf-8")
	monkeypatch.chdir(tmp_path)
	out = check_with(tmp_path, capsys, "far_adapter:Far")
	assert "warning: nobody checks rule R2" in out and "read from its text" in out and "not verified" not in out
