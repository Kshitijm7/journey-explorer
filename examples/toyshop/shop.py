"""The system under test: a tiny in-memory shop with two bugs you can switch on.

SHOP_BUGS=refund    cancelling a paid order keeps the money
SHOP_BUGS=part_pay  a part payment marks the order fully paid
"""

import os


class Refused(Exception):
	"""The shop says no, the way a real app shows an error message."""


class Shop:
	PRICE = 100

	def __init__(self):
		self.bugs = set(filter(None, os.environ.get("SHOP_BUGS", "").split(",")))
		self.lead = "new"
		self.order = None
		self.money = 0

	def win(self):
		self._need(self.lead == "new", "lead is not new")
		self.lead, self.order = "won", "placed"

	def lose(self):
		self._need(self.lead == "new", "lead is not new")
		self.lead = "lost"

	def pay(self, amount):
		self._need(self.order in ("placed", "part_paid"), "nothing to pay")
		if amount == "full" or "part_pay" in self.bugs:
			self.money, self.order = self.PRICE, "paid"
		else:
			self.money = min(self.money + 30, self.PRICE - 1)
			self.order = "part_paid"

	def ship(self):
		self._need(self.order == "paid", "not paid")
		self.order = "shipped"

	def deliver(self):
		self._need(self.order == "shipped", "not shipped")
		self.order = "delivered"

	def cancel(self):
		self._need(self.order in ("placed", "part_paid", "paid"), "too late to cancel")
		if not (self.order == "paid" and "refund" in self.bugs):
			self.money = 0
		self.order = "cancelled"

	@staticmethod
	def _need(ok, why):
		if not ok:
			raise Refused(why)
