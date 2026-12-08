"""End-to-end API check. Start the backend on FRESH seed data first, then:  pip install requests  &&  python scripts/smoke_test.py
Note: it creates a batch, users and findings, so re-seed afterwards for a clean demo."""
import requests, json, datetime as dt
B = 'http://127.0.0.1:8000/api'
from pathlib import Path
SLIP = Path(__file__).with_name('sample_weighbridge_slip.png')
ok = lambda c, msg: print(('PASS ' if c else 'FAIL ') + msg)
def login(email, pw='Demo@1234'):
    r = requests.post(B + '/auth/login', json={'email': email, 'password': pw}); return r
def H(t): return {'Authorization': 'Bearer ' + t}
r = login('priya.raghavan@ewastetrace.in', 'wrong'); ok(r.status_code == 401, f'bad password 401 {r.json()}')
r = login('nobody@x.com'); ok(r.status_code == 401 and r.json()['detail'] == 'Incorrect email or password', 'unknown email same message')
adm = login('priya.raghavan@ewastetrace.in').json()['access_token']
ca = login('anand.kumar@greenloop.in').json()['access_token']
tr = login('ravi.teja@swifthaul.in').json()['access_token']
rc = login('deepa.iyer@ecoreclaim.in').json()['access_token']
au = login('nandini.rao@sterlingaudit.in').json()['access_token']
r = login('sneha.kulkarni@urbanbin.in'); ok(r.status_code == 403, f"suspended org blocked: {r.json()['detail']}")
for i in range(5): login('joseph.mathew@sterlingaudit.in', 'nope')
r = login('joseph.mathew@sterlingaudit.in'); ok(r.status_code == 423, f"lockout after 5 failures: {r.json()['detail']}")
ok(requests.get(B + '/batches').status_code == 401, 'no token 401')
ok(requests.get(B + '/batches', headers={'Authorization': 'Bearer abc'}).status_code == 401, 'bad token 401')
r = requests.post(B + '/batches', headers=H(ca), json={'material_category': 'ITEW', 'description': 'x', 'initial_quantity': -5})
ok(r.status_code == 422, f"invalid batch 422: {[e['loc'][-1] for e in r.json()['detail']]}")
r = requests.post(B + '/batches', headers=H(tr), json={'material_category': 'ITEW', 'description': 'Laptops', 'initial_quantity': 500})
ok(r.status_code == 403, 'transporter cannot create batch')
r = requests.post(B + '/batches', headers=H(ca), json={'material_category': 'ITEW', 'description': 'Office laptops from Infra Park', 'initial_quantity': 500, 'expected_processing_days': 30})
ok(r.status_code == 201, f'batch created {r.json().get("batch_id")}'); bid = r.json()['batch_id']
now = dt.datetime.now().replace(microsecond=0)
t = lambda h: (now - dt.timedelta(hours=h)).isoformat()
r = requests.post(f'{B}/batches/{bid}/events', headers=H(tr), json={'event_type': 'COLLECTION', 'quantity': 500, 'event_timestamp': t(6), 'facility_id': 1})
ok(r.status_code in (403, 404), f"transporter cannot touch a batch before pickup: {r.json()['detail']}")
r = requests.post(f'{B}/batches/{bid}/events', headers=H(tr), json={'event_type': 'TRANSPORTATION', 'quantity': 500, 'event_timestamp': t(5), 'facility_id': 4, 'vehicle_number': 'KA41B2290'})
ok(r.status_code in (404, 422), f"transport before collection refused: {r.json()['detail']}")
r = requests.post(f'{B}/batches/{bid}/events', headers=H(ca), json={'event_type': 'COLLECTION', 'quantity': 500, 'event_timestamp': (now + dt.timedelta(days=2)).isoformat(), 'facility_id': 1})
ok(r.status_code == 422, f"future event: {r.json()['detail']}")
r = requests.post(f'{B}/batches/{bid}/events', headers=H(ca), json={'event_type': 'COLLECTION', 'quantity': 500, 'event_timestamp': t(6), 'facility_id': 1})
ok(r.status_code == 201 and r.json()['batch_status'] == 'COLLECTED', 'collection recorded')
r = requests.post(f'{B}/batches/{bid}/events', headers=H(tr), json={'event_type': 'TRANSPORTATION', 'quantity': 500, 'event_timestamp': t(5), 'facility_id': 4})
ok(r.status_code == 422, f"vehicle required: {r.json()['detail']}")
r = requests.post(f'{B}/batches/{bid}/events', headers=H(tr), json={'event_type': 'TRANSPORTATION', 'quantity': 500, 'event_timestamp': t(5), 'facility_id': 4, 'vehicle_number': 'ka 41 b 2290'})
ok(r.status_code == 201, f"transport recorded, vehicle normalised {r.json()['event']['vehicle_number']}")
r = requests.post(f'{B}/batches/{bid}/events', headers=H(rc), json={'event_type': 'RECEIVING', 'quantity': 470, 'event_timestamp': t(2), 'facility_id': 5})
ok(r.status_code == 201, 'receiving recorded at battery unit (own facility)')
nf = r.json()['new_findings']; print('   new findings:', [(f['finding_type'], f['severity']) for f in nf], 'status', r.json()['batch_status'])
rec_ev = r.json()['event']['event_id']
r = requests.post(B + '/evidence', headers=H(rc), data={'batch_id': bid, 'document_type': 'WEIGHBRIDGE_SLIP', 'event_id': rec_ev}, files={'file': ('slip.png', open(SLIP, 'rb'), 'image/png')})
ok(r.status_code == 201, f"upload ok, ocr={r.json()['ocr']['status']} fields={r.json()['ocr']['fields']} conf={r.json()['ocr']['confidence']}")
eid = r.json()['evidence']['evidence_id']
r = requests.post(B + '/evidence', headers=H(rc), data={'batch_id': bid, 'document_type': 'OTHER'}, files={'file': ('x.pdf', b'hello world', 'application/pdf')})
ok(r.status_code == 415, f"fake pdf rejected: {r.json()['detail']}")
r = requests.put(f'{B}/evidence/{eid}/review', headers=H(rc), json={'fields': {'quantity': '485', 'vehicle_number': 'KA41B2290', 'date': '20-11-2026 14:05'}})
ok(r.status_code == 200, f"review saved, corrections={r.json()['corrections']}, new={[f['finding_type'] for f in r.json()['new_findings']]}")
r = requests.post(f'{B}/evidence/{eid}/verify', headers=H(au)); ok(r.json()['integrity_status'] == 'MATCH', 'fresh upload hash MATCH')
ev1052 = requests.get(f'{B}/batches/EWB-26-1052', headers=H(au)).json()['evidence']
slip = [e for e in ev1052 if e['document_type'] == 'WEIGHBRIDGE_SLIP'][0]
r = requests.post(f"{B}/evidence/{slip['evidence_id']}/verify", headers=H(au)); ok(r.json()['integrity_status'] == 'MISMATCH', 'tampered seed slip MISMATCH')
r = requests.get(f'{B}/batches/{bid}/trace', headers=H(au)).json()
ok(r['first_change']['to_stage'] == 'RECEIVING', 'trace: ' + ' | '.join(r['narrative'][-4:-1]))
r = requests.get(f'{B}/batches/EWB-26-1003/trace', headers=H(au)).json(); ok(r['first_change']['to_stage'] == 'TRANSPORTATION', 'SC03 trace finds transport stage')
r = requests.get(f'{B}/batches/EWB-26-1027/lineage', headers=H(au)).json(); ok(len(r['nodes']) >= 5, f"lineage nodes {len(r['nodes'])} edges {len(r['edges'])}")
r = requests.get(f'{B}/batches/EWB-26-1028/lineage', headers=H(au)).json(); ok(r['has_cycle'], 'cycle detected')
fid = [f for f in nf if f['finding_type'] == 'QUANTITY_MISMATCH'][0]['finding_id']
r = requests.post(B + '/investigations', headers=H(au), json={'finding_id': fid, 'assigned_to': 3}); ok(r.status_code == 422, 'cannot assign non-auditor')
r = requests.post(B + '/investigations', headers=H(au), json={'finding_id': fid, 'assigned_to': 19, 'notes': 'Check slip'}); ok(r.status_code == 201, 'investigation opened')
iid = r.json()['investigation_id']
r = requests.put(f'{B}/investigations/{iid}', headers=H(au), json={'status': 'CLOSED'}); ok(r.status_code == 422, 'close needs outcome')
r = requests.put(f'{B}/investigations/{iid}', headers=H(au), json={'status': 'CLOSED', 'outcome': 'DATA_ENTRY_ERROR', 'root_cause_stage': 'RECEIVING', 'notes': 'Slip says 485'})
ok(r.status_code == 200, 'investigation closed')
f = requests.get(f'{B}/findings/{fid}', headers=H(au)).json(); ok(f['status'] == 'RESOLVED', f"finding -> {f['status']}, recs -> {[x['status'] for x in f['recommendations']]}")
r = requests.post(B + '/claims', headers=H(adm), json={'certificate_id': 13, 'batch_id': 'EWB-26-1001', 'claimed_quantity': 10}); print('   claim on cert 13:', r.status_code, r.json().get('claim', {}).get('claim_status'), r.json().get('reason') or r.json().get('detail'))
r = requests.post(B + '/ml/train', headers=H(au)); ok(r.status_code == 200, f"trained risk AUC {r.json()['risk']['roc_auc']} delay AUC {r.json()['delay']['roc_auc']}")
r = requests.post(f'{B}/batches/{bid}/score', headers=H(au)); ok(r.status_code == 200, f"scored {bid}: risk {r.json()['risk_score']} delay {r.json()['delay_probability']} factors {[x['label'] for x in r.json()['contributing_factors']['top_factors']]}")
r = requests.post(B + '/ml/score', headers=H(au), json={}); ok(r.status_code == 200, f"score all {r.json()['scored']}")
r = requests.get(B + '/reports', headers=H(au)); ok(len(r.json()) >= 15, f'{len(r.json())} reports')
for k in [x['key'] for x in r.json()]:
    rr = requests.get(f'{B}/reports/{k}', headers=H(au)); assert rr.status_code == 200, (k, rr.text[:200])
