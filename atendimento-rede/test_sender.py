import os
import sqlite3
import tempfile
import unittest
from datetime import datetime
from unittest.mock import patch

os.environ["INSTAGRAM_CONTAS"] = "{}"
os.environ.pop("SENDER_DATABASE_URL", None)
TEMP = tempfile.TemporaryDirectory()
os.environ["ATENDIMENTO_DB"] = os.path.join(TEMP.name, "sender.sqlite")
import app


class SenderTests(unittest.TestCase):
    def setUp(self):
        with sqlite3.connect(app.DATABASE) as db:
            db.execute("DELETE FROM eventos")
            db.execute("DELETE FROM quotas")
        self.now = datetime(2026, 11, 30, 16, tzinfo=app.TIME_ZONE)

    def claim(self, number, person="p", follows=False, handle="previsaopr"):
        with sqlite3.connect(app.DATABASE) as db:
            return app.reserve(db, (handle, "messages", str(number)), person, follows, self.now)

    def test_non_follower(self):
        self.assertEqual([self.claim(i) for i in range(4)], [True, True, True, False])

    def test_follower(self):
        self.assertTrue(all(self.claim(i, follows=True) for i in range(10)))
        self.assertFalse(self.claim(10, follows=True))

    def test_duplicate(self):
        self.assertTrue(self.claim(1))
        self.assertFalse(self.claim(1))

    def test_hour_and_profile_isolation(self):
        self.assertTrue(all(self.claim(i, str(i)) for i in range(100)))
        self.assertFalse(self.claim(101, "new"))
        self.assertTrue(self.claim(101, "new", handle="previsaors"))

    def test_catalogs(self):
        self.assertEqual(len(app.CATALOG["previsaoba"]), 417)
        self.assertEqual(len(app.CATALOG["previsaors"]), 497)
        self.assertEqual(app.CATALOG["tempobsb"], app.CATALOG["previsaobsb"])
        self.assertTrue(app.places("previsaoba", "Salvador"))

    def test_expanded_catalogs(self):
        self.assertEqual(len(app.CATALOG["previsaomg"]), 853)
        self.assertEqual(len(app.CATALOG["previsaopr"]), 399)
        self.assertGreaterEqual(len(app.CATALOG["otemposp"]), 645)
        self.assertTrue(app.places("previsaopr", "Abatiá"))
        self.assertEqual(len(app.places("otemposp", "Tremembé")), 2)

    def test_daily_limit(self):
        with patch.object(app, "PROFILE_HOURLY", 2000):
            self.assertTrue(all(self.claim(i, str(i)) for i in range(1000)))
            self.assertFalse(self.claim(1001, "new"))

    def test_official_alert_exact_ibge(self):
        from avisos import cap
        raw = """<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2">
        <identifier>1</identifier><sender>defesa-civil</sender><status>Actual</status>
        <msgType>Alert</msgType><scope>Public</scope><sent>2026-11-30T15:00:00-03:00</sent>
        <info><event>Chuva intensa</event><severity>Severe</severity>
        <expires>2026-11-30T20:00:00-03:00</expires>
        <area><geocode><valueName>IBGE</valueName><value>4106902</value></geocode></area>
        </info></alert>"""
        self.assertEqual(len(cap(raw, "4106902", self.now)), 1)
        self.assertEqual(cap(raw, "3304557", self.now), [])

    def test_new_accounts_paused(self):
        with patch.object(app, "ENABLED_NEW", set()):
            self.assertFalse(app.enabled("tempobsb"))
            self.assertFalse(app.enabled("previsaoba"))
            self.assertFalse(app.enabled("previsaobsb"))
            self.assertTrue(app.enabled("previsaopr"))


if __name__ == "__main__":
    unittest.main()
