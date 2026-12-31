"""Run the generated test against the model itself. No real system needed, and one way of picking, not two."""

from __future__ import annotations

import importlib.util
import os
import tempfile
import threading
from collections import Counter
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path

from . import codegen, coverage, tree
from .model import World, apply, enabled, start, violations


class ModelAdapter:
	"""A system that does exactly what the model says and refuses only the wrong actor and the wrong moment."""

	world: World
	lock = threading.Lock()

	def setup(self):
		pass

	def initial(self):
		self.state = start(self.world)

	def enabled(self, event):
		return True

	def next_journey(self):
		self.initial()

	def look(self, actor, view):
		pass

	def act(self, event, actor, params, pick):
		with self.lock:
			if actor not in self.world.events[event].actors or (event, params) not in enabled(self.world, self.state):
				return "refused"
			self.state = apply(self.world, self.state, event, params)
			return "done"

	def observe(self):
		return dict(self.state)

	def check(self, rule_id):
		return []

	def drain(self):
		pass

	def leftovers(self):
		return []

	def teardown(self):
		pass


PROGRESS = "2"  # at least so many seconds between two lines that say how far it is


@dataclass
class SimResult:
	failure: list[tuple[str, dict]] | None = None
	message: str | None = None
	edges: set[str] = field(default_factory=set)
	reached: dict[str, int] = field(default_factory=dict)  # branch: how many stories played it
	unmet: list[str] = field(default_factory=list)
	walks: int = 0  # stories of the planned round
	steps: list[coverage.Step] = field(default_factory=list, repr=False)


def run(world: World, max_examples: int = 200, steps: int = 12, seed: int = 0, planned: bool = True) -> SimResult:
	ModelAdapter.world = world
	parts = "random" if not planned else "planned,moments,random"  # two at once would only race against the lock of the model
	with tempfile.TemporaryDirectory() as folder:
		test, log = Path(folder) / "simulated_journeys.py", Path(folder) / "journeys.jsonl"
		log.touch()
		codegen.generate(
			world, test, adapter=f"{__name__}:ModelAdapter", max_examples=max_examples, steps=steps, base_class="unittest:TestCase"
		)
		quiet = {f"JOURNEY_{name}": None for name in ("REPLAY", "RESUME", "MINUTES", "TIMES", "PLANNED", "BREAK", "MODE", "EXAMPLES")}
		with _environment(JOURNEY_LOG=str(log), JOURNEY_SEED=str(seed), JOURNEY_PART=parts, JOURNEY_PROGRESS=PROGRESS, **quiet):
			spec = importlib.util.spec_from_file_location("simulated_journeys", test)
			module = importlib.util.module_from_spec(spec)
			spec.loader.exec_module(module)
			try:
				module.TestJourneys("test_journeys").debug()
			except AssertionError:
				pass  # the log tells what happened
		lines, _ = coverage.read_log(log, world)
		played = [step for step in lines if step.kind == "step"]
		broken = coverage.records(log, "finding", world)

	reached = Counter(edge for _, edge in {(step.story, coverage.edge_of(world, step)) for step in played})
	result = SimResult(edges=set(reached), reached=dict(reached), steps=lines)
	result.walks = len({step.story for step in played if step.round == "planned"})
	if broken:
		story = [step for step in played if step.story == broken[-1]["story"]]
		result.failure = [(step.event, step.params) for step in story]
		result.message = "; ".join(violations(world, story[-1].after if story else start(world))) or broken[-1]["finding"]
	else:
		result.unmet = coverage.report(world, played, tree.walk(world)).sometimes_unmet
	return result


@contextmanager
def _environment(**wanted):
	"""Set variables for a while; None removes one."""
	before = {name: os.environ.get(name) for name in wanted}
	try:
		_set(wanted)
		yield
	finally:
		_set(before)


def _set(variables: dict) -> None:
	for name, value in variables.items():
		if value is None:
			os.environ.pop(name, None)
		else:
			os.environ[name] = value
