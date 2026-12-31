"""Tries in parallel, going on after an interruption, orders by precedence, a better climb, confirmed causes, angles."""

import itertools
import json
import random
import sys
import time

import pytest

from journey_explorer import variations as v
from journey_explorer.__main__ import main


@pytest.fixture
def folder(tmp_path, monkeypatch):
	monkeypatch.chdir(tmp_path)
	return tmp_path


def write(folder, command, **run):
	d = {"options": {"n": list(range(6))}, "run": {"command": command, **run}}
	(folder / "v.yaml").write_text(json.dumps(d), encoding="utf-8")


def counting(folder):
	"""A program that notes each start and fails for n=3 as long as the file `broken` exists."""
	(folder / "tool.py").write_text(
		"import json, os, pathlib, sys\n"
		"n = json.loads(os.environ['VARIATION'])['n']\n"
		"with open('started', 'a') as f: f.write(str(n))\n"
		"if n == 3 and pathlib.Path('broken').exists(): sys.exit('no')\n",
		encoding="utf-8",
	)
	return f'"{sys.executable}" tool.py'


def started(folder):
	file = folder / "started"
	text = file.read_text() if file.exists() else ""
	file.unlink(missing_ok=True)
	return "".join(sorted(text))


# --- parallel, resume


def test_jobs_run_at_the_same_time_and_keep_the_order(folder, capsys):
	write(folder, f'"{sys.executable}" -c "import time; time.sleep(0.4)"')
	began = time.time()
	assert main(["vary", "v.yaml", "--pick", "all", "--jobs", "6", "--out", "plan.json"]) == 0
	assert time.time() - began < 1.6  # one after another: 2.4 s of sleep alone
	assert [item["choice"]["n"] for item in json.loads((folder / "plan.json").read_text())] == list(range(6))
	assert len((folder / "variations.jsonl").read_text().splitlines()) == 6


def test_resume_tries_only_what_is_missing_or_failed(folder, capsys):
	write(folder, counting(folder))
	(folder / "broken").touch()
	assert main(["vary", "v.yaml", "--pick", "all"]) == 1 and started(folder) == "012345"
	log = folder / "variations.jsonl"
	log.write_text("\n".join(log.read_text().splitlines()[:4]) + '\n{"id": "cut of', encoding="utf-8")
	(folder / "broken").unlink()
	assert main(["vary", "v.yaml", "--pick", "all", "--resume"]) == 0
	assert started(folder) == "345"
	assert "3 passes taken over from variations.jsonl" in capsys.readouterr().out
	assert main(["vary", "v.yaml", "--pick", "all", "--resume"]) == 0 and started(folder) == ""


def test_resume_notices_a_change_in_the_files_that_are_named(folder, capsys):
	write(folder, counting(folder), uses=["tool.py"])
	main(["vary", "v.yaml", "--pick", "all"])
	started(folder)
	main(["vary", "v.yaml", "--pick", "all", "--resume"])
	assert started(folder) == "" and "changes in your program are not noticed" not in capsys.readouterr().out
	(folder / "tool.py").write_text((folder / "tool.py").read_text() + "# new\n", encoding="utf-8")
	main(["vary", "v.yaml", "--pick", "all", "--resume"])
	assert started(folder) == "012345"


def test_resume_warns_when_no_files_are_named(folder, capsys):
	write(folder, counting(folder))
	main(["vary", "v.yaml", "--pick", "all"])
	main(["vary", "v.yaml", "--pick", "all", "--resume"])
	assert "changes in your program are not noticed" in capsys.readouterr().out


def test_files_that_do_not_exist_are_named(folder, capsys):
	write(folder, counting(folder), uses=["gone.py"])
	assert main(["vary", "v.yaml"]) == 1
	assert "run: uses gone.py, which does not exist" in capsys.readouterr().out


def test_a_new_run_keeps_the_last_log_aside(folder):
	write(folder, counting(folder))
	main(["vary", "v.yaml", "--pick", "all"])
	first = (folder / "variations.jsonl").read_text()
	main(["vary", "v.yaml", "--limit", "1", "--pick", "all"])
	assert (folder / "variations.jsonl.old").read_text() == first


# --- orders


def order_space(items, **extra):
	return v.from_dict({"options": {"a": [1, 2, 3], "b": [1, 2, 3], "c": [1, 2]}, "orders": {"o": list(items)}, **extra})


def test_orders_are_covered_by_what_comes_before_what():
	made = order_space("vwxyz")
	picked, impossible = v.pairs(made)
	assert len(picked) < 40 and not impossible  # every whole order with every value would be 360
	for one, two in itertools.permutations("vwxyz", 2):
		ahead = [choice for choice in picked if choice["o"].index(one) < choice["o"].index(two)]
		assert {choice["a"] for choice in ahead} == {1, 2, 3} and {choice["c"] for choice in ahead} == {1, 2}
	for item in "vwxyz":
		assert {choice["a"] for choice in picked if choice["o"][0] == item} == {1, 2, 3}
		assert {choice["a"] for choice in picked if choice["o"][-1] == item} == {1, 2, 3}
	for three in itertools.permutations("vwxyz", 3):
		assert any([item for item in choice["o"] if item in three] == list(three) for choice in picked)


