"""The code-to-video example: versions of a toy shop ad."""

import json
import os
import subprocess
import sys

import pytest

from examples.toyshop import ad
from journey_explorer import variations as v
from journey_explorer.__main__ import main

from .conftest import ROOT

FILE, IDEAS = ROOT / "examples" / "toyshop" / "ad.yaml", ROOT / "examples" / "toyshop" / "ad_ideas.json"
GOOD = {"format": "wide", "length": 15, "theme": "mint", "ink": "black", "scenes": ["hook", "product", "offer"], "badges": [], "headline": "Made to be dropped"}


@pytest.fixture
def space():
	return v.load(FILE, json.loads(IDEAS.read_text(encoding="utf-8")), seed=1)


def test_good_ad_passes():
	assert ad.check(GOOD)["problems"] == []


@pytest.mark.parametrize("change, problem", [
	({"ink": "white"}, "hard to see"),
	({"length": 6, "headline": "Your floor misses the bricks"}, "hook is too short to read"),
	({"format": "tall", "headline": "A very long headline about every single toy we sell"}, "room for 2"),
])
def test_each_check_can_fail(change, problem):
	assert any(problem in text for text in ad.check({**GOOD, **change})["problems"])


def test_scenes_fill_the_whole_length():
	last = ad.plan(GOOD)["scenes"][-1]
	assert last["start"] + last["seconds"] == GOOD["length"]


def test_brute_force_finds_the_colours_that_do_not_go_together(space):
	results = [ad.check(choice) for choice in v.everything(space)]
	results = [v.Result(choice, answer["problems"], answer["score"]) for choice, answer in zip(v.everything(space), results)]
	groups = [group for group, _ in v.suspects(results)]
	assert {"theme": "night", "ink": "black"} in groups and {"theme": "sunny", "ink": "white"} in groups


def test_pairs_find_the_same_colours_with_far_fewer_versions(space):
	picked, _ = v.pairs(space)
	assert len(picked) < 40 < 1000 < sum(1 for _ in v.everything(space))
	bad = {(choice["theme"], choice["ink"]) for choice in picked if any("hard to see" in text for text in ad.check(choice)["problems"])}
	assert bad == {("night", "black"), ("sunny", "white"), ("mint", "white")}


def test_a_film_is_drawn_from_the_command_line(tmp_path):
	(tmp_path / "v.json").write_text(json.dumps({**GOOD, "headline": "Salt & <pepper>"}), encoding="utf-8")
	done = subprocess.run(
		[sys.executable, "-m", "examples.toyshop.ad", str(tmp_path / "v.json"), str(tmp_path / "ad.svg")], cwd=ROOT, capture_output=True, text=True
	)
	assert done.returncode == 0, done.stderr
	film = (tmp_path / "ad.svg").read_text(encoding="utf-8")
	assert "Salt &amp; &lt;pepper&gt;" in film and film.count("<set ") == 3


def test_journeys_can_run_once_per_variation(tmp_path, monkeypatch, capsys):
	"""Surroundings times journeys: the shop is played with each combination of bugs and courier."""
	monkeypatch.chdir(ROOT)
	test, log = tmp_path / "unused.py", tmp_path / "v.jsonl"
	generated = ROOT / "examples" / "toyshop" / f"test_gen_surroundings_{os.getpid()}.py"
	program = tmp_path / "play.py"
	program.write_text(
		"import json, os, sys\nfrom journey_explorer.__main__ import main\n"
		"choice = json.loads(os.environ['VARIATION'])\n"
		"os.environ.update(SHOP_BUGS=choice['bug'], TOYSHOP_COURIER=choice['courier'])\n"
		f"sys.exit(main(['run', 'examples/toyshop/world.yaml', '--seed', '1', '--out', {str(generated)!r}, '--log', {str(tmp_path)!r} + '/' + os.environ['VARIATION_ID']]))\n",
		encoding="utf-8",
	)
	test.write_text(json.dumps({"options": {"bug": ["none", "refund"], "courier": ["on", "off"]}, "run": {"command": f'"{sys.executable}" "{program}"'}}), encoding="utf-8")
	try:
		main(["generate", "examples/toyshop/world.yaml", "--out", str(generated)])
		monkeypatch.setenv("PYTHONPATH", str(ROOT))
		assert main(["vary", str(test), "--pick", "all", "--log", str(log)]) == 1
	finally:
		generated.unlink(missing_ok=True)
	assert "1 passed, 3 failed" in capsys.readouterr().out
