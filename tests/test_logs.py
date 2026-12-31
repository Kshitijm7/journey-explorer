"""Real events against the model, and a first model from real events."""

import json

import pytest
import yaml

from journey_explorer import logs, model, tree
from journey_explorer.__main__ import main

from .conftest import WORLD

GOOD = """case,time,event,actor,amount
1,2026-01-01T10:00,win,Salesperson,
1,2026-01-01T11:00,pay,Accounts,part
1,2026-01-01T12:00,pay,Accounts,full
1,2026-01-01T13:00,ship,Picker,
2,2026-01-02T10:00,win,Salesperson,
2,2026-01-02T12:00,cancel,Salesperson,
"""


@pytest.fixture
def csv(tmp_path):
	def write(text, name="events.csv"):
		(tmp_path / name).write_text(text, encoding="utf-8")
		return tmp_path / name

	return write


def test_cases_that_fit(world, csv):
	found = logs.compare(world, logs.read(csv(GOOD)))
	assert (found.cases, found.fitting, found.mismatches) == (2, 2, {})
	assert found.used["Order:placed-pay[amount=part]"] == 1 and found.used["Lead:new-win"] == 2


def test_first_forbidden_step_is_named_and_the_rest_goes_on(world, csv):
	text = GOOD + "3,2026-01-03T10:00,win,Salesperson,\n3,2026-01-03T11:00,ship,Picker,\n3,2026-01-03T12:00,deliver,Courier,\n"
	found = logs.compare(world, logs.read(csv(text)))
	assert found.fitting == 2
	assert found.mismatches == {"ship when Order is placed": ["3"]}  # deliver fits again after the ship


def test_wrong_actor_and_unknown_event(world, csv):
	text = "case,time,event,actor\n1,1,win,Picker\n1,2,wrap,Picker\n"
	assert set(logs.compare(world, logs.read(csv(text))).mismatches) == {"win by Picker, which only Salesperson may do", "unknown event wrap"}


def test_events_are_put_in_order_of_time_even_as_numbers(world, csv):
	text = "case,time,event\n1,10,ship\n1,9,pay\n1,2,win\n"
	assert logs.compare(world, logs.read(csv(text))).fitting == 1  # which amount was paid is not known, one of them fits


def test_json_lines_and_other_column_names(world, csv):
	path = csv('{"order": 7, "at": "a", "step": "win"}\n{"order": 7, "at": "b", "step": "cancel"}\n', "e.jsonl")
	assert logs.compare(world, logs.read(path, {"case": "order", "time": "at", "event": "step"})).fitting == 1


def test_missing_column_is_named(csv):
	with pytest.raises(logs.BadLog, match="no column case; the file has: id, event"):
		logs.read(csv("id,event\n1,win\n"))


def test_cli_check_log(csv, capsys):
	assert main(["check-log", str(WORLD), str(csv(GOOD))]) == 0
	out = capsys.readouterr().out
	assert "2 of 2 cases fit the model" in out and "used by nobody: Lead:new-lose" in out
	assert main(["check-log", str(WORLD), str(csv(GOOD.replace("pay,Accounts,full", "deliver,Courier,")))]) == 1
	assert "deliver when Order is part_paid: 1 case, such as 1" in capsys.readouterr().out


def test_draft_from_a_status_history(csv):
	text = "case,time,event,actor,from,to\n1,1,place,Ann,,placed\n1,2,pay,Bob,placed,paid\n2,1,place,Ann,,placed\n2,2,pay,Cid,placed,part_paid\n2,3,pay,Bob,part_paid,paid\n"
	made = model.from_dict(yaml.safe_load(logs.draft(logs.read(csv(text)))))
	assert model.problems(made) == [] and set(made.entities["Record"].states) == {"start", "placed", "part_paid", "paid"}
	assert made.events["pay"].to_by == {"to": {"paid": "paid", "part_paid": "part_paid"}} and made.events["pay"].actors == ["Bob", "Cid"]
	assert made.entities["Record"].final == ["paid"] and not tree.walk(made).unreachable


def test_draft_from_event_names_alone(csv):
	text = logs.draft(logs.read(csv(GOOD)))
	made = model.from_dict(yaml.safe_load(text))
	assert model.problems(made) == [] and set(made.events) == {"win", "pay", "ship", "cancel"}
	assert "what was seen, not what is allowed" in text and made.chains and made.differs
	assert logs.compare(made, logs.read(csv(GOOD))).fitting == 2


def test_cli_draft_does_not_overwrite(csv, tmp_path, capsys):
	out = tmp_path / "world.yaml"
	assert main(["draft", str(csv(GOOD)), "--out", str(out)]) == 0
	assert main(["check", str(out)]) == 0
	capsys.readouterr()
	assert main(["draft", str(csv(GOOD)), "--out", str(out)]) == 1
	assert "is there already" in capsys.readouterr().out


def test_own_journeys_can_be_read(run_shop, world):
	_, _, log = run_shop(courier="on")
	assert json.loads(log.read_text().splitlines()[0])["story"]
	assert all(json.loads(line)["story"] for line in log.read_text().splitlines() if line)
	found = logs.compare(world, logs.read(log))
	assert found.cases > 10 and found.fitting == found.cases
