"""Toy shop adapters that misbehave in one way each."""

from examples.toyshop.adapter import ShopAdapter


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
