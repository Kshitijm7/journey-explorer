"""How journey-explorer talks to the toy shop. Write one of these for your own system."""

from .shop import Refused, Shop


class ShopAdapter:
	def setup(self):
		self.shop = None

	def initial(self):
		self.shop = Shop()

	def enabled(self, event):
		# The courier service is switched off in this example, so delivery never happens.
		return event != "deliver"

	def act(self, event, actor, params, pick):
		try:
			getattr(self.shop, event)(**params)
		except Refused:
			return "refused"
		return "done"

	def observe(self):
		return {"Lead": self.shop.lead, "Order": self.shop.order}

	def check(self, rule_id):
		if rule_id == "R2" and self.shop.order == "cancelled" and self.shop.money:
			return [f"cancelled order still holds {self.shop.money}"]
		return []

	def drain(self):
		pass

	def leftovers(self):
		return []

	def teardown(self):
		self.shop = None
