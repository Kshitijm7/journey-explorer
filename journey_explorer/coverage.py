"""Which branches of the tree the real runs reached, from the generated test's journey log."""

from __future__ import annotations

import json
from collections import Counter, deque
from dataclasses import dataclass, field
from pathlib import Path

from .model import World, apply, edge_id, enabled, start
from .tree import MAX_STATES, Tree

KEYS = ("story", "i", "event", "actor", "params", "pick", "outcome", "before", "after", "predicted")
OPTIONAL = ("kind", "round", "reason", "journey", "seconds")
NOTES = {"finding", "butterfly", "begin", "planted", "run", "story_end"}  # lines that are no steps
PARTS = ("planned", "moments", "together", "random")


@dataclass
class Step:
	story: int
	i: int
	event: str
	actor: str
	params: dict
	pick: int
	outcome: str
	before: dict
	after: dict
	predicted: dict
	kind: str = "step"
	round: str | None = None
	reason: str | None = None
	journey: int = 1
	seconds: float | None = field(default=None, compare=False)


@dataclass
class Coverage:
	"""Every branch of the tree stands in exactly one of drifted, reached, refused, unknown, skipped, off, behind and unreached."""

	drifted: set[str] = field(default_factory=set)
	reached: set[str] = field(default_factory=set)
	refused: dict[str, int] = field(default_factory=dict)
	unknown: set[str] = field(default_factory=set)  # the answer never came: hung, crashed or lost
	skipped: dict[str, int] = field(default_factory=dict)  # left out by the adapter, so not tested
	off: set[str] = field(default_factory=set)
	behind: dict[str, tuple[str, str]] = field(default_factory=dict)  # not reached: (the step in front of it, what became of that)
	unreached: set[str] = field(default_factory=set)
	reasons: dict[str, list[str]] = field(default_factory=dict)
	outside: set[str] = field(default_factory=set)
	drift: list[Step] = field(default_factory=list)
	sometimes_unmet: list[str] = field(default_factory=list)
	idle: list[str] = field(default_factory=list)  # actors who may do a step and never did, though others did
	slowest: list[tuple[str, float, int]] = field(default_factory=list)  # (event, seconds on average, how often)
	stories: int = 0
	walks: int = 0
	views: dict[tuple[str, str], str] = field(default_factory=dict)  # (actor, view): opened, crashed or never opened
	actors: dict[str, dict[str, str]] = field(default_factory=dict)  # event: {actor: what became of it}
	moments: dict[tuple[str, str], str] = field(default_factory=dict)  # (event, state): refused, wrongly done, not tried, ...
	pairs: dict[tuple[str, str, str], str] = field(default_factory=dict)  # (state, step, step) done at once: broke or not seen to break


def _items(paths, world: World | None = None):
	"""(line number, content or None) of one log or several. Stories of a second log are numbered on, so they do not mix."""
	offset, run = 0, 0
	for at, path in enumerate([paths] if isinstance(paths, (str, Path)) else paths):
		highest = 0
		for number, line in enumerate(Path(path).read_text(encoding="utf-8").splitlines(), start=1):
			if not line.strip():
				continue
			try:
				item = json.loads(line)
			except json.JSONDecodeError:
				item = None
			if isinstance(item, dict):
				for key in ("story", "story_end"):
					if type(item.get(key)) is int:
						highest = max(highest, item[key])
						item[key] += offset
				run += item.get("run") == "begin"  # a log may hold several runs, when the test is started directly
				item["file"], item["run_number"] = at, run
			yield number, item
		offset += highest


def read_log(paths, world: World | None = None) -> tuple[list[Step], list[str]]:
	"""Steps of one log or several; with a world, steps of other worlds sharing the log are left out."""
	steps, warnings, others = [], [], []
	for number, item in _items(paths):
		try:
			if NOTES & set(item):
				continue
			if world and not _mine(item, world):
				others.append(str(item["world"]))
				continue
			steps.append(Step(**{key: item[key] for key in KEYS}, **{key: item[key] for key in OPTIONAL if key in item}))
		except (KeyError, TypeError):
			warnings.append(f"line {number} skipped: not a complete journey step")
	if others:
		warnings.append(f"{len(others)} steps skipped, they belong to another world: {', '.join(sorted(set(others)))}")
	if world:
		foreign = [step.event for step in steps if step.kind != "look" and step.event not in world.events]
		if foreign:
			steps = [step for step in steps if step.kind == "look" or step.event in world.events]
			warnings.append(f"{len(foreign)} steps skipped, their events are not in this world: {', '.join(sorted(set(foreign)))}")
	return steps, warnings


