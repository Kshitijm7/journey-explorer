import os

from journey_explorer import simulate
from journey_explorer.model import Rule, from_dict


def test_toyshop_model_is_clean(world):
	assert simulate.run(world, max_examples=50).failure is None


def test_broken_rule_is_shrunk(world):
	world.rules.append(Rule(id="R9", text="paid orders never have a won lead", when={"Order": "paid"}, forbid={"Lead": "won"}))
	result = simulate.run(world, max_examples=100)
	assert result.failure == [("win", {}), ("pay", {"amount": "full"})]
	assert "R9" in result.message


def test_simulate_plays_the_generated_test(world):
	result = simulate.run(world, max_examples=30, steps=12, seed=1)
	assert result.failure is None and result.unmet == []
	assert result.reached["Lead:new-win"] > result.reached["Order:shipped-deliver"] > 0
	assert result == simulate.run(world, max_examples=30, steps=12, seed=1)


def line_with_exits(length):
	"""s0 -> s1 -> ... with a way out at every state but the last."""
	names = [f"s{n}" for n in range(length + 1)]
	events = {f"go{n}": {"actor": "A", "entity": "X", "from": names[n], "to": names[n + 1]} for n in range(length)}
	events |= {f"quit{n}": {"actor": "A", "entity": "X", "from": names[n], "to": "out"} for n in range(length)}
	return from_dict({
		"actors": ["A"],
		"entities": {"X": {"states": [*names, "out"], "initial": names[0], "final": [names[-1], "out"]}},
		"events": events,
		"chains": {"main": [f"go{n}" for n in range(length)]},
	})


def test_simulate_follows_the_chains():
	"""Half the steps follow a chain, so without one the end of a line with many exits is reached less often."""
	world = line_with_exits(4)

	def reached():  # one seed alone can be lucky
		return sum(simulate.run(world, max_examples=100, seed=seed, planned=False).reached.get("X:s3-go3", 0) for seed in range(1, 7))

	with_chain = reached()
	world.chains = {}
	assert with_chain > 1.3 * reached()


def test_simulate_leaves_the_environment_alone(world, monkeypatch):
	monkeypatch.setenv("JOURNEY_LOG", "mine.jsonl")
	monkeypatch.delenv("JOURNEY_SEED", raising=False)
	simulate.run(world, max_examples=5)
	assert os.environ["JOURNEY_LOG"] == "mine.jsonl" and "JOURNEY_SEED" not in os.environ


def test_rule_broken_at_the_start_has_an_empty_story(world):
	world.rules.append(Rule(id="R9", text="no new leads", when={"Lead": "new"}, forbid={"Lead": "new"}))
	result = simulate.run(world, max_examples=5)
	assert result.failure == [] and "R9" in result.message
