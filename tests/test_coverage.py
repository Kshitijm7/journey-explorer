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
