"""The planned round: walk to every branch nobody has played yet."""

import importlib.util
from collections import Counter

import pytest

from journey_explorer import codegen, coverage, simulate, tree
from journey_explorer.model import from_dict

from . import adapters


def world_of(moves, chains=None):
	"""One record; moves are (event, from, to)."""
	states = list(dict.fromkeys(state for _, a, b in moves for state in (a, b)))
	return from_dict({
		"actors": ["A"],
		"entities": {"X": {"states": states, "initial": states[0], "final": states[-1:]}},
		"events": {name: {"actor": "A", "entity": "X", "from": a, "to": b} for name, a, b in moves},
		"chains": chains or {},
	})


@pytest.fixture
def play(tmp_path, monkeypatch):
	"""Play a world in this process against an adapter of tests.adapters that follows the model; return its logged steps."""

	def go(world, mode="guard", steps=12, **behaviour):
		monkeypatch.setattr(simulate.ModelAdapter, "world", world, raising=False)
		for name, value in {"refuses": set(), "crashes": set(), "off": set(), "lands_wrong": set(), "calls": Counter(), **behaviour}.items():
			monkeypatch.setattr(adapters.Follows, name, value, raising=False)
		test, log = tmp_path / "planned_gen.py", tmp_path / "log.jsonl"
		log.write_text("")
		monkeypatch.setenv("JOURNEY_LOG", str(log))
		codegen.generate(world, test, adapter="tests.adapters:Follows", mode=mode, max_examples=1, steps=steps)
		spec = importlib.util.spec_from_file_location("planned_gen", test)
		module = importlib.util.module_from_spec(spec)
		spec.loader.exec_module(module)
		error = None
		try:
			module.TestJourneys("test_journeys").debug()
		except Exception as raised:
			error = raised
		stories = {}
		for step in coverage.read_log(log, world)[0]:
			if step.round == "planned" and step.kind == "step":
				stories.setdefault(step.story, []).append(step.event + ("" if step.outcome == "done" else "!"))
		return list(stories.values()), error, coverage.read_findings(log, world)

	return go


def test_every_branch_is_reached_and_random_stories_alone_miss_many():
	length = 14
	moves = [(f"go{n}", f"s{n}", f"s{n + 1}") for n in range(length)]
	moves += [(f"side{n}{way}", f"s{n}", "out") for n in range(length) for way in "ab"]
	world = world_of(moves)
	every = tree.walk(world).edges
	planned = simulate.run(world, max_examples=20, steps=20, seed=1)
	assert planned.edges == every
	alone = simulate.run(world, max_examples=20 + planned.walks, steps=20, seed=1, planned=False)
	assert alone.walks == 0 and len(alone.edges) < 0.8 * len(every)


def test_longest_way_first_and_nothing_played_twice_for_its_own_sake(play):
	walks, error, _ = play(world_of([("a", "0", "1"), ("b", "1", "2"), ("side", "1", "9"), ("c", "2", "9")]))
	assert error is None and walks == [["a", "b", "c"], ["a", "side"]]


def test_a_walk_may_be_longer_than_the_random_stories(play):
	walks, _, _ = play(world_of([(f"go{n}", str(n), str(n + 1)) for n in range(9)]), steps=2)
	assert walks == [[f"go{n}" for n in range(9)]]


DIAMOND = [("jump", "a", "c"), ("detour", "a", "b"), ("back", "b", "c"), ("end", "c", "d")]


def test_refused_on_the_way_tries_another_way(play):
	walks, _, _ = play(world_of(DIAMOND), refuses={"jump"})
	assert ["jump!"] in walks and ["detour", "back", "end"] in walks


def test_a_branch_gets_two_tries_at_most(play):
	ways = [(f"{name}{n}", a, b) for n in range(5) for name, a, b in (("in", "a", f"b{n}"), ("on", f"b{n}", "c"))]
	walks, _, _ = play(world_of([*ways, ("end", "c", "d")]), refuses={f"on{n}" for n in range(5)})
	assert not any("end" in walk for walk in walks)
	assert len(walks) <= 2 + 5


def test_switched_off_step_is_not_taken_and_another_way_is_tried(play):
	walks, _, _ = play(world_of(DIAMOND), off={"jump"})
	assert not any("jump" in walk for walk in walks) and ["detour", "back", "end"] in walks


def test_every_walk_is_cleaned_up(play):
	calls = Counter()
	play(world_of(DIAMOND), calls=calls)
	assert calls["setup"] == calls["drain"] == calls["leftovers"] == calls["teardown"] > 2


def test_crash_in_a_walk_names_its_story_and_still_cleans_up(play):
	calls = Counter()
	_, error, findings = play(world_of(DIAMOND), crashes={"end"}, calls=calls)
	assert isinstance(error, RuntimeError)
	assert findings == ["RuntimeError: end crashed\nstory: jump -> end"]
	assert calls["teardown"] == calls["setup"]


def test_explore_mode_walks_on_after_a_finding(play):
	walks, error, _ = play(world_of(DIAMOND), mode="explore", lands_wrong={"jump"})
	assert "drift after X:a-jump" in str(error) and ["detour", "back", "end"] in walks


def test_replay_does_not_play_the_journeys_again(play, monkeypatch):
	monkeypatch.setenv("JOURNEY_REPLAY", "story.jsonl")
	calls = Counter()
	play(world_of(DIAMOND), calls=calls)
	assert not calls
