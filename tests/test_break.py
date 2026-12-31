"""Plant faults on purpose and see which checks notice."""

import os

import pytest

from journey_explorer import doubt
from journey_explorer.__main__ import main

from .conftest import ROOT, WORLD


@pytest.fixture
def plant(world, monkeypatch, tmp_path):
	monkeypatch.chdir(ROOT)
	monkeypatch.setenv("TOYSHOP_COURIER", "on")
	return lambda faults=None: doubt.plant(world, tmp_path, seed=1, jobs=4, only=faults)


def test_faults_are_noticed_by_the_right_check(plant, world):
	world.wrong_moment = world.wrong_actor = True
	results = {result.fault: result.noticed for result in plant(["skip:ship", "refuse:deliver", "anybody:cancel", "anytime:ship"])}
	assert "drift" in results["skip:ship"][0]
	assert any("must happen" in text for text in results["refuse:deliver"])
	assert any("only Salesperson may do" in text for text in results["anybody:cancel"])
	assert any("wrong moment" in text for text in results["anytime:ship"])


def test_fault_that_nobody_notices_is_told(plant):
	results = {result.fault: result.noticed for result in plant(["anybody:cancel", "anytime:ship"])}
	assert results == {"anybody:cancel": [], "anytime:ship": []}


def test_every_event_gets_every_fault(plant, world):
	assert {fault.split(":")[1] for fault in doubt.faults(world)} == set(world.events)
	assert len(doubt.faults(world)) == 5 * len(world.events)


def test_a_red_run_is_not_doubted(plant, monkeypatch):
	monkeypatch.setenv("SHOP_BUGS", "refund")
	with pytest.raises(doubt.AlreadyRed, match="rule R2 broken"):
		plant(["skip:ship"])


def test_cli_break(capsys, monkeypatch):
	monkeypatch.chdir(ROOT)
	monkeypatch.setenv("TOYSHOP_COURIER", "on")
	assert main(["break", str(WORLD), "--seed", "1", "--jobs", "4"]) == 1
	out = capsys.readouterr().out
	assert "noticed" in out and "switch on wrong_actor" in out and "switch on wrong_moment" in out
	assert "rule R2: no planted fault made it fail" in out
	assert not [name for name in os.listdir(WORLD.parent) if "break" in name]


def test_a_fault_the_system_stops_itself_is_no_gap(plant, world):
	results = plant(["double:ship", "double:pay"])
	assert [result.stopped for result in results] == [True, False]  # a second part payment is taken
	text = doubt.to_text(world, results)
	assert "ship does it twice: harmless, the system refuses the second time" in text
	assert "pay does it twice: NOBODY NOTICED" in text and "2 faults planted, 0 noticed, 1 harmless, 1 not noticed" in text
