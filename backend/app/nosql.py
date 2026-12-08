"""Document store for evidence files and OCR data (MongoDB, or a JSON file in offline demo mode).

Documents are keyed by the 24-hex id that MySQL keeps in EVIDENCE.mongo_document_id.
"""
import base64
import json
import os
import threading
import time

from . import config

COLLECTION = 'evidence_documents'


def new_object_id():
    return '%08x' % int(time.time()) + os.urandom(8).hex()


class MongoStore:
    def __init__(self):
        from pymongo import MongoClient
        self._client = MongoClient(config.MONGO_URI, serverSelectionTimeoutMS=4000)
        self.col = self._client[config.MONGO_DATABASE][COLLECTION]
        self.col.create_index('evidence_id')
        self.col.create_index('batch_id')

    @staticmethod
    def _oid(mid):
        from bson import ObjectId
        return ObjectId(mid) if ObjectId.is_valid(mid) else mid

    def insert(self, doc):
        mid = doc.pop('_id', None) or new_object_id()
        self.col.insert_one({'_id': self._oid(mid), **doc})
        return mid

    def get(self, mid):
        doc = self.col.find_one({'_id': self._oid(mid)})
        if doc:
            doc['_id'] = str(doc['_id'])
            if 'file_data' in doc and doc['file_data'] is not None:
                doc['file_data'] = bytes(doc['file_data'])
        return doc

    def update(self, mid, fields):
        self.col.update_one({'_id': self._oid(mid)}, {'$set': fields})

    def count(self):
        return self.col.count_documents({})

    def ping(self):
        self._client.admin.command('ping')
        return True


class FileStore:
    """Minimal persistent stand-in for MongoDB used by the offline demo mode and tests."""

    def __init__(self, path=None):
        self.path = path or config.FILESTORE_PATH
        self.lock = threading.Lock()
        self.docs = {}
        if os.path.exists(self.path):
            with open(self.path, encoding='utf-8') as fh:
                for d in json.load(fh):
                    self.docs[d['_id']] = d

    def _save(self):
        tmp = str(self.path) + '.tmp'
        with open(tmp, 'w', encoding='utf-8') as fh:
            json.dump(list(self.docs.values()), fh, ensure_ascii=False, default=str)
        os.replace(tmp, self.path)

    @staticmethod
    def _enc(doc):
        d = dict(doc)
        if isinstance(d.get('file_data'), (bytes, bytearray)):
            d['file_data'] = {'$b64': base64.b64encode(d['file_data']).decode()}
        return d

    def insert(self, doc):
        mid = doc.pop('_id', None) or new_object_id()
        with self.lock:
            self.docs[mid] = self._enc({'_id': mid, **doc})
            self._save()
        return mid

    def get(self, mid):
        d = self.docs.get(mid)
        if d is None:
            return None
        d = json.loads(json.dumps(d))
        if isinstance(d.get('file_data'), dict):
            d['file_data'] = base64.b64decode(d['file_data']['$b64'])
        return d

    def update(self, mid, fields):
        with self.lock:
            if mid in self.docs:
                self.docs[mid].update(self._enc(fields))
                self._save()

    def count(self):
        return len(self.docs)

    def ping(self):
        return True


_store = None


STORE_STATE = {'active': None, 'reason': None}


def get_store():
    global _store
    if _store is None:
        if config.DOC_BACKEND == 'file':
            _store = _file_store()
        else:
            try:
                s = MongoStore()
                s.ping()
                if s.count() == 0:
                    raise RuntimeError('MongoDB collection evidence_documents is empty: run python scripts/seed_mongo.py')
                _store = s
                STORE_STATE.update(active='mongo', reason=None)
            except Exception as exc:
                if config.STRICT_BACKENDS:
                    raise
                import logging
                logging.getLogger('ewastetrace').warning('MongoDB not usable (%s). Using the offline document store.', exc)
                _store = _file_store()
                STORE_STATE['reason'] = 'MongoDB not running or not loaded'
    return _store


def _file_store():
    from .offline_data import ensure
    ensure(config.SQLITE_PATH, config.FILESTORE_PATH)
    STORE_STATE['active'] = 'file'
    return FileStore()
