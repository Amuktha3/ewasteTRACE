"""Relational access layer.

All SQL in the app is written once with %s placeholders in a portable subset of SQL that runs on
MySQL 8 and on SQLite (used for the offline demo mode and the tests). Values coming back are
normalised: DECIMAL -> float, DATETIME -> datetime, DATE -> date.
"""
import datetime as dt
import decimal
import json
import re
import sqlite3

from . import config

_DT = re.compile(r'^\d{4}-\d{2}-\d{2}[ T]\d{2}:\d{2}:\d{2}(\.\d+)?$')
_D = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def _out(v):
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, str):
        if _DT.match(v):
            return dt.datetime.fromisoformat(v.replace('T', ' '))
        if _D.match(v):
            return dt.date.fromisoformat(v)
    return v


def _in(v, kind):
    if isinstance(v, (dict, list)):
        return json.dumps(v, default=str, ensure_ascii=False)
    if isinstance(v, bool):
        return int(v)
    if kind == 'sqlite':
        if isinstance(v, dt.datetime):
            return v.strftime('%Y-%m-%d %H:%M:%S')
        if isinstance(v, dt.date):
            return v.isoformat()
    return v


class Database:
    def __init__(self, conn, kind):
        self.conn, self.kind = conn, kind

    def _sql(self, sql):
        return sql.replace('%s', '?') if self.kind == 'sqlite' else sql

    def _cur(self, sql, params):
        cur = self.conn.cursor()
        cur.execute(self._sql(sql), tuple(_in(p, self.kind) for p in params))
        return cur

    def all(self, sql, params=()):
        cur = self._cur(sql, params)
        rows = cur.fetchall()
        if self.kind == 'sqlite':
            cols = [c[0] for c in cur.description]
            return [{c: _out(v) for c, v in zip(cols, r)} for r in rows]
        return [{k: _out(v) for k, v in r.items()} for r in rows]

    def one(self, sql, params=()):
        rows = self.all(sql, params)
        return rows[0] if rows else None

    def scalar(self, sql, params=()):
        row = self.one(sql, params)
        return next(iter(row.values())) if row else None

    def execute(self, sql, params=()):
        cur = self._cur(sql, params)
        return cur.lastrowid

    def insert(self, table, row):
        cols = list(row)
        sql = f"INSERT INTO `{table}` ({', '.join('`%s`' % c for c in cols)}) VALUES ({', '.join(['%s'] * len(cols))})"
        return self.execute(sql, [row[c] for c in cols])

    def update(self, table, key_col, key, changes):
        sets = ', '.join(f'`{c}` = %s' for c in changes)
        self.execute(f'UPDATE `{table}` SET {sets} WHERE `{key_col}` = %s', [*changes.values(), key])

    def commit(self):
        self.conn.commit()

    def rollback(self):
        self.conn.rollback()

    def close(self):
        self.conn.close()


import logging
import threading

log = logging.getLogger('ewastetrace')
STATE = {'active': None, 'reason': None}  # which database is really in use, and why
_lock = threading.Lock()


def _sqlite():
    conn = sqlite3.connect(str(config.SQLITE_PATH), timeout=30, check_same_thread=False)
    conn.execute('PRAGMA foreign_keys = ON')
    return Database(conn, 'sqlite')


def _mysql():
    import pymysql  # imported lazily so the offline mode needs no MySQL driver
    conn = pymysql.connect(**config.MYSQL, charset='utf8mb4', autocommit=False, connect_timeout=5,
                           cursorclass=pymysql.cursors.DictCursor)
    d = Database(conn, 'mysql')
    d.scalar('SELECT COUNT(*) FROM BATCH')  # fails fast if the schema/data are not loaded
    return d


def _use_offline(reason):
    from .offline_data import ensure
    ensure(config.SQLITE_PATH, config.FILESTORE_PATH)
    STATE.update(active='sqlite', reason=reason)
    log.warning('MySQL not usable (%s). Using the offline SQLite copy of the seed data instead.', reason)


def connect():
    with _lock:
        if STATE['active'] is None:
            if config.DB_BACKEND == 'sqlite':
                from .offline_data import ensure
                ensure(config.SQLITE_PATH, config.FILESTORE_PATH)
                STATE.update(active='sqlite', reason=None)
            else:
                try:
                    _mysql().close()
                    STATE.update(active='mysql', reason=None)
                except Exception as exc:
                    if config.STRICT_BACKENDS:
                        raise
                    from .errors import explain
                    _use_offline(explain(exc))
    if STATE['active'] == 'sqlite':
        return _sqlite()
    return _mysql()


def get_db():
    """FastAPI dependency: one connection per request, committed on success."""
    db = connect()
    try:
        yield db
        db.commit()
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()


def parse_json(v):
    if v is None or isinstance(v, (dict, list)):
        return v
    try:
        return json.loads(v)
    except (TypeError, ValueError):
        return v