def _mine(item: dict, world: World) -> bool:
	"""A world is known by its adapter; a line that names none is taken as ours."""
	return item.get("world") is None or item["world"] == world.run.get("adapter")


def records(paths, key: str, world: World) -> list[dict]:
	"""Lines of this world's logs that hold this key instead of a journey step."""
	return [item for _, item in _items(paths) if isinstance(item, dict) and key in item and _mine(item, world)]


def shortest_findings(paths, world: World) -> list[dict]:
	"""What was found, one per distinct problem, each with its shortest story and that story's number.

	In guard mode every failing attempt is written at once as a draft. The shortened failure at the end replaces them;
	when the run was cut off before that, the shortest draft of each kind counts.
	"""
	items, shortest = records(paths, "finding", world), {}
	final = {item["run_number"] for item in items if item.get("final")}
	for item in items:
		if item.get("draft") and item["run_number"] in final:
			continue
		problem = item["finding"].split("\n", 1)[0]
		problem = problem.split(": ")[0] if item.get("draft") else problem
		if problem not in shortest or item["finding"].count(" -> ") < shortest[problem]["finding"].count(" -> "):
			shortest[problem] = item
	return list(shortest.values())


def read_findings(paths, world: World) -> list[str]:
	return [item["finding"] for item in shortest_findings(paths, world)]


def how_it_ended(paths, world: World) -> list[str]:
	"""One sentence for each run in these logs that was not played to its end. A run of the same parts that went on counts
	for the one before it."""
	files = [paths] if isinstance(paths, (str, Path)) else list(paths)
	open_, stories, now = {}, Counter(), None
	for _, item in _items(files):
		if not isinstance(item, dict) or not _mine(item, world):
			continue
		if "story_end" in item:
			stories[item["file"], item["round"]] += 1
		if item.get("run") == "begin":  # logs of older versions do not say
			now = (item["file"], tuple(item["parts"]))
			open_[now] = "cut off"
		elif item.get("run") == "end":
			open_[now] = f"stopped after {item['minutes']:g} minutes, not played: {item['left']}" if item["left"] else None
	found = []
	for (at, parts), text in open_.items():
		if text == "cut off":
			text = f"cut off after {sum(stories[at, part] for part in parts)} stories"
		if text:
			where = [Path(files[at]).name] if len(files) > 1 else []
			found.append(": ".join([*where, *([", ".join(parts)] if len(open_) > 1 and len(files) == 1 else []), text]))
	return found


def parts_left(paths, world: World) -> list[str]:
	"""Parts of the run that none of these logs holds."""
	runs = [item for item in records(paths, "run", world) if item["run"] == "begin"]
	there = {part for item in runs for part in item["parts"]}
	asked = {"moments": world.wrong_moment, "together": bool(world.together)}
	return [part for part in PARTS if asked.get(part, True) and part not in there] if runs else []


def times(steps: list[Step], paths, world: World) -> dict:
	"""How long things took: `steps` per event, `step` over all, and what a `story` needs besides its steps."""
	timed = [step for step in steps if step.seconds is not None]
	if not timed:
		return {}
	per_event, per_story = {}, Counter()
	for step in timed:
		per_event.setdefault(step.event, []).append(step.seconds)
		per_story[step.story] += step.seconds
	rest = [max(item["seconds"] - per_story[item["story_end"]], 0) for item in records(paths, "story_end", world)]
	return {
		"steps": {event: sum(seconds) / len(seconds) for event, seconds in per_event.items()},
		"step": sum(step.seconds for step in timed) / len(timed),
		"story": sum(rest) / len(rest) if rest else 0,
	}


