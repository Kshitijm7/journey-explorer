import json

from journey_explorer import coverage, tree


def test_unmet_sometimes_reported(run_shop, world):
	_, _, log = run_shop()
	steps, _ = coverage.read_log(log)
	cov = coverage.report(world, steps, tree.walk(world))
	assert cov.sometimes_unmet == ["Order:shipped-deliver"]
	assert "Order:placed-pay[amount=full]" in cov.reached


def test_cut_last_line_is_skipped(tmp_path):
	good = {key: 0 for key in coverage.KEYS} | {"event": "win", "actor": "Salesperson", "params": {}, "outcome": "done",
		"before": {}, "after": {}, "predicted": {}}
	log = tmp_path / "log.jsonl"
	log.write_text(json.dumps(good) + "\n" + json.dumps(good)[:20], encoding="utf-8")
	steps, warnings = coverage.read_log(log)
	assert len(steps) == 1 and warnings == ["line 2 skipped: not a complete journey step"]


def test_drift_is_not_counted_as_reached(world):
	step = coverage.Step(1, 0, "pay", "Accounts", {"amount": "part"}, 0, "done",
		{"Lead": "won", "Order": "placed"}, {"Lead": "won", "Order": "paid"}, {"Lead": "won", "Order": "part_paid"})
	cov = coverage.report(world, [step], tree.walk(world))
	assert cov.drift == [step] and not cov.reached


def test_steps_of_another_world_are_left_out_with_a_warning(world, tmp_path):
	step = dict.fromkeys(coverage.KEYS, 0) | {"actor": "Accounts", "params": {}, "outcome": "done", "before": {}, "after": {}, "predicted": {}}
	log = tmp_path / "log.jsonl"
	log.write_text("\n".join(json.dumps(step | {"event": event}) for event in ("pay", "count_truck", "count_truck")), encoding="utf-8")
	steps, warnings = coverage.read_log(log, world)
	assert [s.event for s in steps] == ["pay"]
	assert warnings == ["2 steps skipped, their events are not in this world: count_truck"]
	coverage.report(world, steps, tree.walk(world))


def test_branches_outside_the_tree_do_not_inflate_the_percentage(world):
	won, paid = {"Lead": "won", "Order": "placed"}, {"Lead": "won", "Order": "paid"}
	steps = [
		coverage.Step(1, 0, "win", "Salesperson", {}, 0, "done", {"Lead": "new", "Order": None}, won, won),
		coverage.Step(1, 1, "pay", "Accounts", {"amount": "full"}, 0, "done", won, paid, paid),
	]
	walked = tree.walk(world, depth=1)
	text = coverage.to_markdown(world, coverage.report(world, steps, walked), walked)
	assert "Branches reached: 1 of 2 (50%)" in text
	assert "Reached outside the tree (raise --depth to count them): Order:placed-pay[amount=full]" in text


def test_refused_step_that_changed_the_system_counts_as_drift(world):
	paid = {"Lead": "won", "Order": "paid"}
	step = coverage.Step(1, 0, "cancel", "Salesperson", {}, 0, "refused", paid, paid | {"Order": "cancelled"}, paid)
	assert coverage.report(world, [step], tree.walk(world)).drift == [step]


def test_another_world_with_the_same_event_name_is_left_out(world, tmp_path):
	step = dict.fromkeys(coverage.KEYS, 0) | {"actor": "A", "params": {}, "outcome": "done", "before": {}, "after": {}, "predicted": {}}
	mine, other = world.run["adapter"], "other.app:Adapter"
	log = tmp_path / "log.jsonl"
	log.write_text("".join(json.dumps(line) + "\n" for line in (
		step | {"event": "cancel", "world": mine},
		step | {"event": "cancel", "world": other},
		{"finding": "mine", "world": mine},
		{"finding": "theirs", "world": other},
	)), encoding="utf-8")
	steps, warnings = coverage.read_log(log, world)
	assert len(steps) == 1 and warnings == ["1 steps skipped, they belong to another world: other.app:Adapter"]
	assert coverage.read_findings(log, world) == ["mine"]


def test_butterfly_results_of_another_world_are_left_out(world, tmp_path):
	log = tmp_path / "log.jsonl"
	coverage.log_mismatches(log, world, 1, ["split"])
	assert coverage.read_mismatches(log, world) == ["story 1, split"]
	world.run["adapter"] = "other.app:Adapter"
	assert coverage.read_mismatches(log, world) == []


def test_generated_test_marks_its_log_lines_with_its_world(run_shop, world):
	_, _, log = run_shop("refund")
	assert {json.loads(line).get("world") for line in log.read_text().splitlines()} == {world.run["adapter"]}