print('PASS all reports run'); rr = requests.get(f'{B}/reports/capacity?format=csv', headers=H(au)); ok(rr.text.startswith('facility_name'), 'csv export')
ok(requests.get(f'{B}/reports/capacity', headers=H(ca)).status_code == 403, 'stakeholder cannot run reports')
d = requests.get(B + '/dashboard', headers=H(au)).json(); ok(d['kpis']['batches'] > 400, f"dashboard kpis {d['kpis']['batches']} batches, {d['kpis']['open_findings']} open findings; top risk {d['top_risk'][0]['batch_id']}")
all_n = requests.get(B + '/batches', headers=H(au)).json()['total']; ca_n = requests.get(B + '/batches', headers=H(ca)).json()['total']
ok(ca_n < all_n, f'scope: auditor sees {all_n}, GreenLoop sees {ca_n}')
ok(requests.get(B + '/batches/EWB-26-1003', headers=H(ca)).status_code == 404, 'other org batch hidden')
r = requests.post(B + '/admin/users', headers=H(adm), json={'full_name': 'Test User', 'email': 'test.user@greenloop.in', 'role': 'COLLECTION_AGENCY', 'organization_id': 1, 'password': 'weakpass'}); ok(r.status_code == 422, 'weak password rejected')
r = requests.post(B + '/admin/users', headers=H(adm), json={'full_name': 'Test User', 'email': 'test.user@greenloop.in', 'role': 'TRANSPORTER', 'organization_id': 1, 'password': 'Str0ng!pass'}); ok(r.status_code == 422, f"role/org mismatch: {r.json()['detail']}")
r = requests.post(B + '/admin/users', headers=H(adm), json={'full_name': 'Test User', 'email': 'test.user@greenloop.in', 'role': 'COLLECTION_AGENCY', 'organization_id': 1, 'password': 'Str0ng!pass'}); ok(r.status_code == 201, 'user created')
ok(login('test.user@greenloop.in', 'Str0ng!pass').status_code == 200, 'new user can log in')
ok(requests.get(B + '/admin/users', headers=H(au)).status_code == 403, 'auditor cannot manage users')
r = requests.post(B + '/verification/run', headers=H(au), json={'integrity': True}); ok(r.status_code == 200, f"verification run: {r.json()['batches_checked']} batches, new={r.json()['by_type']}")
a = requests.get(B + '/admin/audit?size=10', headers=H(adm)).json(); ok(a['total'] > 15000, f"audit log {a['total']} rows; latest {[x['action'] for x in a['items'][:5]]}")
r = requests.post(f'{B}/batches/EWB-26-1014/split', headers=H(rc), json={'children': [{'quantity': 900, 'description': 'part A'}, {'quantity': 200, 'description': 'part B'}]}); print('   split on SPLIT batch:', r.status_code, r.json()['detail'])
