"""Evidence management: upload -> SHA-256 -> MongoDB + OCR -> user review -> verified values; integrity checks."""
import hashlib
import os
import re
from typing import Optional

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import Response

from .. import config
from ..audit import log, now
from ..db import get_db
from ..nosql import get_store
from ..schemas import ReviewIn
from ..security import STAFF, get_current_user, require_roles
from ..services import ocr, verification
from .batches import get_batch_for

router = APIRouter(prefix='/api/evidence', tags=['evidence'])
DOC_TYPES = ('COLLECTION_RECEIPT', 'TRANSPORT_MANIFEST', 'E_WAY_BILL', 'WEIGHBRIDGE_SLIP', 'RECEIVING_REPORT',
             'PROCESSING_REPORT', 'EPR_CERTIFICATE', 'PHOTO', 'OTHER')
EXT = {'application/pdf': '.pdf', 'image/png': '.png', 'image/jpeg': '.jpg'}


def _evidence_for(db, user, eid):
    x = db.one('SELECT * FROM EVIDENCE WHERE evidence_id = %s', (eid,))
    if not x:
        raise HTTPException(404, 'Evidence not found')
    get_batch_for(db, user, x['batch_id'])  # enforces the user's batch scope
    return x


@router.post('', status_code=201)
async def upload(batch_id: str = Form(..., max_length=20), document_type: str = Form(...), event_id: Optional[int] = Form(None),
                 file: UploadFile = File(...), user=Depends(require_roles('ADMIN', 'COLLECTION_AGENCY', 'TRANSPORTER', 'RECYCLER', 'AUDITOR')),
                 db=Depends(get_db)):
    if document_type not in DOC_TYPES:
        raise HTTPException(422, 'Unknown document type')
    b = get_batch_for(db, user, batch_id)
    if event_id:
        ev = db.one('SELECT * FROM LIFECYCLE_EVENT WHERE event_id = %s AND batch_id = %s', (event_id, b['batch_id']))
        if not ev:
            raise HTTPException(422, 'That event does not belong to this batch')
        if user['role'] not in STAFF and ev['organization_id'] != user['organization_id']:
            raise HTTPException(403, 'You can only attach documents to events your organization recorded')
    data = await file.read(config.MAX_UPLOAD_BYTES + 1)
    if len(data) > config.MAX_UPLOAD_BYTES:
        raise HTTPException(413, f'File is larger than {config.MAX_UPLOAD_BYTES // (1024 * 1024)} MB')
    if not data:
        raise HTTPException(422, 'Empty file')
    mime = ocr.sniff_mime(data)  # trust the bytes, not the browser-supplied content type
    if mime is None:
        raise HTTPException(415, 'Only PDF, PNG and JPEG files are accepted')
    sha = hashlib.sha256(data).hexdigest()
    dup = db.one('SELECT evidence_id, batch_id FROM EVIDENCE WHERE sha256_hash = %s', (sha,))
    result = ocr.run_ocr(data, mime) if document_type != 'PHOTO' else {'status': 'NOT_APPLICABLE', 'raw_text': None,
                                                                         'fields': {}, 'confidence': None, 'error': None}
    safe = re.sub(r'[^A-Za-z0-9._-]', '_', os.path.basename(file.filename or 'upload'))[:80]
    fname = f"{b['batch_id']}_{document_type.lower()}_{now():%Y%m%d_%H%M%S}_{safe}"
    if not fname.lower().endswith(EXT[mime]):
        fname += EXT[mime]
    store = get_store()
    mongo_id = store.insert({'batch_id': b['batch_id'], 'event_id': event_id, 'document_type': document_type, 'file_name': fname,
                             'mime_type': mime, 'file_size_bytes': len(data), 'uploaded_at': now().isoformat(),
                             'file_data': data, 'file_body': None,
                             'ocr': None if result['status'] == 'NOT_APPLICABLE' else {
                                 'engine': 'tesseract', 'lang': 'eng', 'status': result['status'],
                                 'mean_confidence': result['confidence'], 'raw_text': result['raw_text'],
                                 'extracted_fields': result['fields'], 'reviewed_fields': None, 'corrections': [],
                                 'reviewed_by': None, 'error': result['error']}})
    row = dict(batch_id=b['batch_id'], event_id=event_id, document_type=document_type, file_name=fname, mime_type=mime,
               file_size_bytes=len(data), sha256_hash=sha, mongo_document_id=mongo_id, uploaded_by=user['user_id'],
               uploaded_at=now(), ocr_status=result['status'], integrity_status='MATCH', last_verified_at=now())
    row['evidence_id'] = db.insert('EVIDENCE', row)
    store.update(mongo_id, {'evidence_id': row['evidence_id']})
    log(db, user['user_id'], 'UPLOAD_EVIDENCE', 'EVIDENCE', row['evidence_id'], None,
        {'document_type': document_type, 'sha256_hash': sha, 'mongo_document_id': mongo_id}, user['ip'])
    res = verification.run(db, None, [b['batch_id']], user_id=user['user_id'], ip=user['ip']) if dup else {'new_findings': []}
    return {'evidence': row, 'ocr': result, 'duplicate_of': dup, 'new_findings': res['new_findings']}


