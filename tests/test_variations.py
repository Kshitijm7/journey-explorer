"""Variations of anything: which ones to try, trying them, and what the failures have in common."""

import itertools
import json
import sys

import pytest

from journey_explorer import variations as v
from journey_explorer.__main__ import main


def space(**extra):
	return v.from_dict({"options": {"size": ["s", "m", "l"], "colour": ["red", "blue"], "pay": ["cash", "card"]}, **extra})


def names_of(choices):
	return ["".join(str(value)[0] for value in choice.values()) for choice in choices]


# --- what exists


def test_every_combination_is_listed_once():
	found = list(v.everything(space()))
	assert len(found) == 12 == len({v.id_of(choice) for choice in found})


def test_never_leaves_combinations_out():
	found = list(v.everything(space(never=[{"size": "s", "colour": "red"}, {"pay": ["card"], "size": ["m", "l"]}])))
	assert len(found) == 12 - 2 - 4
	assert not any(choice["size"] == "s" and choice["colour"] == "red" for choice in found)


def test_orders_and_subsets_become_options():
	made = v.from_dict({"orders": {"scenes": ["a", "b", "c"]}, "subsets": {"badges": {"of": ["x", "y"], "size": [0, 1]}}})
	assert len(made.values["scenes"]) == 6 and ["b", "a", "c"] in made.values["scenes"]
	assert made.values["badges"] == [[], ["x"], ["y"]]
	assert v.from_dict({"orders": {"top": {"of": ["a", "b", "c"], "size": 2}}}).values["top"][0] == ["a", "b"]


def test_never_understands_orders_and_subsets():
	made = v.from_dict({
		"orders": {"scenes": ["hook", "product", "offer"]},
		"subsets": {"badges": {"of": ["new", "sale"], "size": [0, 1, 2]}},
		"never": [{"scenes": {"before": ["offer", "product"]}}, {"scenes": {"last": "hook"}}, {"badges": {"has": "sale"}, "scenes": {"first": "product"}}],
	})
	found = list(v.everything(made))
	assert {tuple(choice["scenes"]) for choice in found} == {("hook", "product", "offer"), ("product", "hook", "offer")}
	assert not any(choice["scenes"][0] == "product" and "sale" in choice["badges"] for choice in found)


@pytest.mark.parametrize("extra, problem", [
	({"never": [{"siz": "s"}]}, "never: unknown option siz"),
	({"never": [{"size": "xl"}]}, "never: size has no value xl"),
	({"target": {"size": "xl"}}, "target: size has no value xl"),
	({"weights": {"siz": 2}}, "weights: unknown option siz"),
	({"optoins": {}}, "unknown part: optoins"),
	({"orders": {"size": ["a", "b"]}}, "size is listed twice"),
	({"orders": {"steps": list("abcdefghij")}}, "orders: steps has more than 100000 orders; give a smaller size"),
	({"run": {"check": "a:b", "command": "x"}}, "run: give check or command, not both"),
])
def test_mistakes_are_named(extra, problem):
	with pytest.raises(v.Mistakes) as raised:
		space(**extra)
	assert raised.value.args[0] == [problem]


# --- which to pick


def test_pairs_cover_every_pair_with_few_variations():
	made = v.from_dict({"options": {name: [1, 2, 3, 4] for name in "abcdef"}})
	picked, impossible = v.pairs(made)
	assert not impossible and len(picked) <= 32 < 4**6
	for one, two in itertools.combinations("abcdef", 2):
		assert len({(choice[one], choice[two]) for choice in picked}) == 16


def test_pairs_respect_never_and_name_what_is_impossible():
	made = space(never=[{"size": "s", "colour": "red"}, {"size": "l", "pay": "card"}, {"size": "l", "pay": "cash", "colour": "red"}])
	picked, impossible = v.pairs(made)
	assert all(made.allows(choice) for choice in picked)
	assert {frozenset(pair.items()) for pair in impossible} == {
		frozenset({("size", "s"), ("colour", "red")}), frozenset({("size", "l"), ("pay", "card")}), frozenset({("size", "l"), ("colour", "red")}),
	}


def test_triples_cover_every_triple():
	picked, _ = v.pairs(space(), strength=3)
	assert len(picked) == 12


