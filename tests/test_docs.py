"""The guides must not promise what the tool does not do."""

import re

import pytest
import yaml

from journey_explorer import model, tree, variations
from journey_explorer.__main__ import main

from .conftest import ROOT

PAGES = [ROOT / "README.md", *sorted((ROOT / "docs").glob("*.md")), *sorted((ROOT / "skills").glob("*/SKILL.md"))]
BLOCKS = [(page.name, yaml.safe_load(text)) for page in PAGES for text in re.findall(r"```yaml\n(.*?)```", page.read_text(encoding="utf-8"), re.S)]


@pytest.mark.parametrize("name, block", [(name, block) for name, block in BLOCKS if "options" in block])
def test_variation_files_in_the_guides_are_right(name, block):
	answers = {idea: [{"text": "x", "probability": 0.05}] for idea in block.get("ideas") or {}}
	assert next(variations.nearest(variations.from_dict(block, answers)))


@pytest.mark.parametrize("name, block", [(name, block) for name, block in BLOCKS if "events" in block and name != "README.md"])
def test_worlds_in_the_guides_are_right(name, block):
	world = model.from_dict(block)
	walked = tree.walk(world)
	assert model.problems(world) == [] and not walked.unreachable and not walked.dead_ends


def test_every_option_in_the_guides_exists(capsys):
	with pytest.raises(SystemExit):
		main(["--help"])
	known = set(re.findall(r"--[a-z-]+", capsys.readouterr().out))
	for page in PAGES:
		for line in re.findall(r"^.*journey-explorer (?:\w+) .*$", page.read_text(encoding="utf-8"), re.M):
			used = set(re.findall(r"(?<![\w-])--[a-z][a-z-]*", line.split("journey-explorer ", 1)[1]))
			assert used <= known, (page.name, line)


def test_links_between_the_pages_lead_somewhere():
	for page in PAGES:
		text = page.read_text(encoding="utf-8")
		for link in re.findall(r"\]\((?!https?:)([^)#]*)(?:#[^)]*)?\)", text):
			assert not link or (page.parent / link).exists(), (page.name, link)
		for anchor in re.findall(r"\]\(#([^)]+)\)", text):
			heads = {re.sub(r"[^\w -]", "", head).lower().replace(" ", "-") for head in re.findall(r"^#+ (.+)$", text, re.M)}
			assert anchor in heads, (page.name, anchor)


def test_numbers_in_the_video_guide_are_real(capsys, monkeypatch, tmp_path):
	monkeypatch.chdir(ROOT)
	guide = (ROOT / "docs" / "video-variations.md").read_text(encoding="utf-8")
	files = ["examples/toyshop/ad.yaml", "--ideas", "examples/toyshop/ad_ideas.json", "--seed", "1", "--log", str(tmp_path / "log")]
	for pick in (["pairs"], ["all"]):
		main(["vary", *files, "--pick", *pick])
		out = capsys.readouterr().out
		assert next(line for line in out.splitlines() if "combinations exist" in line) in guide
	main(["vary", *files, "--pick", "best"])
	best = capsys.readouterr().out
	assert "best: score 96.0" in best and "20 tried" in best and "best: score 96.0" in out
	assert "after 20 tries" in guide