@router.get('')
def list_evidence(batch_id: str, user=Depends(get_current_user), db=Depends(get_db)):
    get_batch_for(db, user, batch_id)
    return db.all('SELECT * FROM EVIDENCE WHERE batch_id = %s ORDER BY uploaded_at', (batch_id,))


@router.get('/{eid}')
def get_evidence(eid: int, user=Depends(get_current_user), db=Depends(get_db)):
    x = _evidence_for(db, user, eid)
    doc = get_store().get(x['mongo_document_id']) or {}
    doc.pop('file_data', None)
    return {'evidence': x, 'document': doc}


@router.get('/{eid}/file')
def download(eid: int, user=Depends(get_current_user), db=Depends(get_db)):
    x = _evidence_for(db, user, eid)
    doc = get_store().get(x['mongo_document_id']) or {}
    if doc.get('file_data') is not None:
        return Response(doc['file_data'], media_type=x['mime_type'],
                        headers={'Content-Disposition': f'inline; filename="{x["file_name"]}"', 'X-Content-Type-Options': 'nosniff'})
    # seed documents are synthetic: their "file" is the stored text body
    return Response((doc.get('file_body') or '').encode(), media_type='text/plain; charset=utf-8',
                    headers={'X-Content-Type-Options': 'nosniff'})


@router.put('/{eid}/review')
def review(eid: int, body: ReviewIn, user=Depends(get_current_user), db=Depends(get_db)):
    x = _evidence_for(db, user, eid)
    if user['role'] not in STAFF and x['uploaded_by'] != user['user_id']:
        raise HTTPException(403, 'Only the uploader or an auditor can review extracted values')
    store = get_store()
    doc = store.get(x['mongo_document_id']) or {}
    o = doc.get('ocr') or {'engine': 'manual', 'status': 'REVIEWED', 'extracted_fields': {}}
    extracted = o.get('extracted_fields') or {}
    corrections = [{'field': k, 'ocr_value': extracted.get(k), 'corrected_value': v}
                   for k, v in body.fields.items() if extracted.get(k) != v]
    o.update({'reviewed_fields': body.fields, 'corrections': corrections, 'reviewed_by': user['user_id'],
              'reviewed_at': now().isoformat(), 'status': 'REVIEWED' if o.get('status') != 'FAILED' else 'FAILED'})
    store.update(x['mongo_document_id'], {'ocr': o})
    if x['ocr_status'] not in ('FAILED', 'NOT_APPLICABLE'):
        db.update('EVIDENCE', 'evidence_id', eid, {'ocr_status': 'REVIEWED'})
    log(db, user['user_id'], 'REVIEW_OCR', 'EVIDENCE', eid, {'extracted': extracted}, {'reviewed': body.fields}, user['ip'])
    res = verification.run(db, store, [x['batch_id']], user_id=user['user_id'], ip=user['ip'])
    return {'reviewed_fields': body.fields, 'corrections': corrections, 'new_findings': res['new_findings']}


@router.post('/{eid}/verify')
def verify(eid: int, user=Depends(get_current_user), db=Depends(get_db)):
    x = _evidence_for(db, user, eid)
    doc = get_store().get(x['mongo_document_id'])
    if doc is None:
        raise HTTPException(404, 'Stored document is missing from the document database')
    computed = verification.compute_hash(doc)
    status = 'MATCH' if computed == x['sha256_hash'] else 'MISMATCH'
    db.update('EVIDENCE', 'evidence_id', eid, {'integrity_status': status, 'last_verified_at': now()})
    log(db, user['user_id'], 'VERIFY_INTEGRITY', 'EVIDENCE', eid, None, {'result': status, 'computed_hash': computed}, user['ip'])
    finding = None
    if status == 'MISMATCH':
        res = verification.run(db, get_store(), [x['batch_id']], integrity=True, user_id=user['user_id'], ip=user['ip'])
        finding = next((f for f in res['new_findings'] if f['evidence_id'] == eid), None)
    return {'evidence_id': eid, 'stored_hash': x['sha256_hash'], 'computed_hash': computed, 'integrity_status': status,
            'new_finding': finding,
            'note': 'A match shows the file is unchanged since upload; it does not prove the original document was genuine.'}
