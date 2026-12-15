"""Bounded PostgreSQL pool. All transactions use the existing production tables."""
from contextlib import contextmanager


class Database:
    def __init__(self, settings):
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool
        self.pool = ConnectionPool(settings.db_url, kwargs={
            "user": settings.db_user, "password": settings.db_password,
            "row_factory": dict_row, "connect_timeout": 5,
            "options": "-c statement_timeout=10000 -c lock_timeout=5000",
        }, min_size=1, max_size=5, timeout=5, open=False)

    def open(self):
        self.pool.open(wait=True, timeout=10)

    def close(self):
        self.pool.close()

    @contextmanager
    def tx(self):
        with self.pool.connection() as conn:
            yield conn