def test_nearest_starts_at_the_target_and_moves_away():
	made = space(target={"size": "m", "colour": "red", "pay": "card"}, weights={"size": 3})
	found = list(itertools.islice(v.nearest(made), 4))
	assert sorted(names_of(found)) == ["mbc", "mbc", "mrc", "mrc"] and found[0] == made.target
	assert [choice["size"] for choice in found] == ["m"] * 4


def test_nearest_equals_sorting_everything():
	made = v.from_dict({
		"options": {"length": [6, 15, 30, 60], "tone": ["calm", "loud"]},
		"orders": {"scenes": ["a", "b", "c"]},
		"subsets": {"badges": {"of": ["x", "y"], "size": [0, 1, 2]}},
		"target": {"length": 20, "tone": "loud", "scenes": ["b", "a", "c"], "badges": ["x"]},
		"never": [{"length": 15, "tone": "loud"}],
	})
	distances = [round(made.distance(choice), 9) for choice in v.nearest(made)]
	assert distances == sorted(round(made.distance(choice), 9) for choice in v.everything(made))


def test_nearest_does_not_walk_a_huge_space():
	made = v.from_dict({"options": {f"o{n}": list(range(10)) for n in range(30)}, "target": {f"o{n}": 5 for n in range(30)}})
	assert len(list(itertools.islice(v.nearest(made), 50))) == 50


def test_random_is_distinct_allowed_and_repeats_with_its_seed():
	made = space(never=[{"size": "s"}])
	picked = v.at_random(made, 5, seed=1)
	assert len({v.id_of(choice) for choice in picked}) == 5 and all(made.allows(choice) for choice in picked)
	assert picked == v.at_random(made, 5, seed=1) != v.at_random(made, 5, seed=2)
	assert len(v.at_random(made, 99, seed=1)) == 8


def test_spread_is_more_different_than_random():
	made = v.from_dict({"options": {name: list("abcd") for name in "uvwxyz"}})

	def closest(picked):
		return min(made.between(one, two) for one, two in itertools.combinations(picked, 2))

	assert closest(v.spread(made, 6, seed=1)) > closest(v.at_random(made, 6, seed=1))


def test_best_climbs_to_the_highest_score_and_says_so():
	made = v.from_dict({"options": {name: list(range(6)) for name in "abc"}, "target": {"a": 0, "b": 0, "c": 0}})
	tried = []

	def attempt(choice):
		tried.append(choice)
		return v.Result(choice, [], -sum(abs(value - 4) for value in choice.values()))

	results, finished = v.climb(made, attempt, limit=200)
	assert finished and v.best_of(results).choice == {"a": 4, "b": 4, "c": 4}
	assert len(tried) == len({v.id_of(choice) for choice in tried}) < 6**3
	assert v.climb(made, attempt, limit=5)[1] is False


def test_best_never_ends_on_a_variation_that_fails():
	made = v.from_dict({"options": {"n": [1, 2, 3]}, "target": {"n": 1}})
	results, _ = v.climb(made, lambda choice: v.Result(choice, ["too big"] if choice["n"] == 3 else [], choice["n"]), limit=9)
	assert v.best_of(results).choice == {"n": 2}


def test_only_narrows_the_options():
	assert len(list(v.everything(space().only({"size": ["s", "m"], "pay": ["card"]})))) == 4


# --- what failed


def test_suspects_name_the_smallest_common_cause():
	made = space()
	results = [v.Result(choice, ["bad"] if choice["size"] == "l" and choice["pay"] == "card" else [], None) for choice in v.everything(made)]
	assert v.suspects(results)[0] == ({"size": "l", "pay": "card"}, 2)
	assert len(v.suspects(results)) == 1


def test_no_failures_no_suspects():
	assert v.suspects([v.Result({"a": 1}, [], None)]) == []


# --- ideas


ANSWERS = {"headline": [
	{"text": "Fresh today", "probability": 0.5},
	{"text": "fresh  TODAY!", "probability": 0.04},
	{"text": "Your kettle misses you", "probability": 0.05},
	{"text": "Tea, but louder", "probability": 0.03},
	{"text": "The last quiet cup", "probability": 0.08},
]}
WANTED = {"ideas": {"headline": {"ask": "A headline for a tea shop", "keep": 2, "max_probability": 0.1}}}