def test_long_orders_are_quick():
	began = time.time()
	picked, _ = v.pairs(order_space("abcdefgh"))
	assert len(picked) < 80 and time.time() - began < 15


def test_impossible_orders_are_told_in_the_words_of_never():
	picked, impossible = v.pairs(order_space("xyz", never=[{"o": {"before": ["z", "x"]}}]))
	assert all(choice["o"].index("x") < choice["o"].index("z") for choice in picked)
	assert {"o": {"before": ["z", "x"]}, "a": 1} in impossible


def test_a_cut_pairs_plan_says_how_much_it_covers(folder, capsys):
	(folder / "v.yaml").write_text(json.dumps({"options": {name: [1, 2, 3] for name in "abcd"}}), encoding="utf-8")
	main(["vary", "v.yaml", "--limit", "4", "--list"])
	assert "groups of 2 values met: 24 of 54" in capsys.readouterr().out
	main(["vary", "v.yaml", "--list"])
	assert "groups of 2 values met: 54 of 54" in capsys.readouterr().out


# --- best


def bumpy(seed):
	"""8 options whose values have effects alone and in pairs."""
	dice = random.Random(seed)
	made = v.from_dict({"options": {f"o{n}": list(range(dice.randint(2, 5))) for n in range(8)}})
	alone = {(name, value): dice.gauss(0, 1) for name, values in made.values.items() for value in values}
	couples = [dice.sample(list(made.values), 2) for _ in range(8)]
	both = {(a, x, b, y): dice.gauss(0, 1) for a, b in couples for x in made.values[a] for y in made.values[b]}

	def score(choice):
		return sum(alone[item] for item in choice.items()) + sum(both[a, choice[a], b, choice[b]] for a, b in couples)

	return made, score


@pytest.mark.parametrize("limit", [20, 50])
def test_best_beats_random_with_few_tries(limit):
	climbed = by_luck = 0
	for seed in range(25):
		made, score = bumpy(seed)
		results, _ = v.climb(made, lambda choice: v.Result(choice, [], score(choice)), limit, seed)
		assert len(results) <= limit
		climbed += v.best_of(results).score
		by_luck += max(score(choice) for choice in v.at_random(made, limit, seed + 100))
	assert climbed > by_luck + 25  # at least 1 point per problem


def test_best_leaves_a_small_hill():
	made = v.from_dict({"options": {"a": list(range(8)), "b": list(range(8))}, "target": {"a": 0, "b": 0}})

	def score(choice):
		if choice == {"a": 5, "b": 5}:
			return 10
		return 1 if choice == {"a": 0, "b": 0} else 0

	found = [v.best_of(v.climb(made, lambda c: v.Result(c, [], score(c)), 64, seed)[0]).score for seed in range(6)]
	assert max(found) == 10


# --- confirm


def test_confirm_names_the_true_cause():
	made = v.from_dict({"options": {name: [1, 2, 3] for name in "abcdefgh"}})
	named = extra = 0
	for seed in range(20):
		dice = random.Random(seed)
		cause = {name: dice.choice([1, 2, 3]) for name in dice.sample("abcdefgh", 2)}

		def attempt(choice, cause=cause):
			return v.Result(choice, ["bad"] if cause.items() <= choice.items() else [])

		results = [attempt(choice) for choice in v.pairs(made, seed=seed)[0]]
		confirmed, more = v.confirm(made, results, attempt, 20, seed)
		named += [group for group, _ in confirmed] == [cause]
		extra += len(more)
	assert named >= 17 and extra <= 20 * 10


def test_confirm_respects_never_and_its_budget():
	made = v.from_dict({"options": {"a": [1, 2], "b": [1, 2], "c": [1, 2]}, "never": [{"a": 1, "b": 2}]})
	tried = []

	def attempt(choice):
		tried.append(choice)
		return v.Result(choice, ["bad"] if choice["a"] == 1 else [])

	results = [v.Result({"a": 1, "b": 1, "c": 1}, ["bad"]), v.Result({"a": 2, "b": 2, "c": 2}, [])]
	v.confirm(made, results, attempt, 3)
	assert len(tried) <= 3 and all(made.allows(choice) for choice in tried)


def test_cli_confirm(folder, capsys):
	(folder / "conf_checks.py").write_text("def check(c):\n    return ['bad'] if c['a'] == 2 and c['c'] == 1 else []\n", encoding="utf-8")
	(folder / "v.yaml").write_text(json.dumps({"options": {name: [1, 2, 3] for name in "abcde"}, "run": {"check": "conf_checks:check"}}), encoding="utf-8")
	assert main(["vary", "v.yaml", "--confirm", "--seed", "1"]) == 1
	out = capsys.readouterr().out
	assert "cause: a=2, c=1: confirmed" in out and "suspect" not in out
	sys.modules.pop("conf_checks")