def unfinished(path, world: World) -> dict | None:
	"""The step during which the run ended, when a hanging step could not be interrupted."""
	last = None
	for _, last in _items(path):
		pass
	return last if isinstance(last, dict) and "begin" in last and _mine(last, world) else None


def log_finding(path, world: World, story: int, text: str) -> None:
	with open(path, "a", encoding="utf-8") as handle:
		handle.write("\n" + json.dumps({"finding": text, "story": story, "world": world.run.get("adapter")}) + "\n")


def log_mismatches(path, world: World, story: int, found: list[str]) -> None:
	"""Keep the result of a butterfly check; it replaces an earlier one of the same story."""
	with open(path, "a", encoding="utf-8") as handle:
		handle.write("\n" + json.dumps({"butterfly": found, "story": story, "world": world.run.get("adapter")}) + "\n")


def read_mismatches(path, world: World) -> list[str]:
	latest = {item["story"]: item["butterfly"] for item in records(path, "butterfly", world)}
	return [f"story {story}, {text}" for story, found in latest.items() for text in found]


def edge_of(world: World, step: Step) -> str:
	entity = world.events[step.event].entity
	return edge_id(entity, step.before.get(entity), step.event, step.params)


def report(world: World, steps: list[Step], tree: Tree) -> Coverage:
	cov = Coverage(stories=len({step.story for step in steps if step.round != "together"}))
	cov.walks = len({step.story for step in steps if step.round in ("planned", "moments")})
	done, drifted, unknown, off, refused, skipped, reasons = set(), set(), set(), set(), Counter(), Counter(), {}
	for step in steps:
		if step.kind not in ("step", "off"):
			continue
		edge = edge_of(world, step)
		if step.kind == "off":
			off.add(edge)
		elif any(step.after.get(key) != value for key, value in step.predicted.items()):
			cov.drift.append(step)
			drifted.add(edge)
		elif step.outcome == "done":
			done.add(edge)
		elif step.outcome in ("unknown", "crashed"):
			unknown.add(edge)
		else:
			(skipped if step.outcome == "skipped" else refused)[edge] += 1
			if step.reason:
				reasons.setdefault(edge, Counter())[step.reason] += 1
	left = set(tree.edges)
	cov.drifted = left & drifted
	left -= drifted
	cov.reached = left & done
	left -= done
	cov.refused = {edge: refused[edge] for edge in sorted(left & set(refused))}
	left -= set(refused)
	cov.unknown = left & unknown
	left -= unknown
	cov.skipped = {edge: skipped[edge] for edge in sorted(left & set(skipped))}
	left -= set(skipped)
	cov.reasons = {
		edge: [text for text, _ in reasons[edge].most_common(3)] for edge in [*cov.refused, *cov.skipped] if edge in reasons
	}
	cov.off = left & off
	cov.unreached = left - off
	cov.behind = _behind(world, cov)
	cov.unreached -= set(cov.behind)
	cov.outside = (done | drifted) - tree.edges
	looks = {(step.actor, step.event, step.outcome) for step in steps if step.kind == "look"}
	for actor, views in world.views.items():
		for view in views:
			crashed, opened = (actor, view, "crashed") in looks, (actor, view, "done") in looks
			cov.views[actor, view] = "crashed" if crashed else "opened" if opened else "never opened"
	if world.wrong_moment:
		cov.moments = _wrong_moments(world, steps, tree)
	seconds = {}
	for step in steps:
		if step.seconds is not None:
			seconds.setdefault(step.event, []).append(step.seconds)
	slowest = sorted(((event, sum(took) / len(took), len(took)) for event, took in seconds.items()), key=lambda item: -item[1])
	cov.slowest = slowest[:5] if slowest and slowest[0][1] >= 0.05 else []
	did = {(step.event, step.actor) for step in steps if step.kind == "step" and step.outcome == "done"}
	cov.idle = [
		f"{name} by {actor}" for name, event in world.events.items() for actor in event.actors
		if (name, actor) not in did and any((name, other) in did for other in event.actors)
	]
	for step in steps:
		if step.kind == "together":
			first = step.event + (json.dumps(step.params) if step.params else "")
			state = step.before.get(world.events[step.event].entity)
			cov.pairs[state, first, step.reason] = PAIRS.get(step.outcome, "not seen to break")
	if world.wrong_actor:
		cov.actors = _who_did_what(world, steps)
	cov.sometimes_unmet = [
		want for want in world.sometimes if not any(edge == want or edge.startswith(want + "[") for edge in done)
	]
	return cov