def test_ideas_become_an_option():
	made = v.from_dict({"options": {"size": ["s"]}, **WANTED}, ideas=ANSWERS, seed=3)
	assert len(made.values["headline"]) == 2 and "Fresh today" not in made.values["headline"]
	assert made.values == v.from_dict({"options": {"size": ["s"]}, **WANTED}, ideas=ANSWERS, seed=3).values


def test_ideas_that_say_the_same_are_kept_once():
	wanted = {"ideas": {"headline": {"ask": "x", "keep": 9}}}
	assert len(v.from_dict(wanted, ideas=ANSWERS).values["headline"]) == 4


def test_ideas_join_the_values_you_wrote():
	made = v.from_dict({"options": {"headline": ["Tea."]}, **WANTED}, ideas=ANSWERS)
	assert made.values["headline"][0] == "Tea." and len(made.values["headline"]) == 3


@pytest.mark.parametrize("answers, problem", [
	(None, "ideas: headline needs answers; `journey-explorer ideas` prints what to ask, --ideas reads the answers"),
	({"headline": [{"text": "x"}]}, "ideas: headline: each answer needs text and a probability from 0 to 1"),
	({"headline": [{"text": "x", "probability": 0.9}]}, "ideas: headline has no answer with a probability of at most 0.1"),
])
def test_missing_or_bad_ideas_are_named(answers, problem):
	with pytest.raises(v.Mistakes) as raised:
		v.from_dict(WANTED, ideas=answers)
	assert raised.value.args[0] == [problem]


# --- the command line


@pytest.fixture
def folder(tmp_path, monkeypatch):
	monkeypatch.chdir(tmp_path)
	(tmp_path / "poster_checks.py").write_text(
		"def check(choice):\n"
		"    bad = choice['size'] == 'l' and choice['pay'] == 'card'\n"
		"    return {'problems': ['does not fit'] if bad else [], 'score': 2 if choice['colour'] == 'blue' else 1}\n"
		"def forgets(choice):\n    pass\n"
		"def crashes(choice):\n    raise RuntimeError('no paper')\n",
		encoding="utf-8",
	)
	yield tmp_path
	sys.modules.pop("poster_checks", None)


def write(folder, run):
	text = {"options": {"size": ["s", "m", "l"], "colour": ["red", "blue"], "pay": ["cash", "card"]}, "run": run}
	(folder / "v.yaml").write_text(json.dumps(text), encoding="utf-8")


def test_cli_brute_force_with_a_python_check(folder, capsys):
	write(folder, {"check": "poster_checks:check"})
	assert main(["vary", "v.yaml", "--pick", "all"]) == 1
	out = capsys.readouterr().out
	assert "12 combinations exist, 12 tried: 10 passed, 2 failed, 0 not tried." in out
	assert "does not fit" in out and "size=l, pay=card: in 2 of 2 failures and in no pass" in out
	assert len((folder / "variations.jsonl").read_text().splitlines()) == 12


def test_cli_best(folder, capsys):
	write(folder, {"check": "poster_checks:check"})
	assert main(["vary", "v.yaml", "--pick", "best", "--seed", "1"]) in (0, 1)
	assert "best: score 2" in capsys.readouterr().out


def test_cli_list_writes_the_plan_and_tries_nothing(folder, capsys):
	write(folder, {"check": "poster_checks:crashes"})
	assert main(["vary", "v.yaml", "--pick", "pairs", "--list", "--out", "plan.json"]) == 0
	plan = json.loads((folder / "plan.json").read_text())
	assert 6 <= len(plan) <= 8 and set(plan[0]) == {"id", "choice"}


@pytest.mark.parametrize("check, problem", [
	("poster_checks:forgets", "check returned None; it must return a list of problems, or {\"problems\": [...], \"score\": number}"),
	("poster_checks:crashes", "RuntimeError: no paper"),
])
def test_cli_check_that_misbehaves_is_a_failure(folder, capsys, check, problem):
	write(folder, {"check": check})
	assert main(["vary", "v.yaml", "--only", "size=s", "--only", "colour=red,blue"]) == 1
	assert problem in capsys.readouterr().out


