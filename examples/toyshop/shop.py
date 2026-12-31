"""The system under test: a tiny in-memory shop with bugs you can switch on.

SHOP_BUGS=refund    cancelling a paid order keeps the money
SHOP_BUGS=part_pay  a part payment marks the order fully paid
SHOP_BUGS=old_orders  the list of open orders crashes when an earlier customer has cancelled
SHOP_BUGS=roles     anybody may cancel an order
SHOP_BUGS=early_ship  an order can be shipped before it is paid
SHOP_BUGS=refund_twice  cancelling a cancelled order pays the money out again
SHOP_BUGS=race      two payments at the same moment are both taken
SHOP_BUGS=hang      cancelling a paid order never comes back
"""

import os
import threading
import time


class Refused(Exception):
	"""The shop says no, the way a real app shows an error message."""


class Shop:
	PRICE = 100
	MAY = {
		"win": "Salesperson", "lose": "Salesperson", "pay": "Accounts", "ship": "Picker", "deliver": "Courier", "cancel": "Salesperson",
	}

	def __init__(self):
		self.bugs = set(filter(None, os.environ.get("SHOP_BUGS", "").split(",")))
		self.lock = threading.Lock()
		self.earlier = []
		self.next_customer()

	def next_customer(self):
		if hasattr(self, "order") and self.order:
			self.earlier.append(self.order)
		self.lead = "new"
		self.order = None
		self.money = 0

	def do(self, actor, action, params):
		"""What every screen calls: check who asks, then act."""
		if not (action == "cancel" and "roles" in self.bugs):
			self._need(actor == self.MAY[action], f"{actor} may not {action}")
		if action == "pay" and "race" in self.bugs:
			return self.pay(**params)
		with self.lock:
			getattr(self, action)(**params)

	def open_orders(self):
		"""The list on the Accounts screen."""
		rows = [order for order in [*self.earlier, self.order] if order in ("placed", "part_paid", "paid")]
		if rows and "old_orders" in self.bugs and "cancelled" in self.earlier:
			raise KeyError("refund")
		return rows

	def win(self):
		self._need(self.lead == "new", "lead is not new")
		self.lead, self.order = "won", "placed"

	def lose(self):
		self._need(self.lead == "new", "lead is not new")
		self.lead = "lost"

	def pay(self, amount):
		self._need(self.order in ("placed", "part_paid"), "nothing to pay")
		if "race" in self.bugs:
			time.sleep(0.002)  # as long as a slow database takes
		if amount == "full" or "part_pay" in self.bugs:
			self.money, self.order = self.PRICE, "paid"
		else:
			self.money = min(self.money + 30, self.PRICE - 1)
			self.order = "part_paid"

	def ship(self):
		self._need(self.order == "paid" or (self.order == "placed" and "early_ship" in self.bugs), "not paid")
		self.order = "shipped"

	def deliver(self):
		self._need(self.order == "shipped", "not shipped")
		self.order = "delivered"

	def cancel(self):
		if self.order == "cancelled" and "refund_twice" in self.bugs:
			self.money -= self.PRICE
			return
		if self.order == "paid" and "hang" in self.bugs:
			time.sleep(60)
		self._need(self.order in ("placed", "part_paid", "paid"), "too late to cancel")
		if not (self.order == "paid" and "refund" in self.bugs):
			self.money = 0
		self.order = "cancelled"

	@staticmethod
	def _need(ok, why):
		if not ok:
			raise Refused(why)
