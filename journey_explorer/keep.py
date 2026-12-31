"""Turn the failures of the last run into readable tests that stay."""

from __future__ import annotations

import re
from pathlib import Path

from . import coverage
from .model import World, apply, start

HEAD = '''"""Failures that journey-explorer found, kept as tests. Yours to edit: rename them, or add what should also hold."""

from {module} import {cls} as Adapter
from {base_module} import {base}

RULES = {rules}
VIEWS = {views}


class TestKept({base}):
    def setUp(self):
        super().setUp()
        self.app = Adapter()
        self.app.setup()
        self.addCleanup(self.app.teardown)
        self.app.initial()

    def do(self, event, actor, params, pick, then):
        self.assertEqual(self.app.act(event, actor, params, pick), "done", event)
        self.expect(then)

    def must_refuse(self, event, actor, params, pick):
        before = self.app.observe()
        outcome = self.app.act(event, actor, params, pick)
        self.assertEqual(outcome[0] if isinstance(outcome, (tuple, list)) else outcome, "refused", f"{{actor}} {{event}}")
        self.expect(before)

    def again(self, event, actor, params, pick):
        before = self.app.observe()
        self.app.act(event, actor, params, pick)
        self.expect(before)

    def next_journey(self):
        self.app.drain()
        self.app.next_journey()

    def expect(self, state):
        real = self.app.observe()
        self.assertEqual({{key: real.get(key) for key in state}}, state)
        for rule in RULES:
            self.assertEqual(self.app.check(rule), [], f"rule {{rule}}")
        for actor, view in VIEWS:
            self.app.look(actor, view)
'''


def keep(world: World, log, path) -> tuple[list[str], list[str]]:
	"""Add a test for each distinct failure in the log. Returns the names added, and notes about those left out."""
	path = Path(path)
	text = path.read_text(encoding="utf-8") if path.exists() else _head(world)
	names, notes = [], []
	steps, _ = coverage.read_log(log, world)
	for item in coverage.shortest_findings(log, world):
		problem, _, story = item["finding"].partition("\nstory: ")
		name = _name(problem, story)
		if "at the same moment" in problem:
			notes.append(f"{problem.split(':')[0]}: not kept, because it depends on the exact moment; keep `together` in the model")
			continue
		if "was not done after" in problem:
			notes.append(f"{problem}: not kept, because the test would hang; keep `step_limit` in the model")
			continue
		if f"{problem}\n        story: {story}" in text:
			notes.append(f"{name} is there already")
			continue
		number, base = 2, name
		while f"def {name}(" in text:
			name, number = f"{base}_{number}", number + 1
		mine = [step for step in steps if step.story == item.get("story") and step.kind in ("step", "probe", "moment", "twice")
			and step.outcome not in ("skipped", "off")]
		text += _test(world, name, problem, story, mine)
		names.append(name)
	if names:
		path.parent.mkdir(parents=True, exist_ok=True)
		path.write_text(text, encoding="utf-8")
	return names, notes


def _head(world: World) -> str:
	module, _, cls = world.run["adapter"].partition(":")
	base_module, _, base = (world.run.get("base_class") or "unittest:TestCase").partition(":")
	return HEAD.format(
		module=module, cls=cls, base_module=base_module, base=base, rules=[rule.id for rule in world.rules],
		views=[(actor, view) for actor, views in world.views.items() for view in views],
	)


def _name(problem: str, story: str) -> str:
	events = [re.split(r"[{(]| as | again", part)[0].split(" tries ")[-1] for part in story.split(" -> ") if not part.startswith("(")]
	words = re.split(r"[:,\[]", problem)[0] + " " + " ".join(events)
	return "test_" + re.sub(r"\W+", "_", words.lower()).strip("_")[:90]


def _test(world: World, name: str, problem: str, story: str, steps: list) -> str:
	safe = f"{problem}\n        story: {story}".replace("\\", "\\\\").replace('"""', "'''")
	lines = ["", f"    def {name}(self):", f'        """{safe}', '        """']
	state, journey = start(world), 1
	lines.append(f"        self.expect({_params(state)})")
	for step in steps:
		if step.journey != journey:
			journey, state = step.journey, start(world)
			lines.append("        self.next_journey()")
		call = f'"{step.event}", "{step.actor}", {_params(step.params)}, {step.pick}'
		clean = step.outcome != "done" and all(step.after.get(key) == value for key, value in step.predicted.items())
		if step.kind == "moment" and world.events[step.event].wrong_moment == "same":
			lines.append(f"        self.again({call})")
		elif step.kind in ("probe", "moment"):
			if not clean:
				lines.append(f"        self.must_refuse({call})")
		elif step.kind == "twice":
			refused = world.events[step.event].twice == "refused"
			lines.append(f"        self.{'must_refuse' if refused else 'again'}({call})")
		elif step.outcome == "refused":
			lines.append(f"        self.must_refuse({call})")
		else:
			state = apply(world, state, step.event, step.params)
			lines.append(f"        self.do({call}, then={_params(state)})")
	if problem.startswith("stuck"):
		lines += ["        self.app.drain()", "        self.assertEqual(self.app.leftovers(), [])"]
	return "\n".join(lines) + "\n"


def _params(value: dict) -> str:
	return "{" + ", ".join(f"{_text(key)}: {_text(item)}" for key, item in value.items()) + "}"


def _text(value) -> str:
	return f'"{value}"' if isinstance(value, str) and value.isprintable() and not set(value) & set('"\\') else repr(value)
