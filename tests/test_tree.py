import time

from journey_explorer import tree
from journey_explorer.model import from_dict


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


def two_records(event, **extra):
	return from_dict({
		"actors": ["A"],
		"entities": {
			"X": {"states": ["a", "b"], "initial": "a", "final": ["b"]},
			"Y": {"states": ["p", "q"], "initial": "p", "final": ["q"]},
		},
		"events": {"go": {"actor": "A", "entity": "X", "from": "a", "to": "b", **event}},
		**extra,
	})


def test_rule_broken_by_the_starting_state_is_found():
	world = two_records({}, rules=[{"id": "R", "text": "no", "ref": "x", "when": {"X": "a"}, "forbid": {"Y": "p"}}])
	assert tree.walk(world).broken == {"R: no": []}


def test_record_stuck_while_another_still_moves_is_a_dead_end():
	walked = tree.walk(two_records({"to": "a"}))
	assert walked.dead_ends == [{"X": "a", "Y": "p"}]
	assert walked.stuck == [["X:a", "Y:p"]]


def test_stuck_record_is_reported_once_where_it_gets_stuck():
	walked = tree.walk(two_records({}))
	assert walked.dead_ends == [{"X": "a", "Y": "p"}] and walked.stuck == [["Y:p"]]


def test_record_that_can_move_later_is_not_a_dead_end():
	world = two_records({"also": {"Y": "q"}})
	assert tree.walk(world).dead_ends == []


def test_record_is_not_called_stuck_when_the_walk_was_capped():
	assert tree.walk(two_records({"also": {"Y": "q"}}), max_states=1).dead_ends == []


def test_mermaid_handles_hyphens_and_values_that_are_not_text():
	world = from_dict({
		"actors": ["A"],
		"entities": {"X": {"states": ["a-1", "b"], "initial": "a-1", "final": ["b"]}},
		"events": {"go": {"actor": "A", "entity": "X", "from": "a-1", "params": {"n": [1, "x,y"]}, "to_by": {"n": {1: "b", "x,y": "a-1"}}}},
	})
	text = tree.to_mermaid(world, tree.walk(world))
	assert "X_a-1 -->|go[n=1]| X_b" in text and "X_a-1 -->|go[n=x,y]| X_a-1" in text


def line(steps):
	"""One record that moves s0 -> s1 -> ... and ends at the last state."""
	names = [f"s{n}" for n in range(steps + 1)]
	return from_dict({
		"actors": ["A"],
		"entities": {"X": {"states": names, "initial": names[0], "final": [names[-1]]}},
		"events": {f"go{n}": {"actor": "A", "entity": "X", "from": names[n], "to": names[n + 1]} for n in range(steps)},
	})


def test_long_line_is_walked_to_the_end():
	walked = tree.walk(line(12))
	assert len(walked.edges) == 12
	assert walked.unreachable == [] and walked.unused_events == [] and walked.complete


def test_capped_walk_says_not_checked_and_never_unreachable():
	walked = tree.walk(line(12), max_states=5)
	assert not walked.complete
	assert walked.unreachable == [] and walked.unused_events == [] and walked.dead_ends == []
	assert ("X", "s12") in walked.not_checked and ("X", "s4") not in walked.not_checked
	assert walked.events_not_checked == [f"go{n}" for n in (10, 11, 5, 6, 7, 8, 9)]


def test_depth_only_limits_the_counting_of_paths(world):
	shallow, deep = tree.walk(world, depth=1), tree.walk(world, depth=8)
	assert (shallow.paths, deep.paths) == (2, 22) and shallow.edges == deep.edges


def test_mermaid_draws_true_false_parameters():
	world = two_records({"to": None, "params": {"ok": [True, False]}, "to_by": {"ok": {True: "b", False: "a"}}})
	text = tree.to_mermaid(world, tree.walk(world))
	assert "X_a -->|go[ok=False]| X_a" in text and "X_a -->|go[ok=True]| X_b" in text