# --- ideas


def test_every_idea_that_is_left_has_the_same_chance():
	answers = {"line": [{"text": word * 5, "probability": chance} for word, chance in (("rose", 0.1), ("mint", 0.05), ("coal", 0.01))]}
	kept = [v.from_dict({"ideas": {"line": {"ask": "x", "keep": 1}}}, answers, seed).values["line"][0] for seed in range(600)]
	assert all(150 < kept.count(word * 5) < 250 for word in ("rose", "mint", "coal"))


def test_nearly_the_same_words_count_as_one_and_are_told():
	answers = {"line": [
		{"text": "Your floor misses the bricks", "probability": 0.1},
		{"text": "Your floors miss the bricks", "probability": 0.1},
		{"text": "Grown-ups may watch", "probability": 0.1},
	]}
	made = v.from_dict({"ideas": {"line": {"ask": "x"}}}, answers)
	assert len(made.values["line"]) == 2
	assert made.notes == ['line: "Your floors miss the bricks" left out, nearly the same as "Your floor misses the bricks"']


def test_several_answer_files_are_put_together(folder, capsys):
	(folder / "v.yaml").write_text('{"ideas": {"line": {"ask": "x"}}}', encoding="utf-8")
	for name, text in (("a.json", "Sun first"), ("b.json", "Rain later")):
		(folder / name).write_text(json.dumps({"line": [{"text": text, "probability": 0.1}]}), encoding="utf-8")
	assert main(["vary", "v.yaml", "--list", "--ideas", "a.json", "--ideas", "b.json"]) == 0
	out = capsys.readouterr().out
	assert "Sun first" in out and "Rain later" in out


ANGLES = {"line": {"feeling": ["funny", "tender", "bold"], "speaker": ["the toy", "a parent"], "form": ["question", "order"]}}


def test_angles_are_asked_first_then_one_line_for_each(folder, capsys):
	(folder / "v.yaml").write_text(json.dumps({"ideas": {"line": {"ask": "A headline for a toy shop", "keep": 3}}}), encoding="utf-8")
	assert main(["ideas", "v.yaml", "--angles"]) == 0
	assert "ways in which the answers can differ" in capsys.readouterr().out
	(folder / "angles.json").write_text(json.dumps(ANGLES), encoding="utf-8")
	assert main(["ideas", "v.yaml", "--angles", "angles.json", "--count", "4", "--seed", "1"]) == 0
	out = capsys.readouterr().out
	assert "A headline for a toy shop" in out and len([line for line in out.splitlines() if "feeling=" in line]) == 4


def test_one_idea_per_angle_and_no_probability_needed():
	answers = {"line": [{"text": f"{word} {n}", "angle": n // 2} for n, word in enumerate(["sun", "moon", "tree", "river", "stone", "cloud"])]}
	for seed in range(10):
		kept = v.from_dict({"ideas": {"line": {"ask": "x", "keep": 3}}}, answers, seed).values["line"]
		assert sorted(int(text[-1]) // 2 for text in kept) == [0, 1, 2]


def test_ideas_are_told_what_is_taken_and_what_failed(folder, capsys):
	(folder / "v.yaml").write_text(json.dumps({"ideas": {"line": {"ask": "A headline"}}}), encoding="utf-8")
	(folder / "log.jsonl").write_text(
		json.dumps({"id": "1", "choice": {"line": "Good one"}, "problems": [], "score": 1}) + "\n"
		+ json.dumps({"id": "2", "choice": {"line": "Much too long"}, "problems": ["needs 3 lines"], "score": None}) + "\n", encoding="utf-8")
	assert main(["ideas", "v.yaml", "--after", "log.jsonl"]) == 0
	out = capsys.readouterr().out
	assert "Good one" in out and "Much too long (needs 3 lines)" in out and "do not repeat" in out


def test_confirm_does_not_blame_a_value_that_only_travelled_along():
	"""The toy shop ad has many causes at once. None of the confirmed ones may be innocent."""
	from examples.toyshop import ad

	from .conftest import ROOT

	answers = json.loads((ROOT / "examples/toyshop/ad_ideas.json").read_text(encoding="utf-8"))
	right = named = 0
	for seed in range(1, 11):
		made = v.load(ROOT / "examples/toyshop/ad.yaml", answers, seed)

		def attempt(choice):
			return v.Result(choice, ad.check(choice)["problems"])

		every = [attempt(choice) for choice in v.everything(made)]
		results = [attempt(choice) for choice in v.pairs(made, seed=seed)[0]]
		for cause, _ in v.confirm(made, results, attempt, 40, seed)[0]:
			named += 1
			right += all(result.problems for result in every if result.holds(cause))
	assert named >= 20 and right >= 0.9 * named, (right, named)