PAIRS = {"broke": "broke", "skipped": "left out", "off": "switched off"}


def _behind(world: World, cov: Coverage) -> dict[str, tuple[str, str]]:
	"""Branches nobody could reach, because every way leads through a step that did not work: that step, and what became of it."""
	faults = {edge: "is switched off" for edge in cov.off} | {edge: "was left out by the adapter" for edge in cov.skipped}
	faults |= {edge: "never answered" for edge in cov.unknown} | {edge: "was refused" for edge in cov.refused}
	faults |= {edge: "drifted" for edge in cov.drifted}
	if not faults or not cov.unreached:
		return {}

	def walk(closed):
		"""For each branch that can be reached without the closed ones: the first fault on its shortest way, if any."""
		first = start(world)
		seen, found, queue = {_key(first): None}, {}, deque([first])
		while queue:
			state = queue.popleft()
			fault = seen[_key(state)]
			for name, choice in enabled(world, state):
				entity = world.events[name].entity
				edge = edge_id(entity, state[entity], name, choice)
				found.setdefault(edge, fault)
				new = apply(world, state, name, choice)
				if edge not in closed and _key(new) not in seen and len(seen) < MAX_STATES:
					seen[_key(new)] = fault or (edge if edge in faults else None)
					queue.append(new)
		return found

	still, every = walk(faults), walk(())
	return {edge: (every[edge], faults[every[edge]]) for edge in cov.unreached if edge not in still and every.get(edge)}


def _key(state: dict) -> tuple:
	return tuple(sorted(state.items()))


MOMENTS = ("switched off", "left out", "changed nothing", "refused", "wrongly done")  # the later one wins


def _wrong_moments(world: World, steps: list[Step], tree: Tree) -> dict[tuple[str, str], str]:
	"""For each event, the states of its record in which it can be tried although the model does not allow it."""
	tried = {}
	for step in steps:
		if step.kind != "moment":
			continue
		event = world.events[step.event]
		same = all(step.after.get(name) == value for name, value in step.predicted.items())
		what = {"off": "switched off", "skipped": "left out", "done": "wrongly done"}.get(step.outcome, "refused")
		if step.outcome == "done" and same and event.wrong_moment == "same":
			what = "changed nothing"
		key = (step.event, step.predicted.get(event.entity))
		tried[key] = max(what, tried.get(key, what), key=MOMENTS.index)
	order = list(world.events)
	return dict.fromkeys(sorted(tree.forbidden, key=lambda pair: (order.index(pair[0]), pair[1])), "not tried") | tried


def _who_did_what(world: World, steps: list[Step]) -> dict[str, dict[str, str]]:
	seen = {(step.kind, step.event, step.actor, step.outcome) for step in steps}
	table = {}
	for name, event in world.events.items():
		row = table[name] = {}
		for actor in world.actors:
			if actor in event.actors:
				tried = any(("step", name, actor, outcome) in seen for outcome in ("done", "refused"))
				row[actor] = "allowed" if tried else "allowed, not tried"
			elif ("probe", name, actor, "done") in seen:
				row[actor] = "wrongly done"
			elif ("probe", name, actor, "refused") in seen:
				row[actor] = "refused"
			elif ("probe", name, actor, "skipped") in seen:
				row[actor] = "left out"
			elif actor in world.system:
				row[actor] = "-"
			else:
				row[actor] = "not offered" if set(event.actors) <= set(world.system) else "not tried"
	return table


