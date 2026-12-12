from journey_explorer import simulate
from journey_explorer.model import Rule


def test_toyshop_model_is_clean(world):
	assert simulate.run(world, max_examples=50).failure is None


def test_broken_rule_is_shrunk(world):
	world.rules.append(Rule(id="R9", text="paid orders never have a won lead", when={"Order": "paid"}, forbid={"Lead": "won"}))
	result = simulate.run(world, max_examples=100)
	assert result.failure == [("win", {}), ("pay", {"amount": "full"})]
	assert "R9" in result.message
