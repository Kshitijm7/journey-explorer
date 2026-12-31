import datetime

from journey_explorer.model import apply, edge_id, enabled, from_dict, problems, start, violations, warnings


def test_toyshop_loads(world):
	assert len(world.events) == 6 and set(world.entities) == {"Lead", "Order"}


def test_problems_name_the_bad_value():
	bad = {
		"actors": ["A"],
		"entities": {"Thing": {"states": ["new", "done"], "initial": "new", "final": ["done"]}},
		"events": {"finish": {"actor": "Ghost", "entity": "Thing", "from": "new", "to": "dnoe"}},
	}
	found = problems(from_dict(bad))
	assert "event finish: unknown actor Ghost" in found
	assert "event finish: unknown state dnoe of Thing" in found


def test_rule_without_ref_is_flagged(world):
	assert warnings(world) == ["rule R2 has no decision ref"] and problems(world) == []


def test_order_absent_until_won(world):
	state = start(world)
	assert state["Order"] is None
	assert "pay" not in {name for name, _ in enabled(world, state)}
	assert apply(world, state, "win", {})["Order"] == "placed"


def test_choice_picks_the_target(world):
	placed = {"Lead": "won", "Order": "placed"}
	assert apply(world, placed, "pay", {"amount": "part"})["Order"] == "part_paid"
	assert apply(world, placed, "pay", {"amount": "full"})["Order"] == "paid"


def test_edge_id():
	assert edge_id("Order", "placed", "pay", {"amount": "full"}) == "Order:placed-pay[amount=full]"
	assert edge_id("Lead", "new", "win", {}) == "Lead:new-win"


def test_also_moves_a_second_record():
	world = from_dict({
		"actors": ["Courier"],
		"entities": {
			"Invoice": {"states": ["sent", "delivered"], "initial": "sent", "final": ["delivered"]},
			"Order": {"states": ["open", "done"], "initial": "open", "final": ["done"]},
		},
		"events": {"hand_over": {"actor": "Courier", "entity": "Invoice", "from": "sent", "to": "delivered", "also": {"Order": "done"}}},
	})
	assert problems(world) == []
	assert apply(world, start(world), "hand_over", {}) == {"Invoice": "delivered", "Order": "done"}


def test_also_names_a_bad_state():
	world = from_dict({
		"actors": ["A"],
		"entities": {"X": {"states": ["a", "b"], "initial": "a", "final": ["b"]}},
		"events": {"go": {"actor": "A", "entity": "X", "from": "a", "to": "b", "also": {"X": "zz", "Y": "a"}}},
	})
	found = problems(world)
	assert "event go: unknown state zz of X" in found and "event go: also names unknown entity Y" in found


def test_requires_guards_on_another_record(world):
	world.events["ship"].requires = {"Lead": "won"}
	paid = {"Lead": "won", "Order": "paid"}
	assert ("ship", {}) in enabled(world, paid)
	assert ("ship", {}) not in enabled(world, paid | {"Lead": "lost"})


def test_requires_null_means_not_created_yet(world):
	world.events["lose"].requires = {"Order": [None]}
	assert problems(world) == []
	assert ("lose", {}) in enabled(world, start(world))


def small(event=None, **extra):
	return from_dict({
		"actors": ["A"],
		"entities": {
			"X": {"states": ["a", "b"], "initial": "a", "final": ["b"]},
			"Y": {"states": ["p"], "initial": "p", "final": ["p"]},
		},
		"events": {"go": {"actor": "A", "entity": "X", "from": "a", **(event or {"to": "b"})}},
		**extra,
	})


def test_choice_without_a_target_is_a_problem():
	assert problems(small({"params": {"n": [1, 2]}, "to_by": {"n": {1: "b"}}})) == ["event go: to_by has no target for n=2"]


def test_to_by_on_an_unknown_param_is_a_problem():
	assert problems(small({"params": {"amount": ["p"]}, "to_by": {"amt": {"p": "b"}}})) == ["event go: to_by names unknown param amt"]


def test_two_deciding_params_are_a_problem():
	event = {"params": {"n": ["s"], "m": ["u"]}, "to_by": {"n": {"s": "a"}, "m": {"u": "b"}}}
	assert problems(small(event)) == ["event go: to_by has several params (n, m), but only one can decide the target"]


def test_plain_null_in_requires_means_not_created_yet():
	world = small({"to": "b", "requires": {"Y": None}})
	assert problems(world) == [] and enabled(world, {"X": "a", "Y": None}) == [("go", {})]
	assert enabled(world, {"X": "a", "Y": "p"}) == []


def test_single_values_need_no_brackets():
	world = from_dict({
		"actors": "Ann",
		"entities": {"X": {"states": "open", "initial": "open", "final": "open"}},
		"events": {"go": {"actor": "Ann", "entity": "X", "from": "open", "to": "open", "params": {"n": "full"}}},
		"chains": {"main": "go"},
		"sometimes": "X:open-go",
	})
	assert problems(world) == []
	assert enabled(world, start(world)) == [("go", {"n": "full"})]


def test_unknown_event_in_a_chain_is_a_problem():
	assert problems(small(chains={"main": ["go", "goo"]})) == ["chain main: unknown event goo"]


def test_impossible_sometimes_branch_is_a_problem():
	world = small({"params": {"n": [1]}, "to": "b"}, sometimes=["X:a-go", "X:a-go[n=1]", "X:a-goo", "X:b-go"])
	assert problems(world) == ["sometimes: no such branch X:a-goo", "sometimes: no such branch X:b-go"]


def test_dates_become_text():
	due = datetime.date(2024, 1, 2)
	world = small({"params": {"due": [due]}, "to_by": {"due": {due: "b"}}})
	assert enabled(world, start(world)) == [("go", {"due": "2024-01-02"})]
	assert apply(world, start(world), "go", {"due": "2024-01-02"})["X"] == "b"


def test_rule_with_several_states():
	world = small(rules=[{"id": "r", "text": "no", "ref": "x", "when": {"X": ["a", "b"]}, "forbid": {"Y": ["p"]}}])
	assert problems(world) == [] and violations(world, {"X": "b", "Y": "p"}) == ["r: no"]
	world = small(rules=[{"id": "r", "ref": "x", "when": {"X": ["a", "zz"]}, "forbid": {"Y": "p"}}])
	assert problems(world) == ["rule r: unknown X: zz"]


def test_also_that_depends_on_the_state():
	world = from_dict({
		"actors": ["Clock"],
		"entities": {
			"Day": {"states": ["one", "two"], "initial": "one", "final": ["two"]},
			"Order": {"states": ["open", "late", "paid"], "initial": "open", "final": ["late", "paid"]},
		},
		"events": {"next_day": {"actor": "Clock", "entity": "Day", "from": "one", "to": "two", "also": {"Order": {"open": "late"}}}},
	})
	assert problems(world) == []
	assert apply(world, {"Day": "one", "Order": "open"}, "next_day", {}) == {"Day": "two", "Order": "late"}
	assert apply(world, {"Day": "one", "Order": "paid"}, "next_day", {}) == {"Day": "two", "Order": "paid"}
	world.events["next_day"].also = {"Order": {"opn": "late", "open": "lte"}}
	assert problems(world) == ["event next_day: unknown state opn of Order", "event next_day: unknown state lte of Order"]
