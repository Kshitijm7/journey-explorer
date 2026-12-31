"""Toy shop adapters that misbehave in one way each."""

import time
from collections import Counter

from examples.toyshop.adapter import ShopAdapter
from journey_explorer.simulate import ModelAdapter


class NoReturn(ShopAdapter):
	def act(self, event, actor, params, pick):
		super().act(event, actor, params, pick)


class ChangesThenRefuses(ShopAdapter):
	def act(self, event, actor, params, pick):
		outcome = super().act(event, actor, params, pick)
		return "refused" if event == "cancel" else outcome


class BrokenAtTheStart(ShopAdapter):
	def check(self, rule_id):
		return ["left over from yesterday"] if rule_id == "R2" and self.shop.lead == "new" else []


class NoStock(ShopAdapter):
	def act(self, event, actor, params, pick):
		return ("refused", "no stock") if event == "ship" else super().act(event, actor, params, pick)


class OddPair(ShopAdapter):
	def act(self, event, actor, params, pick):
		return ("done", "all good")


class ForgetsARule(ShopAdapter):
	def rules(self):
		return []


class ListsNoRules(ShopAdapter):
	rules = None


class Unsure(ShopAdapter):
	"""The answer to a payment gets lost on the way, whether it was taken or not."""

	def act(self, event, actor, params, pick):
		if event != "pay":
			return super().act(event, actor, params, pick)
		if pick % 2:
			super().act(event, actor, params, pick)
		return ("unknown", "connection closed")


class NoSignals(ShopAdapter):
	"""As on Windows, where a hanging call cannot be interrupted."""

	def setup(self):
		import signal

		if hasattr(signal, "SIGALRM"):
			del signal.SIGALRM
		super().setup()


class Follows(ModelAdapter):
	"""Follows the model, except for the events a test names."""

	refuses, crashes, off, lands_wrong, calls = set(), set(), set(), set(), Counter()

	def setup(self):
		self.calls["setup"] += 1

	def enabled(self, event):
		return event not in self.off

	def act(self, event, actor, params, pick):
		if event in self.crashes:
			raise RuntimeError(f"{event} crashed")
		if event in self.refuses:
			return "refused"
		outcome = super().act(event, actor, params, pick)
		if event in self.lands_wrong:
			self.state = {"X": self.world.entities["X"].final[0]}
		return outcome

	def drain(self):
		self.calls["drain"] += 1

	def leftovers(self):
		self.calls["leftovers"] += 1
		return []

	def teardown(self):
		self.calls["teardown"] += 1


class RefusesTooLate(ShopAdapter):
	"""Lets the wrong person cancel, and says no afterwards."""

	def act(self, event, actor, params, pick):
		if event == "cancel" and actor != "Salesperson":
			super().act(event, "Salesperson", params, pick)
			return "refused"
		return super().act(event, actor, params, pick)


class CannotGoOn(ShopAdapter):
	next_journey = look = None


class CrashesOnPart(ShopAdapter):
	def act(self, event, actor, params, pick):
		if params.get("amount") == "part":
			raise RuntimeError("no change for that")
		return super().act(event, actor, params, pick)


class Slow(ShopAdapter):
	"""Takes its time, so that a run can be cut off in the middle."""

	def act(self, event, actor, params, pick):
		time.sleep(0.1)
		return super().act(event, actor, params, pick)


class OnlyParts(ShopAdapter):
	"""Refuses to take the whole amount at once."""

	def act(self, event, actor, params, pick):
		if params.get("amount") == "full" and self.shop.order == "placed":
			return "refused", "in two parts, please"
		return super().act(event, actor, params, pick)


class NoTill(ShopAdapter):
	"""Knows that paying cannot be tried in this test."""

	def act(self, event, actor, params, pick):
		return ("skipped", "no till here") if event == "pay" else super().act(event, actor, params, pick)


class OneSession(ShopAdapter):
	"""Says it has sessions, and gives everybody the same one."""

	def session(self, actor):
		return self


class AlreadyDone(ShopAdapter):
	def act(self, event, actor, params, pick):
		if event == "cancel" and self.shop.order == "cancelled":
			return "done"
		return super().act(event, actor, params, pick)


class RefusesToPay(ShopAdapter):
	def act(self, event, actor, params, pick):
		return "refused" if event == "pay" else super().act(event, actor, params, pick)


class CourierRefusedToPay(ShopAdapter):
	def act(self, event, actor, params, pick):
		return "refused" if event == "pay" and actor == "Courier" else super().act(event, actor, params, pick)
