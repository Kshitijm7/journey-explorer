"""Break it on purpose: plant one fault at a time and see which checks notice. A check that never fails proves nothing."""

from __future__ import annotations

import os
import subprocess
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path

from . import codegen, coverage, tree
from .model import World

KINDS = {
	"skip": "says it was done, but does nothing",
	"double": "does it twice",
	"refuse": "always refuses",
	"anybody": "lets anybody do it",
	"anytime": "says yes at the wrong moment",
}
ADVICE = {
	"skip": "does observe() show what this step changes?",
	"double": "no rule sees the second time; add a rule on what it changes, or `twice`",
	"refuse": "add one of its branches to `sometimes`",
	"anybody": "switch on wrong_actor",
	"anytime": "switch on wrong_moment",
}


@dataclass
class Planted:
	fault: str
	noticed: list[str]
	stopped: bool = False  # the system itself did not let it happen


class AlreadyRed(Exception):
	"""Without a planted fault the run has to be green, or nothing can be learned from a red one."""


def faults(world: World) -> list[str]:
	return [f"{kind}:{event}" for event in world.events for kind in KINDS]


def plant(world: World, folder, seed: int = 0, jobs: int = 1, only=None, command: list[str] | None = None, examples: int = 10) -> list[Planted]:
	"""Play the journeys once per fault. The faults sit between the test and the adapter; the system itself is not touched."""
	if command is None:
		test = codegen.generate(world, Path(folder) / "test_break_on_purpose.py")
		command = [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test)]
	walked = tree.walk(world)

	def play(fault: str) -> Planted:
		log = Path(folder) / f"{fault.replace(':', '-') or 'none'}.jsonl"
		env = {
			**os.environ, "JOURNEY_BREAK": fault, "JOURNEY_MODE": "explore", "JOURNEY_EXAMPLES": str(examples),
			"JOURNEY_SEED": str(seed), "JOURNEY_LOG": str(log), "JOURNEY_PROGRESS": "off",
			"JOURNEY_PART": "", "JOURNEY_MINUTES": "", "JOURNEY_RESUME": "",
		}
		done = subprocess.run(command, env=env, capture_output=True, text=True)
		if not log.exists():
			raise AlreadyRed(f"no step was played:\n{(done.stdout + done.stderr)[-1500:]}")
		noticed = [text.split("\n", 1)[0] for text in coverage.read_findings(log, world)]
		unmet = coverage.report(world, coverage.read_log(log, world)[0], walked).sometimes_unmet
		if unmet:
			noticed.append("must happen but never did: " + ", ".join(unmet))
		if done.returncode and not noticed:
			noticed.append("the run ended with an error")
		stopped = fault.startswith("double:") and not noticed and not coverage.records(log, "planted", world)
		return Planted(fault, noticed, stopped)

	sound = play("")
	if sound.noticed:
		raise AlreadyRed("the run is red before anything is broken: " + sound.noticed[0])
	with ThreadPoolExecutor(jobs) as pool:
		return list(pool.map(play, only or faults(world)))


def to_text(world: World, results: list[Planted]) -> str:
	missed = [result for result in results if not result.noticed and not result.stopped]
	harmless = sum(result.stopped for result in results)
	lines = []
	for result in results:
		kind, _, event = result.fault.partition(":")
		by = "harmless, the system refuses the second time" if result.stopped else result.noticed[0] if result.noticed else f"NOBODY NOTICED; {ADVICE[kind]}"
		more = f" (and {len(result.noticed) - 1} more)" if len(result.noticed) > 1 else ""
		lines.append(f"{event} {KINDS[kind]}: {by[:150]}{more}")
	lines += ["", f"{len(results)} faults planted, {len(results) - len(missed) - harmless} noticed, {harmless} harmless, {len(missed)} not noticed"]
	for rule in world.rules:
		if not any(text.startswith(f"rule {rule.id} broken") for result in results for text in result.noticed):
			lines.append(f"rule {rule.id}: no planted fault made it fail. Break the system by hand once to see that it can.")
	return "\n".join(lines)
