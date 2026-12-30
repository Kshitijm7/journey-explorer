"""A short ad for the toy shop, drawn by code. `plan` decides everything, `check` judges the plan, `draw` makes the film.

The check looks at the plan and not at the finished film, so hundreds of versions are judged before one is rendered.

	python -m examples.toyshop.ad variation.json ad.svg
"""

import json
import sys
import textwrap
from html import escape
from pathlib import Path

SIZES = {"tall": (1080, 1920), "square": (1080, 1080), "wide": (1920, 1080)}
PAPER = {"sunny": "#FFD54F", "night": "#10203A", "mint": "#BFEBD9"}
INK = {"black": "#111111", "white": "#FFFFFF"}
SHARE = {"hook": 0.3, "product": 0.4, "offer": 0.3}  # of the whole length
MARGIN = 0.05
LETTER = 0.55  # width of a letter as a share of its height


def plan(choice):
	width, height = SIZES[choice["format"]]
	size = round(min(width, height) * 0.09)
	room = int(width * (1 - 2 * MARGIN) / (size * LETTER))
	words = {
		"hook": choice["headline"],
		"product": "Wooden toys that last",
		"offer": " + ".join(["From 9.90", *choice["badges"]]),
	}
	scenes, start = [], 0.0
	for name in choice["scenes"]:
		seconds = choice["length"] * SHARE[name]
		scenes.append({"name": name, "start": round(start, 2), "seconds": round(seconds, 2), "lines": textwrap.wrap(words[name], room)})
		start += seconds
	return {
		"width": width, "height": height, "size": size, "length": choice["length"],
		"paper": PAPER[choice["theme"]], "ink": INK[choice["ink"]], "scenes": scenes,
	}


def check(choice):
	film = plan(choice)
	problems, slack = [], []
	contrast = _contrast(film["paper"], film["ink"])
	if contrast < 4.5:
		problems.append(f"text is hard to see: contrast {contrast:.1f}, needs 4.5")
	for scene in film["scenes"]:
		needed = 0.5 + 0.3 * len(" ".join(scene["lines"]).split())
		slack.append(scene["seconds"] - needed)
		if slack[-1] < 0:
			problems.append(f"{scene['name']} is too short to read: {scene['seconds']} s, needs {needed:.1f} s")
		if len(scene["lines"]) > 2:
			problems.append(f"{scene['name']} needs {len(scene['lines'])} lines, there is room for 2")
	calm = max(0, 1 - abs(min(slack) - 1.5) / 5)  # neither rushed nor slow
	return {"problems": problems, "score": round(50 * min(contrast / 12, 1) + 50 * calm, 1)}


def draw(choice):
	"""The film as an SVG that plays in any browser."""
	film = plan(choice)
	width, height, size = film["width"], film["height"], film["size"]
	parts = [
		f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" font-family="Arial, sans-serif" font-size="{size}">',
		f'<rect width="100%" height="100%" fill="{film["paper"]}"/>',
	]
	for scene in film["scenes"]:
		top = height / 2 - (len(scene["lines"]) - 1) * size * 0.6
		text = "".join(
			f'<tspan x="{width / 2}" y="{top + n * size * 1.2:.0f}">{escape(line)}</tspan>' for n, line in enumerate(scene["lines"])
		)
		parts.append(
			f'<text text-anchor="middle" fill="{film["ink"]}" visibility="hidden">{text}'
			f'<set attributeName="visibility" to="visible" begin="{scene["start"]}s" dur="{scene["seconds"]}s"/></text>'
		)
	return "\n".join([*parts, "</svg>"])


def _contrast(one, two):
	"""Contrast ratio of two colours as WCAG defines it, from 1 to 21."""

	def light(colour):
		parts = [int(colour[n : n + 2], 16) / 255 for n in (1, 3, 5)]
		red, green, blue = (part / 12.92 if part <= 0.04045 else ((part + 0.055) / 1.055) ** 2.4 for part in parts)
		return 0.2126 * red + 0.7152 * green + 0.0722 * blue

	high, low = sorted((light(one), light(two)), reverse=True)
	return (high + 0.05) / (low + 0.05)


if __name__ == "__main__":
	wanted = json.loads(Path(sys.argv[1]).read_text(encoding="utf-8"))
	Path(sys.argv[2]).write_text(draw(wanted), encoding="utf-8")
	print(json.dumps(check(wanted)))