def test_cli_command_in_any_language(folder, capsys):
	(folder / "tool.py").write_text(
		"import json, os, sys\n"
		"choice = json.load(open(sys.argv[1]))\n"
		"assert choice == json.loads(os.environ['VARIATION']) and sys.argv[2] == choice['size'] + '-' + os.environ['VARIATION_ID']\n"
		"print('working')\nprint(json.dumps({'score': 7}))\n"
		"if choice['size'] == 'l': sys.exit('paper jam')\n",
		encoding="utf-8",
	)
	write(folder, {"command": f'"{sys.executable}" tool.py {{file}} {{size}}-{{id}}'})
	assert main(["vary", "v.yaml", "--pick", "all"]) == 1
	out = capsys.readouterr().out
	assert "8 passed, 4 failed" in out and "exit 1: paper jam" in out and "best: score 7" in out


def test_cli_does_not_start_an_endless_brute_force(folder, capsys):
	(folder / "v.yaml").write_text(json.dumps({"options": {str(n): list(range(10)) for n in range(9)}}), encoding="utf-8")
	assert main(["vary", "v.yaml", "--pick", "all", "--list"]) == 1
	assert "1,000,000,000 combinations" in capsys.readouterr().out


def test_cli_ideas_prints_what_to_ask(folder, capsys):
	(folder / "v.yaml").write_text(json.dumps(WANTED), encoding="utf-8")
	assert main(["ideas", "v.yaml", "--count", "7"]) == 0
	out = capsys.readouterr().out
	assert "7 " in out and "A headline for a tea shop" in out and "probability" in out and "at most 0.1" in out


def test_cli_names_mistakes(folder, capsys):
	(folder / "v.yaml").write_text('{"optoins": {}}', encoding="utf-8")
	assert main(["vary", "v.yaml"]) == 1
	assert "unknown part: optoins" in capsys.readouterr().out


def test_no_suspects_when_everything_failed(folder, capsys):
	write(folder, {"check": "poster_checks:crashes"})
	main(["vary", "v.yaml"])
	out = capsys.readouterr().out
	assert "suspect" not in out and "everything failed, so the failures cannot be compared with a pass" in out


@pytest.mark.parametrize("d, problem", [
	({"options": ["a", "b"]}, "options: must be names with their values"),
	({"orders": {"scenes": {"size": 2}}}, "orders: scenes needs `of`, the list to choose from"),
	({"orders": {"scenes": {"of": ["a", "b"], "size": 3}}}, "scenes has no values"),
	({"options": {"a": [1]}, "never": ["a"]}, "never: each line must be names with their values, not 'a'"),
	({"options": {}}, "nothing to vary: give options, orders, subsets or ideas"),
	({"ideas": {"headline": "a headline"}}, "ideas: headline needs `ask`"),
])
def test_wrong_shapes_are_named(d, problem):
	with pytest.raises(v.Mistakes) as raised:
		v.from_dict(d)
	assert raised.value.args[0] == [problem]


def test_a_value_listed_twice_counts_once():
	assert v.from_dict({"options": {"a": [1, 1, 2]}, "orders": {"o": ["x", "x"]}}).total() == 2


def test_true_and_one_are_different_values():
	assert v.from_dict({"options": {"a": [1, True]}}).total() == 2


@pytest.mark.parametrize("score", ["high", True, float("nan")])
def test_a_score_that_is_no_number_is_a_failure(score):
	result = v._check(lambda choice: {"problems": [], "score": score}, {"a": 1})
	assert result.score is None and result.problems == [f"score must be a number, not {score!r}"]


@pytest.mark.parametrize("args, problem", [
	(["--limit", "-1"], "--limit must be 0 or more"),
	(["--strength", "0"], "--strength must be 1 or more"),
	(["--only", "size=xl"], "--only: size has no value xl"),
	(["--pick", "nearest"], "--pick nearest needs a target in the file"),
	(["--ideas", "missing.json"], "cannot read missing.json"),
])
def test_cli_wrong_arguments_are_named(folder, capsys, args, problem):
	write(folder, {"check": "poster_checks:check"})
	assert main(["vary", "v.yaml", *args]) == 1
	assert problem in capsys.readouterr().out


def test_cli_check_that_cannot_be_loaded_is_named(folder, capsys):
	write(folder, {"check": "poster_checks:nope"})
	assert main(["vary", "v.yaml"]) == 1
	assert "run: cannot load poster_checks:nope" in capsys.readouterr().out
