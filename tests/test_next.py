import json
from pathlib import Path

from journey_explorer import coverage, next as next_items, tree
from journey_explorer.__main__ import main

ROOT = Path(__file__).resolve().parents[1]


def test_failures_rank_first(world):
	walked = tree.walk(world)
	items = next_items.rank(world, walked, coverage.Coverage(sometimes_unmet=["Order:shipped-deliver"]), failures=["rule R2 broken"])
	assert items[0].text == "rule R2 broken"
	assert [item.priority for item in items] == sorted(item.priority for item in items)
	assert any("unreachable state: Order:returned" in item.text for item in items)


def test_cli_check_and_tree(capsys):
	world = str(ROOT / "examples" / "toyshop" / "world.yaml")
	assert main(["check", world]) == 0
	assert "warning: rule R2 has no decision ref" in capsys.readouterr().out
	assert main(["tree", world]) == 0
	assert "unreachable: ['Order:returned']" in capsys.readouterr().out


def test_plugin_manifest_and_skills():
	manifest = json.loads((ROOT / ".claude-plugin" / "plugin.json").read_text(encoding="utf-8"))
	assert manifest["name"] == "journey-explorer"
	json.loads((ROOT / ".claude-plugin" / "marketplace.json").read_text(encoding="utf-8"))
	skills = list((ROOT / "skills").glob("*/SKILL.md"))
	assert len(skills) >= 5
	for skill in skills:
		head = skill.read_text(encoding="utf-8").split("---")[1]
		assert "name:" in head and "description:" in head
