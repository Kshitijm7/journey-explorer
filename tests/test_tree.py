import time

from journey_explorer import tree


def test_unreachable_state_found(world):
	assert ("Order", "returned") in tree.walk(world).unreachable


def test_paths_counted_fast(world):
	began = time.time()
	walked = tree.walk(world, depth=8)
	assert walked.paths > 0 and time.time() - began < 5


def test_dead_end_found(world):
	del world.events["ship"]
	world.events["cancel"].from_states = ["placed", "part_paid"]
	walked = tree.walk(world)
	assert {"Lead": "won", "Order": "paid"} in walked.dead_ends


def test_both_pay_choices_are_branches(world):
	edges = tree.walk(world).edges
	assert {"Order:placed-pay[amount=part]", "Order:placed-pay[amount=full]"} <= edges


def test_mermaid_draws_every_edge(world):
	walked = tree.walk(world)
	text = tree.to_mermaid(world, walked)
	assert text.count("-->") == len(walked.edges) and "unreachable" in text


def test_tree_finds_the_shortest_path_to_a_broken_rule(world):
	from journey_explorer.model import Rule

	world.rules.append(Rule(id="R9", text="never shipped", when={"Order": "shipped"}, forbid={"Lead": "won"}))
	walked = tree.walk(world)
	assert walked.broken == {"R9: never shipped": ["win", "pay[amount=full]", "ship"]}


def test_clean_model_breaks_nothing(world):
	assert tree.walk(world).broken == {}


def test_dead_end_has_its_path(world):
	del world.events["ship"]
	world.events["cancel"].from_states = ["placed", "part_paid"]
	walked = tree.walk(world)
	at = walked.dead_ends.index({"Lead": "won", "Order": "paid"})
	assert walked.dead_end_paths[at] == ["win", "pay[amount=full]"]
