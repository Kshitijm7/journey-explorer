from journey_explorer.model import apply, edge_id, enabled, from_dict, problems, start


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
	assert "rule R2 has no decision ref" in problems(world)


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
