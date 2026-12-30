"""How journey-explorer talks to the toy shop. Write one of these for your own system."""

import os

from .shop import Refused, Shop


class ShopAdapter:
	def setup(self):
		self.shop = None

	def initial(self):
		self.shop = Shop()

	def enabled(self, event):
		# The courier is switched off unless you ask for it, so you can see a step that must happen and never does.
		return event != "deliver" or os.environ.get("TOYSHOP_COURIER") == "on"

	def act(self, event, actor, params, pick):
		try:
			self.shop.do(actor, event, params)
		except Refused as why:
			return "refused", str(why)
		return "done"

	def observe(self):
		return {"Lead": self.shop.lead, "Order": self.shop.order}

	def rules(self):
		return ["R2"]

	def check(self, rule_id):
		if rule_id == "R2" and self.shop.order == "cancelled" and self.shop.money:
			return [f"cancelled order still holds {self.shop.money}"]
		return []

	def look(self, actor, view):
		getattr(self.shop, view)()

	def next_journey(self):
		self.shop.next_customer()

	def drain(self):
		pass

	def leftovers(self):
		return []

	def teardown(self):
		self.shop = None
