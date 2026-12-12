"""Run the model alone as random stories, checking its declarative rules. No real system needed."""

from __future__ import annotations

from dataclasses import dataclass, field

from hypothesis import HealthCheck, settings
from hypothesis import strategies as st
from hypothesis.stateful import RuleBasedStateMachine, invariant, rule, run_state_machine_as_test

from .model import World, apply, edge_id, enabled, start, violations


@dataclass
class SimResult:
	failure: list[tuple[str, dict]] | None = None
	message: str | None = None
	edges: set[str] = field(default_factory=set)


def run(world: World, max_examples: int = 200, steps: int = 20) -> SimResult:
	result = SimResult()

	class ModelStories(RuleBasedStateMachine):
		def __init__(self):
			super().__init__()
			self.state = start(world)
			self.story = []

		@rule(data=st.data())
		def step(self, data):
			moves = enabled(world, self.state)
			if not moves:
				return
			event, choice = data.draw(st.sampled_from(moves), label="move")
			entity = world.events[event].entity
			result.edges.add(edge_id(entity, self.state[entity], event, choice))
			self.state = apply(world, self.state, event, choice)
			self.story.append((event, choice))

		@invariant()
		def rules_hold(self):
			broken = violations(world, self.state)
			if broken:
				result.failure, result.message = list(self.story), "; ".join(broken)
				raise AssertionError(result.message)

	config = settings(
		max_examples=max_examples,
		stateful_step_count=steps,
		deadline=None,
		derandomize=True,
		database=None,
		suppress_health_check=list(HealthCheck),
	)
	try:
		run_state_machine_as_test(ModelStories, settings=config)
	except AssertionError:
		pass
	return result
