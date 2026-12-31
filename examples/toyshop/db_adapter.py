"""The toy shop on a real database, where two people have a connection each.

This is what `together` needs: `session(actor)` opens a connection of its own in the thread of each person, every step is
committed, so that the other one can see it, and `teardown` removes the data, because no rollback does it any more.
SHOP_BUGS=race reads and writes without a lock in between, as code does that checks first and saves later.
"""

import os
import sqlite3
import tempfile
import time
from pathlib import Path

from .shop import Refused, Shop

FIELDS = ("lead", '"order"', "money")


class DbAdapter:
	def setup(self):
		self.folder = tempfile.TemporaryDirectory()
		self.file = Path(self.folder.name) / "shop.db"
		self.desk = Desk(self.file)

	def initial(self):
		self.desk.db.execute('create table shop (lead text, "order" text, money integer)')
		self.desk.db.execute("insert into shop values ('new', null, 0)")

	def enabled(self, event):
		return event != "deliver" or os.environ.get("TOYSHOP_COURIER") == "on"

	def session(self, actor):
		return Desk(self.file)

	def act(self, event, actor, params, pick):
		return self.desk.act(event, actor, params, pick)

	def observe(self):
		lead, order, _ = self.desk.read()
		return {"Lead": lead, "Order": order}

	def rules(self):
		return ["R2"]

	def check(self, rule_id):
		_, order, money = self.desk.read()
		return [f"cancelled order still holds {money}"] if rule_id == "R2" and order == "cancelled" and money else []

	def drain(self):
		pass

	def leftovers(self):
		return []

	def teardown(self):
		self.desk.close()  # first, because an open file cannot be deleted on Windows
		self.folder.cleanup()


class Desk:
	"""One person's connection to the shop."""

	def __init__(self, file):
		self.db = sqlite3.connect(file, isolation_level=None, timeout=10)

	def close(self):
		self.db.close()

	def read(self):
		return self.db.execute(f"select {', '.join(FIELDS)} from shop").fetchone()

	def act(self, event, actor, params, pick):
		shop = Shop()  # the rules of the shop; what it knows comes from the database
		careless = "race" in shop.bugs
		if not careless:
			self.db.execute("begin immediate")  # from here on, the other person waits
		try:
			shop.lead, shop.order, shop.money = self.read()
			shop.do(actor, event, params)
			if careless:
				time.sleep(0.005)
			self.db.execute(f"update shop set {', '.join(f'{field} = ?' for field in FIELDS)}", (shop.lead, shop.order, shop.money))
			return "done"
		except Refused as why:
			return "refused", str(why)
		finally:
			if self.db.in_transaction:
				self.db.execute("commit")
