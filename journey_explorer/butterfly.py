"""Butterfly checks: replay a story with one choice flipped and compare the real path with the model's, step by step."""

from __future__ import annotations

import json
import os
import subprocess
import tempfile
from dataclasses import asdict
from pathlib import Path

from .coverage import Step
from .model import World, apply, choices, enabled, start


def story_of(steps: list[Step], story: int) -> list[Step]:
	return sorted((step for step in steps if step.story == story and step.kind == "step"), key=lambda step: step.i)


def flips(world: World, story: list[Step]) -> list[tuple[int, dict]]:
	out = []
	for k, step in enumerate(story):
		for choice in choices(world.events[step.event]):
			if choice != step.params:
				out.append((k, choice))
	return out


def flipped(story: list[Step], k: int | None, choice: dict | None) -> list[Step]:
	steps = [Step(**asdict(step)) for step in story]
	if k is not None:
		steps[k].params = dict(choice)
	return steps


def predict(world: World, story: list[Step], k: int | None = None, choice: dict | None = None) -> list[dict]:
	"""State after each step as the model expects; a step the model would not allow leaves the state, as a refusal would.
	A step the system refused when recorded is expected to be refused again, as long as the model state is the same."""
	state, recorded, path = start(world), start(world), []
	journey = 1
	for n, (was, step) in enumerate(zip(story, flipped(story, k, choice))):
		if was.journey != journey:
			journey, state, recorded = was.journey, start(world), start(world)
		refused = was.outcome != "done"
		if (step.event, step.params) in enabled(world, state) and not (refused and n != k and state == recorded):
			state = apply(world, state, step.event, step.params)
		if (was.event, was.params) in enabled(world, recorded) and not refused:
			recorded = apply(world, recorded, was.event, was.params)
		path.append(state)
	return path


def replay(stories: list[list[Step]], command: list[str], cwd=None) -> list[dict]:
	"""Play these stories on the real system, all in one start of the generated test. For each: `states` after each step,
	`crashes` of views as (after how many steps, what happened), and the `error` that ended it early, if any."""
	with tempfile.TemporaryDirectory() as folder:
		story_path, out_path = Path(folder) / "story.jsonl", Path(folder) / "out.json"
		lines = [json.dumps({**asdict(step), "flip": number}) for number, story in enumerate(stories) for step in story]
		story_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
		env = {**os.environ, "JOURNEY_REPLAY": str(story_path), "JOURNEY_OUT": str(out_path)}
		done = subprocess.run(command, env=env, cwd=cwd, capture_output=True, text=True)
		out = json.loads(out_path.read_text(encoding="utf-8")) if out_path.exists() and out_path.stat().st_size else None
		if not isinstance(out, list) or len(out) != len(stories):
			raise RuntimeError(f"replay wrote no states; run generate again if the test is old:\n{done.stdout[-2000:]}\n{done.stderr[-2000:]}")
		return out


def check(world: World, story: list[Step], command: list[str], cwd=None, limit: int = 20) -> list[str]:
	"""Where the real path leaves the model's, for the story itself and each single flip."""
	found, plan = [], [(None, None), *flips(world, story)[:limit]]
	stories = [flipped(story, k, choice) for k, choice in plan]
	for (k, choice), steps, real in zip(plan, stories, replay(stories, command, cwd)):
		where = "as recorded" if k is None else f"step {k + 1} ({story[k].event}) flipped to {_label(choice)}"
		split = None
		for n, (want, got) in enumerate(zip(predict(world, story, k, choice), real["states"])):
			wrong = {key: [value, got.get(key)] for key, value in want.items() if got.get(key) != value}
			if wrong:
				split = n + 1
				found.append(f"{where}: paths split at step {split} ({steps[n].event}), model expected vs real {wrong}")
				break
		if real["crashes"] and (split is None or real["crashes"][0][0] < split):
			after, crash = real["crashes"][0]
			found.append(f"{where}: {crash}, " + (f"at step {after} ({steps[after - 1].event})" if after else "at the start"))
		elif real["error"] and split is None:
			at = len(real["states"])
			found.append(f"{where}: {real['error']}, at step {at + 1} ({steps[at].event})" if at < len(steps) else f"{where}: {real['error']}")
	return found


def _label(choice: dict) -> str:
	return ",".join(f"{key}={value}" for key, value in sorted(choice.items()))
