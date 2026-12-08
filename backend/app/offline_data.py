"""Build the offline demo databases from the seed files (no MySQL / MongoDB needed).

    python scripts/init_offline.py          # creates backend/data/ewastetrace.db and evidence_store.json
"""
import csv
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]  # ewastetrace/
SEED = ROOT / 'database'
DATA = Path(__file__).resolve().parents[1] / 'data'  # backend/data
TABLES = ['ORGANIZATION', 'USER', 'FACILITY', 'BATCH', 'LIFECYCLE_EVENT', 'BATCH_RELATIONSHIP', 'EVIDENCE',
          'EPR_CERTIFICATE', 'CERTIFICATE_CLAIM', 'RECONCILIATION_FINDING', 'INVESTIGATION', 'RISK_ASSESSMENT',
          'RECOMMENDATION', 'AUDIT_LOG']


def ext_json(v):
    if isinstance(v, dict):
        if set(v) == {'$oid'}:
            return v['$oid']
        if set(v) == {'$date'}:
            return v['$date'][:19].replace('T', ' ')
        return {k: ext_json(x) for k, x in v.items()}
    if isinstance(v, list):
        return [ext_json(x) for x in v]
    return v


def ensure(db_path, store_path):
    """Build whichever offline file is missing (used by the automatic fallback)."""
    db_path, store_path = Path(db_path), Path(store_path)
    if not db_path.exists() or db_path.stat().st_size == 0:
        build_db(db_path)
    if not store_path.exists():
        build_store(store_path)


def build_db(db_path):
    db_path = Path(db_path)
    db_path.parent.mkdir(parents=True, exist_ok=True)
    if db_path.exists():
        db_path.unlink()
    con = sqlite3.connect(db_path)
    con.executescript((SEED / 'sqlite_schema.sql').read_text(encoding='utf-8'))
    con.execute('PRAGMA foreign_keys = ON')
    for t in TABLES:
        with open(SEED / 'csv' / f'{t}.csv', encoding='utf-8') as fh:
            r = csv.reader(fh)
            hdr = next(r)
            con.executemany(f'INSERT INTO "{t}" ({",".join(hdr)}) VALUES ({",".join("?" * len(hdr))})',
                            [[None if v == '' else v for v in row] for row in r])
    con.commit()
    bad = con.execute('PRAGMA foreign_key_check').fetchall()
    con.close()
    print(f'SQLite database : {db_path}  (FK problems: {len(bad)})')


def build_store(store_path):
    store_path = Path(store_path)
    store_path.parent.mkdir(parents=True, exist_ok=True)
    docs = ext_json(json.loads((SEED / 'mongodb_evidence_documents.json').read_text(encoding='utf-8')))
    store_path.write_text(json.dumps(docs, ensure_ascii=False), encoding='utf-8')
    print(f'Document store  : {store_path}  ({len(docs)} documents)')


def main(db_path=None, store_path=None):
    build_db(db_path or DATA / 'ewastetrace.db')
    build_store(store_path or DATA / 'evidence_store.json')


if __name__ == '__main__':
    main(*sys.argv[1:])