def summary(cov: Coverage, tree: Tree) -> str:
	"""The honest count: what exists, and what became of it."""
	exist = f"{len(tree.edges)} branches exist" if tree.complete else f"at least {len(tree.edges)} branches exist (the model was not walked to the end)"
	return (
		f"Stories: {cov.stories} ({cov.walks} planned), attempts to shorten a failure included.\n"
		f"{exist}: {len(cov.reached)} played ({100 * len(cov.reached) // (len(tree.edges) or 1)}%), {len(cov.drifted)} drifted, "
		f"{len(cov.refused)} always refused, {len(cov.off)} switched off, {len(cov.unreached)} never tried"
		+ (f", {len(cov.behind)} not reached behind a fault" if cov.behind else "")
		+ (f", {len(cov.skipped)} not tested" if cov.skipped else "")
		+ (f", {len(cov.unknown)} never answered." if cov.unknown else ".")
	)


def refusal(cov: Coverage, edge: str) -> str:
	why = cov.reasons.get(edge)
	return f"{edge} x{cov.refused[edge]}" + (f" ({'; '.join(why)})" if why else "")


def leaving_out(cov: Coverage, edge: str) -> str:
	return f"{edge} x{cov.skipped[edge]}" + (f" ({'; '.join(cov.reasons[edge])})" if edge in cov.reasons else "")


def not_tested(cov: Coverage) -> list[str]:
	return ["Not tested, left out by the adapter: " + ", ".join(leaving_out(cov, edge) for edge in cov.skipped)] if cov.skipped else []


def slow_steps(cov: Coverage) -> list[str]:
	return ["Slowest steps: " + ", ".join(f"{event} {took:.1f} s (x{count})" for event, took, count in cov.slowest)] if cov.slowest else []


def to_markdown(world: World, cov: Coverage, tree: Tree) -> str:
	lines = [summary(cov, tree), ""]
	for label, entries in (
		("Must happen but never did", cov.sometimes_unmet),
		("Drifted (the real state differs from the model)", sorted(cov.drifted)),
		("Always refused", [refusal(cov, edge) for edge in cov.refused]),
		("Never answered (hung, crashed or lost)", sorted(cov.unknown)),
		("Switched off by the adapter", sorted(cov.off)),
		("Never tried", sorted(cov.unreached)),
		("Played outside the tree", sorted(cov.outside)),
	):
		if entries:
			lines.append(f"{label}: " + ", ".join(entries))
	lines += not_tested(cov)
	for fault, why in dict.fromkeys(cov.behind.values()):
		lines.append(f"Not reached, because {fault} {why}: " + ", ".join(sorted(edge for edge, each in cov.behind.items() if each == (fault, why))))
	if cov.idle:
		lines.append("Allowed, but never did it: " + ", ".join(cov.idle))
	if cov.views:
		lines.append("Views: " + ", ".join(f"{view} of {actor} {what}" for (actor, view), what in cov.views.items()))
	if cov.moments:
		what = Counter(cov.moments.values())
		lines.append(
			f"Wrong moments: {len(cov.moments)} exist, {what['refused']} refused, {what['wrongly done']} wrongly done, {what['not tried']} not tried"
			+ "".join(f", {what[label]} {label}" for label in ("changed nothing", "left out", "switched off") if what[label])
		)
		for label in ("wrongly done", "not tried"):
			if what[label]:
				lines.append(f"  {label}: " + ", ".join(f"{name} when {state}" for (name, state), text in cov.moments.items() if text == label))
	if cov.pairs:
		broke = [f"{one} + {two} when {state}" for (state, one, two), text in cov.pairs.items() if text == "broke"]
		away = "".join(f", {n} {label}" for label, n in Counter(cov.pairs.values()).items() if label in ("left out", "switched off"))
		lines.append(f"Two at once: {sum(text in ('broke', 'not seen to break') for text in cov.pairs.values())} pairs tried, {len(broke)} broke" + (": " + ", ".join(broke) if broke else " (not seen, which is not a proof)") + away)
	lines += slow_steps(cov)
	if cov.actors:
		lines += ["", "| event | " + " | ".join(world.actors) + " |", "|---" * (len(world.actors) + 1) + "|"]
		lines += [f"| {name} | " + " | ".join(row.values()) + " |" for name, row in cov.actors.items()]
	return "\n".join(lines)
