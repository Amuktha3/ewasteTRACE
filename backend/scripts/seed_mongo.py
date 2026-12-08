"""Load the evidence documents into MongoDB (the real setup).

    python scripts/seed_mongo.py            # uses MONGO_URI / MONGO_DATABASE from backend/.env
Equivalent to:
    mongoimport --db ewastetrace --collection evidence_documents --jsonArray --drop --file database/mongodb_evidence_documents.json
"""
import sys
from pathlib import Path

from bson import json_util
from pymongo import MongoClient

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app import config  # noqa: E402

SEED = Path(__file__).resolve().parents[2] / 'database' / 'mongodb_evidence_documents.json'


def main():
    docs = json_util.loads(SEED.read_text(encoding='utf-8'))
    col = MongoClient(config.MONGO_URI)[config.MONGO_DATABASE]['evidence_documents']
    col.drop()
    col.insert_many(docs)
    col.create_index('evidence_id')
    col.create_index('batch_id')
    print(f'Inserted {col.count_documents({})} evidence documents into {config.MONGO_DATABASE}.evidence_documents')


if __name__ == '__main__':
    main()
