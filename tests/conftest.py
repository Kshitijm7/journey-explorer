import os
import subprocess
import sys
from pathlib import Path

import pytest

from journey_explorer import codegen
from journey_explorer.model import load

ROOT = Path(__file__).resolve().parents[1]
WORLD = ROOT / "examples" / "toyshop" / "world.yaml"


@pytest.fixture
def world():
	return load(WORLD)


@pytest.fixture
def run_shop(tmp_path, world):
	"""Generate the toy shop test, run it with the given bugs, return (exit code, output, log path)."""

	def go(bugs="", mode="guard", examples=60, adapter=None, courier="", seed=None, planned="on", again=False, **more):
		test = ROOT / "examples" / "toyshop" / f"test_gen_{os.getpid()}.py"
		codegen.generate(world, test, adapter=adapter, mode=mode, max_examples=examples, steps=12)
		log = tmp_path / "journeys.jsonl"
		env = {**os.environ, "SHOP_BUGS": bugs, "TOYSHOP_COURIER": courier, "JOURNEY_LOG": str(log), "JOURNEY_PLANNED": planned, **more}
		if not again:
			log.unlink(missing_ok=True)
		if seed is not None:
			env["JOURNEY_SEED"] = str(seed)
		try:
			done = subprocess.run(
				[sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test)],
				cwd=ROOT, env=env, capture_output=True, text=True,
			)
		finally:
			test.unlink(missing_ok=True)
		return done.returncode, done.stdout + done.stderr, log

	return go


@pytest.fixture
def shop_command(world):
	"""A command that plays the generated test for the world as it is when called."""
	test = ROOT / "examples" / "toyshop" / f"test_gen_command_{os.getpid()}.py"

	def go():
		codegen.generate(world, test)
		return [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(test)]

	yield go
	test.unlink(missing_ok=True)
