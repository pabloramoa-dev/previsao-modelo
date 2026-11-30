"""Backend de quotas e deduplicação. SQLite apenas para desenvolvimento."""
import os
import sqlite3
from contextlib import contextmanager

URL = os.getenv("SENDER_DATABASE_URL", "")

class Pg:
    def __init__(self, connection):
        self.connection = connection

    def execute(self, sql, args=()):
        if sql == "BEGIN IMMEDIATE":
            # Serializa a reserva por transação, inclusive entre processos.
            return self.connection.execute("SELECT pg_advisory_xact_lock(76381341)")
        sql = sql.replace("?", "%s").replace(
            "datetime('now', '-8 days')", "(CURRENT_TIMESTAMP - INTERVAL '8 days')")
        if "CREATE TABLE IF NOT EXISTS eventos" in sql:
            sql = sql.replace("criado TEXT DEFAULT CURRENT_TIMESTAMP",
                              "criado TIMESTAMPTZ DEFAULT CURRENT_TIMESTAMP")
        return self.connection.execute(sql, args)

@contextmanager
def connect(path, timeout=15):
    if URL:
        import psycopg
        with psycopg.connect(URL, connect_timeout=5) as conn:
            yield Pg(conn)
    else:
        conn = sqlite3.connect(path, timeout=timeout)
        try:
            with conn:
                yield conn
        finally:
            conn.close()
