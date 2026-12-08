#!/usr/bin/env python3
"""E-WasteTrace synthetic data generator.

Deterministic (fixed seed). Produces:
  - background batches with realistic noise and stakeholder-specific behaviour (for analytics/ML)
  - hand-built scenario batches EWB-26-1001.. that each exercise a specific edge case
Usage: python3 gen.py <output_dir>
"""
import sys, os, json, csv, math, hashlib, base64, random, sqlite3, datetime as dt
from collections import defaultdict
from schema_spec import SCHEMA, mysql_ddl, sqlite_ddl

R = random.Random(20261119)
NOW = dt.datetime(2026, 11, 19, 12, 0, 0)
td = dt.timedelta
T = defaultdict(list)
SEQ = defaultdict(int)
EVB = defaultdict(list)       # events by batch
FINDB = defaultdict(list)     # findings by batch
EVIDB = defaultdict(list)     # evidence by batch
AUD = []                      # audit entries (ts, user, action, entity_type, entity_id, old, new)
MONGO = []
SCEN = []                     # (code, title, batches, what to expect)
FORCED_RISK = {}              # batch -> list of forced (score, delay_prob) for latest assessment
TOL_QTY = 1.0                 # % tolerance between consecutive stage quantities
TOL_MB = 2.0                  # % tolerance for processing mass balance
DEMO_PASSWORD = 'Demo@1234'   # every seeded user can log in with this
PBKDF2_ITER = 200_000


def D(s):
    return dt.datetime.strptime(s, '%Y-%m-%d %H:%M')


def nid(t):
    SEQ[t] += 1
    return SEQ[t]


def add(table, **row):
    T[table].append(row)
    return row


def aud(ts, user, action, etype, eid, old=None, new=None):
    AUD.append((ts, user, action, etype, str(eid) if eid is not None else None, old, new))


# ----------------------------------------------------------------------------------------------
# Master data: organizations, users, facilities
# ----------------------------------------------------------------------------------------------
UP = 'ABCDEFGHJKLMNPQRSTUVWXYZ'


def gstin(state_code, kind='C'):
    pan = ''.join(R.choice(UP) for _ in range(3)) + kind + R.choice(UP) + '%04d' % R.randint(1000, 9999) + R.choice(UP)
    return f'{state_code}{pan}1Z{R.choice(UP + "0123456789")}'


ORGS = [
    # id, name, type, reg_no, state_code, kind, email domain, phone, address, city, state, pin, status, registered
    (1, 'GreenLoop Collections Pvt Ltd', 'COLLECTION_AGENCY', 'KSPCB/EWM/CA/2021/0412', '29', 'C', 'greenloop.in',
     '+91 80 4127 3390', 'No. 42, 3rd Phase, Peenya Industrial Area', 'Bengaluru', 'Karnataka', '560058', 'ACTIVE', '2021-03-18'),
    (2, 'ReCircuit E-Waste Collectors LLP', 'COLLECTION_AGENCY', 'TNPCB/EWM/CA/2022/0177', '33', 'F', 'recircuit.co.in',
     '+91 44 2625 8814', 'Plot 18, SIDCO Industrial Estate, Ambattur', 'Chennai', 'Tamil Nadu', '600098', 'ACTIVE', '2022-07-04'),
    (3, 'Sri Lakshmi & Sons E-Waste (Collection) Pvt. Ltd.', 'COLLECTION_AGENCY', 'KSPCB/EWM/CA/2020/0093', '29', 'C', 'srilakshmiewaste.com',
     '+91 821 248 6612', '#311, Hebbal Industrial Area, Metagalli Post', 'Mysuru', 'Karnataka', '570016', 'ACTIVE', '2020-11-23'),
    (4, 'UrbanBin Collection Services', 'COLLECTION_AGENCY', 'MPCB/EWM/CA/2023/0528', '27', 'F', 'urbanbin.in',
     '+91 20 2687 1045', 'Sr. No. 156, Magarpatta Road, Hadapsar', 'Pune', 'Maharashtra', '411028', 'SUSPENDED', '2023-02-09'),
    (5, 'Swift Haul Logistics Pvt Ltd', 'TRANSPORTER', 'KA/TPT/HW/2019/1186', '29', 'C', 'swifthaul.in',
     '+91 80 2839 5521', '17/2, Tumkur Road, Yeshwanthpur', 'Bengaluru', 'Karnataka', '560022', 'ACTIVE', '2019-08-30'),
    (6, 'Deccan Green Freight', 'TRANSPORTER', 'TS/TPT/HW/2021/0440', '36', 'F', 'deccangreenfreight.com',
     '+91 40 2307 6198', 'H.No. 5-9-22, IDA Balanagar', 'Hyderabad', 'Telangana', '500037', 'ACTIVE', '2021-01-12'),
    (7, 'Coromandel Carriers', 'TRANSPORTER', 'TN/TPT/HW/2020/0761', '33', 'F', 'coromandelcarriers.in',
     '+91 44 2499 3307', '22, GST Road, Guindy', 'Chennai', 'Tamil Nadu', '600032', 'ACTIVE', '2020-05-27'),
    (8, 'Sahyadri Transport Co.', 'TRANSPORTER', 'MH/TPT/HW/2018/2093', '27', 'F', 'sahyadritransport.in',
     '+91 20 2712 4480', 'Gat No. 77, Nashik Phata, Kasarwadi', 'Pune', 'Maharashtra', '411034', 'INACTIVE', '2018-10-15'),
    (9, 'EcoReclaim Recyclers Pvt Ltd', 'RECYCLER', 'TNPCB/EWM/REC/2019/0021', '33', 'C', 'ecoreclaim.in',
     '+91 4344 276 900', 'Plot B-14, SIPCOT Industrial Complex Phase II', 'Hosur', 'Tamil Nadu', '635109', 'ACTIVE', '2019-04-02'),
    (10, 'Vasudha Metal Recovery Ltd', 'RECYCLER', 'TSPCB/EWM/REC/2020/0034', '36', 'C', 'vasudhametal.com',
     '+91 8455 242 118', 'Survey No. 214, IDA Patancheru', 'Sangareddy', 'Telangana', '502319', 'ACTIVE', '2020-02-17'),
    (11, 'Navya E-Recycling Solutions Pvt Ltd', 'RECYCLER', 'MPCB/EWM/REC/2021/0057', '27', 'C', 'navyarecycling.in',
     '+91 2135 661 402', 'Plot E-52, MIDC Chakan Phase II', 'Pune', 'Maharashtra', '410501', 'ACTIVE', '2021-06-21'),
    (12, 'Bharat Urban Mining Ltd', 'RECYCLER', 'UPPCB/EWM/REC/2018/0012', '09', 'C', 'bharaturbanmining.com',
     '+91 120 456 7720', 'Plot 9, Ecotech-III, Udyog Kendra', 'Greater Noida', 'Uttar Pradesh', '201306', 'ACTIVE', '2018-09-05'),
    (13, 'Zentrix Electronics India Pvt Ltd', 'PRODUCER', 'CPCB/EPR/PRO/2023/1187', '06', 'C', 'zentrix.co.in',
     '+91 124 471 9000', 'Tower B, Cyber Park, Sector 39', 'Gurugram', 'Haryana', '122001', 'ACTIVE', '2023-04-11'),
    (14, 'Aarna Mobile Devices Pvt Ltd', 'PRODUCER', 'CPCB/EPR/PRO/2023/1342', '09', 'C', 'aarnamobile.com',
     '+91 120 690 2200', 'C-41, Sector 63', 'Noida', 'Uttar Pradesh', '201301', 'ACTIVE', '2023-06-19'),
    (15, 'Lumen Home Appliances Ltd', 'PRODUCER', 'CPCB/EPR/PRO/2022/0876', '24', 'C', 'lumenappliances.in',
     '+91 79 2589 3311', 'Survey 118, Changodar Industrial Estate', 'Ahmedabad', 'Gujarat', '382213', 'ACTIVE', '2022-12-01'),
    (16, 'Sterling Compliance Auditors LLP', 'AUDIT_FIRM', 'LLPIN-AAK-4471', '29', 'F', 'sterlingaudit.in',
     '+91 80 4092 5560', '3rd Floor, Prestige Meridian 1, MG Road', 'Bengaluru', 'Karnataka', '560001', 'ACTIVE', '2020-09-14'),
    (17, 'Kolkata Kabadi Collective', 'COLLECTION_AGENCY', 'WBPCB/EWM/CA/2026/0219', '19', 'F', 'kabadicollective.org',
     None, '14/1 Canal East Road, Ultadanga', 'Kolkata', 'West Bengal', '700067', 'ACTIVE', '2026-11-03'),
]
ORG = {}
for o in ORGS:
    oid_, name, typ, reg, sc, kind, dom, ph, addr, city, state, pin, st, regd = o
    ORG[oid_] = dict(organization_id=oid_, org_name=name, org_type=typ, registration_number=reg,
                     gstin=None if oid_ == 17 else gstin(sc, kind), contact_email=f'compliance@{dom}', contact_phone=ph,
                     address_line=addr, city=city, state=state, pincode=pin, status=st,
                     registered_on=dt.datetime.strptime(regd, '%Y-%m-%d').date())
    T['ORGANIZATION'].append(ORG[oid_])
DOM = {o[0]: o[6] for o in ORGS}

USERS = [
    # id, org, name, role, active, created, email local
    (1, None, 'Priya Raghavan', 'ADMIN', True, '2025-06-02 10:15', 'priya.raghavan@ewastetrace.in'),
    (2, None, 'Rohit Malhotra', 'ADMIN', False, '2025-06-02 10:20', 'rohit.malhotra@ewastetrace.in'),
    (3, 1, 'Anand Kumar', 'COLLECTION_AGENCY', True, '2025-06-10 11:02', None),
    (4, 1, "Meera D'Souza", 'COLLECTION_AGENCY', True, '2025-07-21 09:40', 'meera.dsouza@greenloop.in'),
    (5, 2, 'Karthik Subramanian', 'COLLECTION_AGENCY', True, '2025-06-12 15:30', None),
    (6, 3, 'Lakshmi Narasimhan', 'COLLECTION_AGENCY', True, '2025-06-15 12:05', None),
    (7, 4, 'Sneha Kulkarni', 'COLLECTION_AGENCY', True, '2025-06-18 16:45', None),
    (8, 5, 'Ravi Teja', 'TRANSPORTER', True, '2025-06-11 08:55', None),
    (9, 5, 'Imran Shaikh', 'TRANSPORTER', True, '2025-08-03 10:10', None),
    (10, 6, 'Venkatesh Reddy', 'TRANSPORTER', True, '2025-06-13 13:20', None),
    (11, 7, 'Arul Murugan', 'TRANSPORTER', True, '2025-06-14 09:00', None),
    (12, 8, 'Ganesh Patil', 'TRANSPORTER', False, '2025-06-19 11:35', None),
    (13, 9, 'Deepa Iyer', 'RECYCLER', True, '2025-06-09 14:00', None),
    (14, 9, 'Suresh Babu K', 'RECYCLER', True, '2025-06-09 14:12', 'suresh.babuk@ecoreclaim.in'),
    (15, 10, 'Farhan Qureshi', 'RECYCLER', True, '2025-06-16 10:48', None),
    (16, 11, 'Pooja Deshmukh', 'RECYCLER', True, '2025-06-20 17:05', None),
    (17, 12, 'Amit Kumar', 'RECYCLER', True, '2025-06-22 12:30', 'amit.kumar@bharaturbanmining.com'),
    (18, 6, 'Amit Kumar', 'TRANSPORTER', True, '2025-09-01 09:25', 'amit.k@deccangreenfreight.com'),
    (19, 16, 'Nandini Rao', 'AUDITOR', True, '2025-06-05 10:00', None),
    (20, 16, 'Joseph Mathew', 'AUDITOR', True, '2025-06-05 10:05', None),
    (21, 16, 'Harpreet Kaur', 'AUDITOR', False, '2025-06-05 10:09', None),
    (22, 9, 'Sowmya Ramaswamy-Venkataraghavan', 'RECYCLER', True, '2026-10-28 16:20', 'sowmya.rv@ecoreclaim.in'),
    (23, 2, 'Zoë Fernandes', 'COLLECTION_AGENCY', True, '2025-11-04 11:11', 'zoe.fernandes@recircuit.co.in'),
    (24, None, 'Rahul Bhattacharya', 'AUDITOR', True, '2026-04-01 09:30', 'rahul.b.audit@gmail.com'),
]
OU = {1: 3, 2: 5, 3: 6, 4: 7, 5: 8, 6: 10, 7: 11, 8: 12, 9: 13, 10: 15, 11: 16, 12: 17, 16: 19}
USER = {}
for uid, org, name, role, active, created, email in USERS:
    if email is None:
        email = name.lower().replace(' ', '.').replace("'", '') + '@' + DOM[org]
    salt = '%032x' % R.getrandbits(128)
    dk = hashlib.pbkdf2_hmac('sha256', DEMO_PASSWORD.encode(), bytes.fromhex(salt), PBKDF2_ITER)
    USER[uid] = dict(user_id=uid, organization_id=org, full_name=name, email=email,
                     phone='+91 9%09d' % R.randint(0, 999999999), role=role,
                     password_hash=f'pbkdf2_sha256${PBKDF2_ITER}${salt}${base64.b64encode(dk).decode()}',
                     is_active=active, created_at=D(created), last_login_at=None)
    T['USER'].append(USER[uid])
USER[22]['phone'] = None
IP = {None: '103.48.196.%d', 1: '49.207.52.%d', 2: '122.164.88.%d', 3: '106.51.73.%d', 4: '157.32.140.%d',
      5: '49.37.162.%d', 6: '183.82.110.%d', 7: '117.193.45.%d', 8: '1.38.221.%d', 9: '117.216.12.%d',
      10: '183.83.209.%d', 11: '103.213.71.%d', 12: '182.68.14.%d', 16: '49.206.11.%d'}

FACS = [
    # id, org, name, type, cat, cap/month, valid_until, address, city, state, pin, lat, lon, status
    (1, 1, 'GreenLoop Peenya Collection Centre', 'COLLECTION_CENTRE', 'ITEW', 15000, '2028-03-31',
     'No. 42, 3rd Phase, Peenya Industrial Area', 'Bengaluru', 'Karnataka', '560058', 13.028520, 77.519730, 'ACTIVE'),
    (2, 2, 'ReCircuit Ambattur Collection Point', 'COLLECTION_CENTRE', 'ITEW', 8000, '2027-09-30',
     'Plot 18, SIDCO Industrial Estate, Ambattur', 'Chennai', 'Tamil Nadu', '600098', 13.114310, 80.154820, 'ACTIVE'),
    (3, 3, 'Sri Lakshmi Hebbal Industrial Area Yard', 'STORAGE', 'CEEW', 6000, '2027-12-31',
     '#311, Hebbal Industrial Area, Metagalli Post', 'Mysuru', 'Karnataka', '570016', 12.353640, 76.615270, 'ACTIVE'),
    (4, 9, 'EcoReclaim Hosur Recycling Plant', 'RECYCLING', 'ITEW', 60000, '2029-03-31',
     'Plot B-14, SIPCOT Industrial Complex Phase II', 'Hosur', 'Tamil Nadu', '635109', 12.740910, 77.825310, 'ACTIVE'),
    (5, 9, 'EcoReclaim Hosur Battery Unit', 'RECYCLING', 'BATTERY', 12000, '2028-06-30',
     'Plot B-15, SIPCOT Industrial Complex Phase II', 'Hosur', 'Tamil Nadu', '635109', 12.741630, 77.826940, 'ACTIVE'),
    (6, 10, 'Vasudha Patancheru Dismantling Unit', 'DISMANTLING', 'CEEW', 90000, '2027-05-31',
     'Survey No. 214, IDA Patancheru', 'Sangareddy', 'Telangana', '502319', 17.532610, 78.264530, 'ACTIVE'),
    (7, 10, 'Vasudha Jeedimetla Micro Unit', 'DISMANTLING', 'ITEW', 2000, '2027-05-31',
     'Shed 7, IDA Jeedimetla Phase IV', 'Hyderabad', 'Telangana', '500055', 17.508920, 78.452110, 'ACTIVE'),
    (8, 11, 'Navya Chakan Recycling Facility', 'RECYCLING', 'ITEW', 30000, '2026-06-30',
     'Plot E-52, MIDC Chakan Phase II', 'Pune', 'Maharashtra', '410501', 18.760610, 73.863640, 'ACTIVE'),
    (9, 12, 'Bharat Urban Mining Greater Noida Refinery', 'RECYCLING', 'CEEW', 80000, '2030-03-31',
     'Plot 9, Ecotech-III, Udyog Kendra', 'Greater Noida', 'Uttar Pradesh', '201306', 28.474410, 77.504020, 'ACTIVE'),
    (10, 11, 'Navya Bhosari Storage Shed', 'STORAGE', 'ITEW', 5000, '2027-01-31',
     'T-201, MIDC Bhosari', 'Pune', 'Maharashtra', '411026', 18.629810, 73.847630, 'SUSPENDED'),
    (11, 4, 'UrbanBin Hadapsar Collection Centre', 'COLLECTION_CENTRE', 'ITEW', 4000, '2027-03-31',
     'Sr. No. 156, Magarpatta Road, Hadapsar', 'Pune', 'Maharashtra', '411028', 18.508930, 73.926010, 'SUSPENDED'),
]
SPCB = {'Karnataka': 'KSPCB', 'Tamil Nadu': 'TNPCB', 'Telangana': 'TSPCB', 'Maharashtra': 'MPCB', 'Uttar Pradesh': 'UPPCB'}
FAC = {}
for f in FACS:
    fid, org, name, ftype, cat, cap, valid, addr, city, state, pin, lat, lon, st = f
    FAC[fid] = dict(facility_id=fid, organization_id=org, facility_name=name, facility_type=ftype,
                    authorized_material_category=cat, capacity_kg_per_month=float(cap),
                    authorization_number=f'{SPCB[state]}/HWM-EW/AUTH/{2019 + fid % 6}/{1000 + fid * 37:04d}',
                    authorization_valid_until=dt.datetime.strptime(valid, '%Y-%m-%d').date(),
                    address_line=addr, city=city, state=state, pincode=pin, latitude=lat, longitude=lon, status=st,
                    created_at=dt.datetime(2025, 6, 25, 10, 0) + td(hours=fid * 7))
    T['FACILITY'].append(FAC[fid])

FLEET = {5: ['KA51AF3382', 'KA05MN4821', 'KA53C7719', 'KA01AK4417', 'KA02MP7765', 'KA41B2290'],
         6: ['TS08UB5516', 'TS09EX2204', 'TS07HJ8830', 'TS15FA0347'],
         7: ['TN22CK9087', 'TN09BQ6631', 'TN05AZ1209', 'TN18AR5524'], 8: ['MH12RT4410', 'MH14GH0921', 'MH12QW3308']}

# ----------------------------------------------------------------------------------------------
# Material catalogue
# ----------------------------------------------------------------------------------------------
PROFILE = {  # fraction shares of processed input (before residue / unexplained)
    'laptop': {'PLASTICS': .36, 'ALUMINIUM': .12, 'FERROUS': .15, 'COPPER': .06, 'PCB_PRECIOUS_METAL_CONC': .17,
               'GLASS': .04, 'RESIDUE': .07, 'HAZARDOUS_RESIDUE': .02},
    'desktop': {'FERROUS': .48, 'PLASTICS': .18, 'ALUMINIUM': .08, 'COPPER': .07, 'PCB_PRECIOUS_METAL_CONC': .11,
                'RESIDUE': .07, 'HAZARDOUS_RESIDUE': .01},
    'phone': {'PLASTICS': .32, 'PCB_PRECIOUS_METAL_CONC': .28, 'GLASS': .16, 'ALUMINIUM': .09, 'COPPER': .07,
              'RESIDUE': .06, 'HAZARDOUS_RESIDUE': .02},
    'network': {'FERROUS': .52, 'ALUMINIUM': .1, 'PLASTICS': .1, 'COPPER': .08, 'PCB_PRECIOUS_METAL_CONC': .13,
                'RESIDUE': .07},
    'pcb': {'PCB_PRECIOUS_METAL_CONC': .74, 'COPPER': .1, 'FERROUS': .05, 'RESIDUE': .09, 'HAZARDOUS_RESIDUE': .02},
    'crt': {'CRT_LEADED_GLASS': .55, 'PLASTICS': .17, 'FERROUS': .1, 'COPPER': .07, 'PCB_PRECIOUS_METAL_CONC': .04,
            'RESIDUE': .05, 'HAZARDOUS_RESIDUE': .02},
    'led': {'PLASTICS': .3, 'GLASS': .22, 'ALUMINIUM': .16, 'FERROUS': .12, 'PCB_PRECIOUS_METAL_CONC': .08,
            'COPPER': .04, 'RESIDUE': .07, 'HAZARDOUS_RESIDUE': .01},
    'stb': {'PLASTICS': .4, 'FERROUS': .28, 'PCB_PRECIOUS_METAL_CONC': .17, 'COPPER': .05, 'ALUMINIUM': .03,
            'RESIDUE': .07},
    'battery': {'BLACK_MASS': .38, 'COPPER': .13, 'ALUMINIUM': .09, 'FERROUS': .12, 'PLASTICS': .1,
                'HAZARDOUS_RESIDUE': .14, 'RESIDUE': .04},
}
MATERIALS = {
    'ITEW': [('End-of-life laptops, mixed brands, batteries removed', 'laptop', 150, 1500, 30),
             ('Desktop CPUs, keyboards and mice from corporate IT refresh', 'desktop', 400, 3000, 30),
             ('Mobile handsets and tablets, screened for swollen batteries', 'phone', 40, 400, 28),
             ('Network switches, routers and 1U server chassis', 'network', 300, 2500, 32),
             ('Loose printed circuit boards (motherboards, RAM sticks)', 'pcb', 80, 900, 25)],
    'CEEW': [('CRT televisions and monitors', 'crt', 2000, 12000, 45),
             ('LED/LCD TV panels, 24 to 55 inch', 'led', 800, 5000, 40),
             ('Set-top boxes, DVD players and home theatre units', 'stb', 200, 1500, 35)],
    'BATTERY': [('Spent Li-ion battery packs (laptop packs and power banks)', 'battery', 50, 800, 45)],
}

# ----------------------------------------------------------------------------------------------
# Core helpers
# ----------------------------------------------------------------------------------------------
BATCH = {}


def new_batch(bid, cat, desc, src_org, qty, created, unit='KG', exp_days=30, by=None, status='CREATED'):
    b = add('BATCH', batch_id=bid, material_category=cat, description=desc, source_organization_id=src_org,
            initial_quantity=round(qty, 3), unit=unit, status=status, expected_processing_days=exp_days,
            created_by=by or OU[src_org], created_at=created)
    BATCH[bid] = b
    aud(created, b['created_by'], 'CREATE', 'BATCH', bid, None,
        {'material_category': cat, 'initial_quantity': round(qty, 3), 'unit': unit})
    return b


def loc_for(etype, org, fac, dest=None):
    if etype == 'TRANSPORTATION':
        src = ORG[org]['city'] if dest is None else dest[0]
        dst = FAC[fac]['city'] if fac else (dest[1] if dest else '')
        return f'{src} → {dst}'
    if fac:
        return f"{FAC[fac]['facility_name']}, {FAC[fac]['city']}"
    return ORG[org]['city']


def ev(b, etype, org, fac, qty, ts, veh=None, frac=None, unit=None, rem=None, by=None, rec_delay=None, src_city=None):
    bid = b['batch_id']
    rec = ts + td(minutes=rec_delay if rec_delay is not None else R.randint(4, 180))
    if rec > NOW and ts <= NOW:
        rec = NOW - td(minutes=R.randint(1, 30))
    if etype == 'TRANSPORTATION':
        loc = f"{src_city or ORG[b['source_organization_id']]['city']} → {FAC[fac]['city'] if fac else '?'}"
    else:
        loc = loc_for(etype, org, fac)
    e = add('LIFECYCLE_EVENT', event_id=nid('ev'), batch_id=bid, organization_id=org, facility_id=fac,
            event_type=etype, quantity=round(qty, 3), unit=unit or b['unit'], output_fraction=frac,
            event_timestamp=ts, location=loc, vehicle_number=veh, recorded_by=by or OU[org], recorded_at=rec,
            remarks=rem)
    EVB[bid].append(e)
    aud(rec, e['recorded_by'], 'RECORD_EVENT', 'LIFECYCLE_EVENT', e['event_id'], None,
        {'batch_id': bid, 'event_type': etype, 'quantity': round(qty, 3), 'unit': e['unit']})
    return e


def oid_at(ts):
    return '%08x' % int(ts.replace(tzinfo=dt.timezone(td(hours=5, minutes=30))).timestamp()) + '%016x' % R.getrandbits(64)


def misread(s):
    swaps = {'0': 'O', '1': 'l', '5': 'S', '8': 'B', '7': '1', '6': 'b', '2': 'Z'}
    idx = [i for i, ch in enumerate(s) if ch in swaps]
    if not idx:
        return s
    i = R.choice(idx)
    return s[:i] + swaps[s[i]] + s[i + 1:]


DOC_META = {'COLLECTION_RECEIPT': ('application/pdf', 'receipt'), 'TRANSPORT_MANIFEST': ('application/pdf', 'manifest_form6'),
            'E_WAY_BILL': ('application/pdf', 'ewaybill'), 'WEIGHBRIDGE_SLIP': ('image/jpeg', 'weighbridge'),
            'RECEIVING_REPORT': ('application/pdf', 'grn'), 'PROCESSING_REPORT': ('application/pdf', 'process_report'),
            'EPR_CERTIFICATE': ('application/pdf', 'epr_cert'), 'PHOTO': ('image/jpeg', 'photo'),
            'OTHER': ('application/pdf', 'letter')}


def doc_body(dtype, b, e, fields):
    q = fields.get('quantity')
    u = b['unit'].lower()
    lines = {
        'COLLECTION_RECEIPT': [ORG[b['source_organization_id']]['org_name'].upper(), f"COLLECTION RECEIPT No. {fields['document_number']}",
                               f"Date: {fields['date']}   Batch Ref: {b['batch_id']}", f"Material: {b['description']}",
                               f"Category: {b['material_category']}", f"Net quantity: {q} {u}"],
        'TRANSPORT_MANIFEST': ['E-WASTE MANIFEST (FORM-6)', f"Manifest No: {fields['document_number']}",
                               f"Sender: {ORG[b['source_organization_id']]['org_name']}",
                               f"Transporter: {ORG[e['organization_id']]['org_name'] if e else ''}",
                               f"Vehicle No: {fields.get('vehicle_number') or '-'}", f"Quantity: {q} {u}",
                               f"Date of dispatch: {fields['date']}"],
        'E_WAY_BILL': ['E-WAY BILL', f"EWB No: {fields['document_number']}", f"Vehicle: {fields.get('vehicle_number')}",
                       f"Quantity: {q} {u}", f"Generated: {fields['date']}"],
        'WEIGHBRIDGE_SLIP': [f"{FAC[e['facility_id']]['facility_name'] if e and e['facility_id'] else 'WEIGHBRIDGE'}",
                             f"WEIGHMENT SLIP {fields['document_number']}", f"Vehicle: {fields.get('vehicle_number') or '-'}",
                             f"Gross: {fields.get('gross')} kg  Tare: {fields.get('tare')} kg",
                             f"NET: {q} kg", f"Date/Time: {fields['date']}"],
        'RECEIVING_REPORT': ['GOODS RECEIPT NOTE', f"GRN No: {fields['document_number']}", f"Batch: {b['batch_id']}",
                             f"Received quantity: {q} {u}", f"Date: {fields['date']}"],
        'PROCESSING_REPORT': ['PROCESSING & RECOVERY REPORT', f"Report No: {fields['document_number']}", f"Batch: {b['batch_id']}",
                              f"Input quantity: {q} kg"] + [f"  {k}: {v} kg" for k, v in fields.get('fractions', {}).items()],
        'EPR_CERTIFICATE': ['EPR CERTIFICATE (E-WASTE)', f"Certificate No: {fields['document_number']}",
                            f"Certified quantity: {q} kg", f"Issue date: {fields['date']}"],
        'PHOTO': [f"JPEG photo: {fields.get('caption', 'loaded vehicle')}", f"EXIF DateTime: {fields['date']}"],
        'OTHER': ['COVER LETTER', fields.get('caption', ''), f"Date: {fields['date']}"],
    }[dtype]
    return '\n'.join(lines)


def evid(b, e, dtype, ts, fields, by=None, ocr=None, integrity=None, tamper_to=None, ocr_err=None,
         reuse=None, fname=None):
    """Create EVIDENCE row + Mongo document. tamper_to: dict of fields as the file reads NOW (hash differs)."""
    bid = b['batch_id']
    mime, stem = DOC_META[dtype]
    fields = dict(fields)
    fields.setdefault('date', (e['event_timestamp'] if e else ts).strftime('%d-%m-%Y %H:%M'))
    fields.setdefault('document_number', f"{stem[:3].upper()}-{ts:%y%m}-{R.randint(1000, 99999)}")
    if reuse is not None:
        fields = dict(reuse['_fields'])
    body = doc_body(dtype, b, e, fields) if reuse is None else reuse['_body']
    sha = hashlib.sha256(body.encode()).hexdigest()
    if ocr is None:
        ocr = 'NOT_APPLICABLE' if dtype == 'PHOTO' else ('PENDING' if NOW - ts < td(hours=6) else
                                                         ('EXTRACTED' if NOW - ts < td(hours=48) else 'REVIEWED'))
    if integrity is None:
        # weekly integrity job runs Sundays 02:00
        nxt = ts + td(days=(6 - ts.weekday()) % 7 or 7)
        nxt = nxt.replace(hour=2, minute=0)
        integrity, last_ver = ('MATCH', nxt) if nxt <= NOW else ('NOT_CHECKED', None)
    else:
        last_ver = ts + td(days=R.randint(3, 12)) if integrity != 'NOT_CHECKED' else None
        if last_ver and last_ver > NOW:
            last_ver = NOW - td(hours=3)
    mongo_id = oid_at(ts)
    size = R.randint(180_000, 2_400_000) if mime == 'image/jpeg' else R.randint(45_000, 900_000)
    if reuse is not None:
        size = reuse['_size']
    row = add('EVIDENCE', evidence_id=nid('evid'), batch_id=bid, event_id=e['event_id'] if e else None,
              document_type=dtype, file_name=fname or f"{bid}_{stem}_{ts:%Y%m%d_%H%M}.{'jpg' if mime == 'image/jpeg' else 'pdf'}",
              mime_type=mime, file_size_bytes=size, sha256_hash=sha, mongo_document_id=mongo_id,
              uploaded_by=by or (e['recorded_by'] if e else b['created_by']), uploaded_at=ts, ocr_status=ocr,
              integrity_status=integrity, last_verified_at=last_ver)
    row['_body'] = body
    row['_size'] = size
    row['_fields'] = fields
    EVIDB[bid].append(row)
    current_body = body
    if tamper_to:
        f2 = dict(fields)
        f2.update(tamper_to)
        current_body = doc_body(dtype, b, e, f2)
    # OCR block
    keys = {k: v for k, v in fields.items() if k in ('quantity', 'date', 'document_number', 'vehicle_number', 'gross', 'tare')}
    extracted, corrections = {}, []
    conf = round(R.uniform(0.78, 0.97), 3)
    if ocr in ('EXTRACTED', 'REVIEWED'):
        for k, v in keys.items():
            s = str(v)
            if ocr_err and k in ocr_err:
                bad = ocr_err[k]
            elif R.random() < 0.08:
                bad = misread(s)
            else:
                bad = s
            extracted[k] = bad
            if bad != s:
                corrections.append({'field': k, 'ocr_value': bad, 'corrected_value': s})
        if corrections:
            conf = round(R.uniform(0.55, 0.78), 3)
    reviewed = dict((k, str(v)) for k, v in keys.items()) if ocr in ('REVIEWED', 'FAILED') else None
    doc = {'_id': {'$oid': mongo_id}, 'evidence_id': row['evidence_id'], 'batch_id': bid,
           'event_id': row['event_id'], 'document_type': dtype, 'file_name': row['file_name'], 'mime_type': mime,
           'file_size_bytes': size, 'uploaded_at': {'$date': ts.strftime('%Y-%m-%dT%H:%M:%S+05:30')},
           'file_body': current_body,
           'ocr': None if ocr == 'NOT_APPLICABLE' else {
               'engine': 'tesseract 5.3.4', 'lang': 'eng', 'status': ocr,
               'mean_confidence': None if ocr in ('PENDING', 'FAILED') else conf,
               'raw_text': None if ocr in ('PENDING', 'FAILED') else (misread(body) if corrections else body),
               'extracted_fields': extracted if ocr in ('EXTRACTED', 'REVIEWED') else {},
               'reviewed_fields': reviewed, 'corrections': corrections,
               'reviewed_by': row['uploaded_by'] if ocr in ('REVIEWED', 'FAILED') else None,
               'error': 'Low contrast handwritten scan; no text blocks above confidence threshold' if ocr == 'FAILED' else None}}
    MONGO.append(doc)
    aud(ts, row['uploaded_by'], 'UPLOAD_EVIDENCE', 'EVIDENCE', row['evidence_id'], None,
        {'document_type': dtype, 'sha256_hash': sha, 'mongo_document_id': mongo_id})
    if last_ver:
        aud(last_ver, None, 'VERIFY_INTEGRITY', 'EVIDENCE', row['evidence_id'], None,
            {'result': integrity, 'computed_hash': hashlib.sha256(current_body.encode()).hexdigest()})
    return row


def finding(b, ftype, sev, desc, ts, status='OPEN', exp=None, recv=None, e=None, evd=None, claim=None, fac=None,
            by_user=None):
    diff = None if exp is None or recv is None else round(recv - exp, 3)
    f = add('RECONCILIATION_FINDING', finding_id=nid('find'), batch_id=b['batch_id'], event_id=e['event_id'] if e else None,
            evidence_id=evd['evidence_id'] if evd else None, claim_id=claim['claim_id'] if claim else None,
            facility_id=fac, finding_type=ftype, severity=sev,
            expected_value=None if exp is None else round(exp, 3), recorded_value=None if recv is None else round(recv, 3),
            difference_value=diff, description=desc, detected_by='USER' if by_user else 'SYSTEM',
            detected_by_user_id=by_user, detected_at=ts, status=status)
    FINDB[b['batch_id']].append(f)
    aud(ts, by_user, 'CREATE_FINDING', 'RECONCILIATION_FINDING', f['finding_id'], None,
        {'finding_type': ftype, 'severity': sev, 'batch_id': b['batch_id']})
    return f


def invest(f, to, opened, status, closed=None, outcome=None, stage=None, notes=None, by=1):
    i = add('INVESTIGATION', investigation_id=nid('inv'), finding_id=f['finding_id'], assigned_to=to, assigned_by=by,
            status=status, opened_at=opened, closed_at=closed, outcome=outcome, root_cause_stage=stage, notes=notes)
    aud(opened, by, 'ASSIGN_INVESTIGATION', 'INVESTIGATION', i['investigation_id'], None,
        {'finding_id': f['finding_id'], 'assigned_to': to})
    if closed:
        aud(closed, to, 'CLOSE_INVESTIGATION', 'INVESTIGATION', i['investigation_id'], {'status': 'IN_PROGRESS'},
            {'status': status, 'outcome': outcome})
    return i


def recommend(b, rtype, prio, desc, ts, f=None, status='PENDING', sfac=None, source='SYSTEM', created_by=None,
              actioned_by=None, actioned_at=None):
    r = add('RECOMMENDATION', recommendation_id=nid('rec'), batch_id=b['batch_id'], finding_id=f['finding_id'] if f else None,
            recommendation_type=rtype, priority=prio, description=desc, suggested_facility_id=sfac, source=source,
            created_by=created_by, created_at=ts, status=status, actioned_by=actioned_by, actioned_at=actioned_at)
    aud(ts, created_by, 'GENERATE_RECOMMENDATION' if source == 'SYSTEM' else 'CREATE_RECOMMENDATION', 'RECOMMENDATION',
        r['recommendation_id'], None, {'type': rtype, 'priority': prio})
    if actioned_at:
        aud(actioned_at, actioned_by, 'UPDATE_RECOMMENDATION', 'RECOMMENDATION', r['recommendation_id'],
            {'status': 'PENDING'}, {'status': status})
    return r


CERT_SEQ = defaultdict(lambda: 4100)
CERT_SEQ.update({10: 6200, 11: 2300, 12: 8800})


def cert(issuer, producer, cat, qty, issue, status='ACTIVE', number=None, valid_days=365):
    if number is None:
        CERT_SEQ[issuer] += R.randint(1, 9)
        number = f'EPR-EW-{issue:%y%m}-{CERT_SEQ[issuer]:05d}'
    c = add('EPR_CERTIFICATE', certificate_id=nid('cert'), certificate_number=number, issuing_organization_id=issuer,
            producer_organization_id=producer, material_category=cat, certified_quantity=round(qty, 3),
            issue_date=issue.date(), expiry_date=(issue + td(days=valid_days)).date(), status=status)
    aud(issue, OU.get(issuer), 'ISSUE_CERTIFICATE', 'EPR_CERTIFICATE', c['certificate_id'], None,
        {'certificate_number': number, 'certified_quantity': round(qty, 3)})
    return c


def claim(c, b, org, qty, ts, status='ACCEPTED', rem=None):
    cl = add('CERTIFICATE_CLAIM', claim_id=nid('claim'), certificate_id=c['certificate_id'], batch_id=b['batch_id'],
             claimed_by_organization_id=org, claimed_quantity=round(qty, 3), claim_date=ts, claim_status=status, remarks=rem)
    aud(ts, None, 'SUBMIT_CLAIM', 'CERTIFICATE_CLAIM', cl['claim_id'], None,
        {'certificate_id': c['certificate_id'], 'batch_id': b['batch_id'], 'claimed_quantity': round(qty, 3)})
    return cl


def rel(parent, child, rtype, qty, ts, by, rem=None):
    r = add('BATCH_RELATIONSHIP', relationship_id=nid('rel'), parent_batch_id=parent['batch_id'],
            child_batch_id=child['batch_id'], relationship_type=rtype, transferred_quantity=round(qty, 3),
            relationship_date=ts, recorded_by=by, remarks=rem)
    aud(ts, by, 'RECORD_RELATIONSHIP', 'BATCH_RELATIONSHIP', r['relationship_id'], None,
        {'parent': parent['batch_id'], 'child': child['batch_id'], 'type': rtype})
    return r


def recovery(b, rfac, q_in, t, profile, unexplained_pct=0.0, by=None, rem=None, scale=1.0):
    """Record RECOVERY events (one per output fraction). Returns total recorded output."""
    org = FAC[rfac]['organization_id']
    shares = dict(PROFILE[profile])
    tot = sum(shares.values())
    target = q_in * (1 - unexplained_pct / 100.0) * scale
    out, fr = 0.0, {}
    keys = list(shares)
    w = {k: shares[k] * R.uniform(0.92, 1.08) for k in keys}
    ws = sum(w.values())
    for i, k in enumerate(keys):
        if i == len(keys) - 1:
            q = max(round(target - out, 3), 0.001)
        else:
            q = round(target * w[k] / ws, 3)
        out += q
        fr[k] = q
        ev(b, 'RECOVERY', org, rfac, q, t + td(minutes=25 * i), frac=k, by=by, rem=rem if i == 0 else None)
    return out, fr


# ----------------------------------------------------------------------------------------------
# Standard chain used by background batches and many scenarios
# ----------------------------------------------------------------------------------------------
TRANSIT_H = {(1, 4): (1.5, 3.5), (1, 5): (1.5, 3.5), (2, 4): (6, 10), (2, 9): (58, 90), (3, 6): (16, 26),
             (1, 6): (12, 20), (11, 8): (1.5, 3), (3, 4): (4, 7), (1, 7): (11, 18), (2, 2): (1, 2), (2, 8): (22, 34), (11, 4): (18, 28)}


BUSY = defaultdict(list)
STATE_PREFIX = {5: 'KA', 6: 'TS', 7: 'TN', 8: 'MH'}


def pick_vehicle(tr, s, e):
    for v in R.sample(FLEET[tr], len(FLEET[tr])):
        if all(not (s < b_ and a_ < e + td(hours=2)) for a_, b_ in BUSY[v]):
            return v
    v = f"{STATE_PREFIX[tr]}{R.randint(1, 60):02d}{R.choice(UP)}{R.choice(UP)}{R.randint(1000, 9999)}"
    FLEET[tr].append(v)
    return v


def register_manual_trips():
    for bid, evs in EVB.items():
        for e in evs:
            if e['event_type'] == 'TRANSPORTATION' and e['vehicle_number']:
                end = next((r['event_timestamp'] for r in evs if r['event_type'] == 'RECEIVING' and r['vehicle_number'] == e['vehicle_number']
                            and r['event_timestamp'] >= e['event_timestamp']), e['event_timestamp'] + td(hours=14))
                if (e['event_timestamp'], end) not in BUSY[e['vehicle_number']]:
                    BUSY[e['vehicle_number']].append((e['event_timestamp'], end))


def chain(b, cafac, tr, rfac, t0, q_col=None, q_tr=None, q_rec=None, veh=None, stop_after=None, docs=True,
          missing_docs=(), queue_days=None, profile=None, unexplained=0.0, certify=True, producer=None,
          claim_mode='full', cert_status='ACTIVE', q_rec_fn=None):
    """Collection -> Transport -> Receiving -> Processing -> Recovery -> Certification.
    Returns dict of key events/objects."""
    out = {}
    ca = b['source_organization_id']
    q_col = b['initial_quantity'] if q_col is None else q_col
    q_tr = q_col if q_tr is None else q_tr
    q_rec = q_tr if q_rec is None else q_rec
    rorg = FAC[rfac]['organization_id']
    order = ['COLLECTION', 'TRANSPORTATION', 'RECEIVING', 'PROCESSING', 'RECOVERY', 'CERTIFICATION']
    stop_i = order.index(stop_after) if stop_after else 99

    def ok(stage, ts):
        return order.index(stage) <= stop_i and ts <= NOW

    t_col = t0
    t_tr = t_col + td(hours=R.uniform(3, 60))
    lo, hi = TRANSIT_H.get((cafac, rfac), (4, 12))
    t_rec = t_tr + td(hours=R.uniform(lo, hi))
    if q_rec_fn is not None:  # loss depends on how the trip actually went
        q_rec = q_rec_fn((t_tr - t_col).total_seconds() / 3600, (t_rec - t_tr).total_seconds() / 3600, (hi - lo) / 2 + lo)
    veh = veh or pick_vehicle(tr, t_tr, t_rec)
    BUSY[veh].append((t_tr, t_rec))
    if not ok('COLLECTION', t_col):
        return out
    e = ev(b, 'COLLECTION', ca, cafac, q_col, t_col)
    out['col'] = e
    if docs and 'COLLECTION_RECEIPT' not in missing_docs:
        evid(b, e, 'COLLECTION_RECEIPT', e['recorded_at'] + td(minutes=R.randint(2, 90)), {'quantity': q_col})
    if not ok('TRANSPORTATION', t_tr):
        return out
    e = ev(b, 'TRANSPORTATION', tr, rfac, q_tr, t_tr, veh=veh, src_city=FAC[cafac]['city'])
    out['tr'] = e
    if docs and 'TRANSPORT_MANIFEST' not in missing_docs:
        evid(b, e, 'TRANSPORT_MANIFEST', e['recorded_at'] + td(minutes=R.randint(2, 60)), {'quantity': q_tr, 'vehicle_number': veh})
    if not ok('RECEIVING', t_rec):
        return out
    e = ev(b, 'RECEIVING', rorg, rfac, q_rec, t_rec, veh=veh)
    out['rec'] = e
    if docs and 'WEIGHBRIDGE_SLIP' not in missing_docs and b['unit'] == 'KG':
        tare = round(R.uniform(3200, 7800), 0)
        evid(b, e, 'WEIGHBRIDGE_SLIP', e['recorded_at'] + td(minutes=R.randint(5, 120)),
             {'quantity': q_rec, 'vehicle_number': veh, 'tare': tare, 'gross': round(tare + q_rec, 3)})
    if docs and 'RECEIVING_REPORT' not in missing_docs:
        evid(b, e, 'RECEIVING_REPORT', e['recorded_at'] + td(hours=R.uniform(1, 20)), {'quantity': q_rec})
    qd = queue_days if queue_days is not None else R.uniform(1, 9)
    t_proc = t_rec + td(days=qd)
    if not ok('PROCESSING', t_proc):
        return out
    e = ev(b, 'PROCESSING', rorg, rfac, q_rec, t_proc)
    out['proc'] = e
    t_rcv = t_proc + td(days=R.uniform(1.5, 5))
    if not ok('RECOVERY', t_rcv):
        return out
    tot, fr = recovery(b, rfac, q_rec, t_rcv, profile, unexplained)
    out['recovered'] = tot
    out['fractions'] = fr
    rec_evs = [x for x in EVB[b['batch_id']] if x['event_type'] == 'RECOVERY']
    if docs and 'PROCESSING_REPORT' not in missing_docs:
        evid(b, rec_evs[-1], 'PROCESSING_REPORT', rec_evs[-1]['recorded_at'] + td(hours=R.uniform(2, 30)),
             {'quantity': q_rec, 'fractions': fr})
    if not certify:
        return out
    t_cert = t_rcv + td(days=R.uniform(3, 14))
    if not ok('CERTIFICATION', t_cert):
        return out
    cq = math.floor(q_rec) if q_rec >= 1 else round(q_rec, 3)
    e = ev(b, 'CERTIFICATION', rorg, rfac, cq, t_cert, unit='KG')
    out['cert_ev'] = e
    producer = producer or (R.choice([13, 14]) if b['material_category'] == 'ITEW' else (15 if b['material_category'] == 'CEEW' else 13))
    c = cert(rorg, producer, b['material_category'], cq, t_cert, status=cert_status)
    out['cert'] = c
    if docs:
        evid(b, e, 'EPR_CERTIFICATE', t_cert + td(hours=R.uniform(1, 8)), {'quantity': cq, 'document_number': c['certificate_number']})
    tc = t_cert + td(days=R.uniform(2, 25))
    if claim_mode and tc <= NOW:
        if claim_mode == 'full':
            out['claims'] = [claim(c, b, producer, cq, tc)]
            c['status'] = 'FULLY_CLAIMED'
        elif claim_mode == 'partial':
            out['claims'] = [claim(c, b, producer, round(cq * R.uniform(0.4, 0.9)), tc)]
    return out


def set_status(b):
    evs = EVB[b['batch_id']]
    if not evs:
        return
    if b['status'] in ('SPLIT', 'MERGED', 'ON_HOLD', 'REJECTED', 'CLOSED'):
        return
    last = {e['event_type'] for e in evs if e['event_timestamp'] <= NOW}
    st = 'CREATED'
    for t, s in [('COLLECTION', 'COLLECTED'), ('TRANSPORTATION', 'IN_TRANSIT'), ('RECEIVING', 'RECEIVED'),
                 ('PROCESSING', 'PROCESSING'), ('RECOVERY', 'PROCESSED'), ('CERTIFICATION', 'CERTIFIED')]:
        if t in last:
            st = s
    if st not in ('CERTIFIED',) and any(f['status'] in ('OPEN', 'UNDER_INVESTIGATION', 'ESCALATED') and
                                        f['severity'] in ('HIGH', 'CRITICAL') for f in FINDB[b['batch_id']]):
        st = 'UNDER_INVESTIGATION'
    b['status'] = st


# ----------------------------------------------------------------------------------------------
# Background batches
# ----------------------------------------------------------------------------------------------
ROUTES = [  # ca_fac, transporter, recycler_fac, category, weight, active_until
    (1, 5, 4, 'ITEW', 5.0, None), (1, 5, 5, 'BATTERY', 1.4, None), (2, 7, 4, 'ITEW', 3.4, None),
    (2, 7, 9, 'CEEW', 0.9, None), (3, 6, 6, 'CEEW', 2.4, None), (1, 6, 6, 'CEEW', 1.3, None),
    (11, 8, 8, 'ITEW', 1.8, dt.datetime(2026, 5, 14)), (3, 5, 4, 'ITEW', 1.4, None),
]
TR_LOSS_P = {5: 0.04, 6: 0.06, 7: 0.30, 8: 0.09}       # Coromandel has a worse history (stakeholder signal)
FAC_MB_P = {4: 0.03, 5: 0.06, 6: 0.30, 8: 0.05, 9: 0.04}  # Vasudha Patancheru weaker mass balance
FAC_QUEUE = {6: (6, 26)}                                # Vasudha also slower


def auditor_at(ts):
    pool = [19, 20] + ([21] if ts < dt.datetime(2026, 8, 1) else []) + ([24] if ts > dt.datetime(2026, 4, 1) else [])
    return R.choice(pool)


def resolve_lifecycle(f, b, stage):
    """Assign status/investigation/recommendation for an auto-detected finding, based on age."""
    age = (NOW - f['detected_at']).days
    rv = R.random()
    if age < 7:
        st = 'OPEN' if rv < 0.7 else 'UNDER_INVESTIGATION'
    elif age < 30:
        st = 'UNDER_INVESTIGATION' if rv < 0.55 else ('RESOLVED' if rv < 0.85 else 'DISMISSED')
    else:
        st = 'RESOLVED' if rv < 0.6 else ('DISMISSED' if rv < 0.85 else ('ESCALATED' if rv < 0.93 else 'UNDER_INVESTIGATION'))
    if f['finding_type'] == 'EVIDENCE_HASH_MISMATCH' and st in ('RESOLVED', 'DISMISSED'):
        st = 'ESCALATED'
    f['status'] = st
    ft = f['finding_type']
    rtype = {'QUANTITY_MISMATCH': 'RECHECK_QUANTITY', 'MASS_BALANCE': 'INVESTIGATE_DISCREPANCY',
             'MISSING_EVIDENCE': 'REQUEST_EVIDENCE', 'EVIDENCE_HASH_MISMATCH': 'INVESTIGATE_DISCREPANCY'}[ft]
    prio = {'LOW': 'LOW', 'MEDIUM': 'MEDIUM', 'HIGH': 'HIGH', 'CRITICAL': 'URGENT'}[f['severity']]
    rdesc = {'RECHECK_QUANTITY': f"Re-weigh or reconcile {stage.lower()} quantity for {b['batch_id']} against weighbridge records.",
             'INVESTIGATE_DISCREPANCY': f"Review recovery records and residue logs for {b['batch_id']}.",
             'REQUEST_EVIDENCE': f"Request the missing document for the {stage.lower()} stage of {b['batch_id']}."}[rtype]
    rts = f['detected_at'] + td(minutes=1)
    if st == 'OPEN':
        recommend(b, rtype, prio, rdesc, rts, f=f)
        return
    aud_ = auditor_at(f['detected_at'])
    opened = f['detected_at'] + td(hours=R.uniform(6, 72))
    if opened > NOW:
        opened = NOW - td(hours=1)
    if st == 'UNDER_INVESTIGATION':
        invest(f, aud_, opened, R.choice(['ASSIGNED', 'IN_PROGRESS', 'AWAITING_EVIDENCE']), by=R.choice([1, None]),
               notes='Requested weighbridge calibration certificate and driver statement.' if ft == 'QUANTITY_MISMATCH' else None)
        recommend(b, rtype, prio, rdesc, rts, f=f, status='ACCEPTED', actioned_by=aud_, actioned_at=opened)
        return
    closed = min(opened + td(days=R.uniform(2, 24)), NOW - td(hours=2))
    if ft == 'QUANTITY_MISMATCH':
        outcome = {'RESOLVED': R.choice(['TARE_WEIGHT_ERROR', 'WEIGHBRIDGE_CALIBRATION', 'DATA_ENTRY_ERROR', 'PARTIAL_UNLOADING']),
                   'DISMISSED': 'NO_ISSUE', 'ESCALATED': R.choice(['MATERIAL_DIVERSION_SUSPECTED', 'REFERRED_TO_REGULATOR'])}[st]
    elif ft == 'MASS_BALANCE':
        outcome = {'RESOLVED': R.choice(['PROCESS_LOSS_EXPLAINED', 'DATA_ENTRY_ERROR']), 'DISMISSED': 'NO_ISSUE',
                   'ESCALATED': 'MATERIAL_DIVERSION_SUSPECTED'}[st]
    elif ft == 'MISSING_EVIDENCE':
        outcome = {'RESOLVED': 'EVIDENCE_SUBMITTED_LATE', 'DISMISSED': 'NO_ISSUE', 'ESCALATED': 'INCONCLUSIVE'}[st]
    else:
        outcome = 'DOCUMENT_TAMPERING_SUSPECTED'
    notes = {'TARE_WEIGHT_ERROR': 'Pallet and gaylord tare not deducted at origin; corrected net agrees within 0.4%.',
             'WEIGHBRIDGE_CALIBRATION': 'Origin weighbridge stamping certificate had lapsed; recalibrated by Legal Metrology.',
             'DATA_ENTRY_ERROR': 'Digits transposed during manual entry; source slip confirms the other stage.',
             'PARTIAL_UNLOADING': 'Part of the load was dropped at an intermediate warehouse and delivered on a later trip.',
             'NO_ISSUE': 'Difference explained by documented packaging removal per SOP; no action required.',
             'MATERIAL_DIVERSION_SUSPECTED': 'Unexplained shortfall; GPS log shows an unscheduled 3 h halt. Escalated to admin.',
             'REFERRED_TO_REGULATOR': 'Repeat pattern for this stakeholder; referred to the State PCB.',
             'PROCESS_LOSS_EXPLAINED': 'Dust and fines loss from shredder confirmed by bag-house logs.',
             'EVIDENCE_SUBMITTED_LATE': 'Document uploaded by stakeholder after reminder; values consistent.',
             'INCONCLUSIVE': 'Stakeholder did not respond within the evidence window.',
             'DOCUMENT_TAMPERING_SUSPECTED': 'Stored file hash differs from upload-time hash.'}[outcome]
    invest(f, aud_, opened, 'CLOSED', closed, outcome, stage, notes, by=R.choice([1, None]))
    if ft == 'MISSING_EVIDENCE' and outcome == 'EVIDENCE_SUBMITTED_LATE':
        e = next((x for x in EVB[b['batch_id']] if x['event_type'] == stage), None)
        dtype = {'COLLECTION': 'COLLECTION_RECEIPT', 'TRANSPORTATION': 'TRANSPORT_MANIFEST', 'RECEIVING': 'RECEIVING_REPORT',
                 'RECOVERY': 'PROCESSING_REPORT'}[stage]
        late = opened + (closed - opened) * 0.6
        late_doc = evid(b, e, dtype, late, {'quantity': e['quantity'] if e else b['initial_quantity'],
                                            **({'vehicle_number': e['vehicle_number']} if e and e['vehicle_number'] else {})})
        late_doc['_late'] = True
    rstat = {'RESOLVED': 'IMPLEMENTED', 'DISMISSED': 'REJECTED', 'ESCALATED': 'ACCEPTED'}[st]
    recommend(b, rtype, prio, rdesc, rts, f=f, status=rstat, actioned_by=aud_, actioned_at=closed)


def auto_verify(b, out, missing):
    """Detection rules applied to background batches (scenarios carry hand-written findings)."""
    evs = {e['event_type']: e for e in EVB[b['batch_id']] if e['event_type'] != 'RECOVERY'}
    for a, c in [('COLLECTION', 'TRANSPORTATION'), ('TRANSPORTATION', 'RECEIVING')]:
        if a in evs and c in evs:
            qa, qc = evs[a]['quantity'], evs[c]['quantity']
            pct = abs(qc - qa) / qa * 100
            if pct > TOL_QTY:
                sev = 'MEDIUM' if pct <= 3 else ('HIGH' if pct <= 6 else 'CRITICAL')
                f = finding(b, 'QUANTITY_MISMATCH', sev,
                            f"{c.title()} quantity {qc:.3f} kg differs from {a.lower()} quantity {qa:.3f} kg by {pct:.2f}% (tolerance {TOL_QTY}%).",
                            evs[c]['recorded_at'] + td(minutes=5), exp=qa, recv=qc, e=evs[c])
                resolve_lifecycle(f, b, c)
    if 'recovered' in out:
        q_in = evs['PROCESSING']['quantity']
        pct = (q_in - out['recovered']) / q_in * 100
        if abs(pct) > TOL_MB:
            last = [e for e in EVB[b['batch_id']] if e['event_type'] == 'RECOVERY'][-1]
            f = finding(b, 'MASS_BALANCE', 'MEDIUM' if pct <= 5 else 'HIGH',
                        f"Recovered + residue = {out['recovered']:.3f} kg vs processed input {q_in:.3f} kg; {pct:.2f}% unexplained (tolerance {TOL_MB}%).",
                        last['recorded_at'] + td(minutes=5), exp=q_in, recv=out['recovered'], e=last)
            resolve_lifecycle(f, b, 'RECOVERY')
    stage_of = {'COLLECTION_RECEIPT': 'COLLECTION', 'TRANSPORT_MANIFEST': 'TRANSPORTATION', 'RECEIVING_REPORT': 'RECEIVING',
                'PROCESSING_REPORT': 'RECOVERY'}
    for doc in missing:
        stg = stage_of.get(doc)
        if stg is None:
            continue
        e = evs.get(stg) or next((x for x in EVB[b['batch_id']] if x['event_type'] == stg), None)
        if e is None:
            continue
        ts = e['recorded_at'] + td(hours=48)
        if ts > NOW:
            continue
        f = finding(b, 'MISSING_EVIDENCE', 'LOW' if doc != 'RECEIVING_REPORT' else 'MEDIUM',
                    f"No {doc.replace('_', ' ').lower()} uploaded within 48 h of the {stg.lower()} event.", ts, e=e)
        resolve_lifecycle(f, b, stg)


def background(n=400):
    start, end = dt.datetime(2025, 12, 1, 8), dt.datetime(2026, 11, 17, 18)
    weights = [r[4] for r in ROUTES]
    made = 0
    seqno = 0
    while made < n:
        cafac, tr, rfac, cat, _, until = R.choices(ROUTES, weights)[0]
        span = (until or end) - start
        # mild growth in volume through the year
        u = R.random() ** 0.85
        t0 = start + td(seconds=span.total_seconds() * u)
        t0 = t0.replace(hour=R.randint(8, 17), minute=R.choice([0, 5, 10, 15, 20, 30, 40, 45, 50]))
        if t0.weekday() == 6:
            t0 += td(days=1)
        desc, prof, lo, hi, exp = R.choice(MATERIALS[cat])
        q = round(R.uniform(lo, hi) * R.choice([1, 1, 1, 0.5]), R.choice([0, 1, 3]))
        q = max(q, lo * 0.5)
        ca = FAC[cafac]['organization_id']
        seqno += 1
        bid = f'EWB-26-{seqno:04d}'
        b = new_batch(bid, cat, desc, ca, q, t0 - td(minutes=R.randint(20, 400)), exp_days=exp + R.choice([-5, 0, 0, 5]))
        q_tr = q if R.random() > 0.15 else round(q * (1 - R.uniform(0, 0.006)), 3)
        missing = tuple(d for d in ['COLLECTION_RECEIPT', 'TRANSPORT_MANIFEST', 'RECEIVING_REPORT', 'PROCESSING_REPORT']
                        if R.random() < (0.09 if ca == 3 else 0.035))

        def q_rec_fn(handover_h, transit_h, typical_h, q_tr=q_tr, tr=tr, sloppy=bool(missing)):
            p = TR_LOSS_P[tr]
            p *= 2.2 if sloppy else 1.0                      # poor paperwork goes with poor handling
            p += 0.10 if handover_h > 40 else 0.0             # load left waiting at the collection point
            p += 0.08 if transit_h > typical_h * 1.25 else 0.0  # slow, possibly detoured trip
            if R.random() < min(p, 0.9):
                return round(q_tr * (1 - R.uniform(0.012, 0.09)), 3)
            return round(q_tr * (1 - max(0, R.gauss(0.003, 0.0025))), 3)
        unexplained = R.uniform(2.3, 8.5) if R.random() < FAC_MB_P[rfac] else R.uniform(-0.4, 1.6)
        qlo, qhi = FAC_QUEUE.get(rfac, (1, 9))
        qd = R.uniform(qlo, qhi) + (R.uniform(18, 45) if R.random() < 0.07 else 0) + min(q / 1500, 6)
        out = chain(b, cafac, tr, rfac, t0, q, q_tr, None, missing_docs=missing, queue_days=qd, profile=prof,
                    unexplained=unexplained, claim_mode=R.choices(['full', 'partial', None], [80, 8, 12])[0], q_rec_fn=q_rec_fn)
        auto_verify(b, out, missing)
        made += 1
    # one background tampering incident
    tb = BATCH['EWB-26-0042']
    slip = next((x for x in EVIDB['EWB-26-0042'] if x['document_type'] in ('WEIGHBRIDGE_SLIP', 'RECEIVING_REPORT')), None)
    if slip:
        slip['integrity_status'] = 'MISMATCH'
        m = next(d for d in MONGO if d['evidence_id'] == slip['evidence_id'])
        m['file_body'] = m['file_body'].replace('NET:', 'NET (re-issued):').replace('Received quantity:', 'Received qty (revised):')
        slip['last_verified_at'] = D('2026-11-15 02:00')
        aud(slip['last_verified_at'], None, 'VERIFY_INTEGRITY', 'EVIDENCE', slip['evidence_id'], None,
            {'result': 'MISMATCH', 'computed_hash': hashlib.sha256(m['file_body'].encode()).hexdigest()})
        f = finding(tb, 'EVIDENCE_HASH_MISMATCH', 'CRITICAL',
                    f"Re-computed SHA-256 of evidence #{slip['evidence_id']} does not match the hash stored at upload.",
                    slip['last_verified_at'] + td(minutes=4), evd=slip)
        resolve_lifecycle(f, tb, 'RECEIVING')


# ----------------------------------------------------------------------------------------------
# Scenario batches (edge cases)
# ----------------------------------------------------------------------------------------------
SC_N = [1000]


def sb(cat, desc, ca, qty, created, unit='KG', exp=30, by=None, status='CREATED'):
    SC_N[0] += 1
    return new_batch(f'EWB-26-{SC_N[0]}', cat, desc, ca, qty, created, unit, exp, by, status)


def scen(code, title, batches, expect):
    SCEN.append((code, title, [b['batch_id'] if isinstance(b, dict) else b for b in batches], expect))


def scenarios():
    L, DT_, PH, PCB, CRT, LED, BAT = [MATERIALS['ITEW'][0][0], MATERIALS['ITEW'][1][0], MATERIALS['ITEW'][2][0],
                                      MATERIALS['ITEW'][4][0], MATERIALS['CEEW'][0][0], MATERIALS['CEEW'][1][0],
                                      MATERIALS['BATTERY'][0][0]]

    # --- Track / quantity verification -------------------------------------------------------
    b = sb('ITEW', L, 1, 500, D('2026-08-04 09:10'))
    o = chain(b, 1, 5, 4, D('2026-08-04 10:00'), 500, 500, 500, profile='laptop', unexplained=0.3, producer=13)
    FORCED_RISK[b['batch_id']] = (0.0, 0.02)
    scen('SC01', 'Happy path - every stage matches, full evidence, certified and claimed', [b],
         'No findings. All evidence integrity MATCH. Certificate FULLY_CLAIMED. Latest risk_score = 0.0000 (LOW boundary).')

    b = sb('ITEW', L, 1, 500, D('2026-10-27 09:30'))
    o = chain(b, 1, 5, 4, D('2026-10-27 10:15'), 500, 500, 470, veh='KA05MN4821', profile='laptop', stop_after='RECEIVING')
    f = finding(b, 'QUANTITY_MISMATCH', 'HIGH',
                'Receiving quantity 470.000 kg differs from transportation quantity 500.000 kg by 6.00% (tolerance 1.0%).',
                o['rec']['recorded_at'] + td(minutes=5), exp=500, recv=470, e=o['rec'])
    f['status'] = 'UNDER_INVESTIGATION'
    invest(f, 19, f['detected_at'] + td(hours=20), 'IN_PROGRESS', stage='RECEIVING',
           notes='Where-Did-It-Go trace: 500 (collection) -> 500 (transport) -> 470 (receiving). First change at RECEIVING. Requested origin weighbridge slip and vehicle GPS log from Swift Haul.')
    recommend(b, 'RECHECK_QUANTITY', 'HIGH', 'Re-weigh the received lot at EcoReclaim Hosur and compare with the origin weighbridge slip.',
              f['detected_at'] + td(minutes=1), f=f, status='ACCEPTED', actioned_by=19, actioned_at=f['detected_at'] + td(hours=20))
    recommend(b, 'REQUEST_EVIDENCE', 'HIGH', 'Request origin weighbridge slip and GPS trip log for vehicle KA05MN4821.',
              f['detected_at'] + td(minutes=1), f=f, status='PENDING')
    scen('SC02', 'Headline 30 kg discrepancy (500 -> 500 -> 470)', [b],
         'QUANTITY_MISMATCH HIGH on the RECEIVING event, difference -30.000; investigation IN_PROGRESS; risk history rises across three assessments.')
    SC02 = b

    b = sb('ITEW', MATERIALS['ITEW'][1][0], 2, 800, D('2026-09-08 10:00'))
    o = chain(b, 2, 7, 4, D('2026-09-08 11:00'), 800, 760, 760, veh='TN22CK9087', profile='desktop', stop_after='RECOVERY')
    f = finding(b, 'QUANTITY_MISMATCH', 'HIGH', 'Transportation quantity 760.000 kg differs from collection quantity 800.000 kg by 5.00%.',
                o['tr']['recorded_at'] + td(minutes=5), 'ESCALATED', exp=800, recv=760, e=o['tr'])
    invest(f, 20, f['detected_at'] + td(days=1), 'CLOSED', f['detected_at'] + td(days=12), 'MATERIAL_DIVERSION_SUSPECTED',
           'TRANSPORTATION', 'Loss appears before the truck left Ambattur; loading tally shows 4 gaylords fewer than the collection receipt.')
    recommend(b, 'MONITOR_STAKEHOLDER', 'HIGH', 'Coromandel Carriers has repeated transport-stage shortfalls; enable mandatory origin weighment.',
              f['detected_at'] + td(days=12, hours=1), f=f, status='ACCEPTED', actioned_by=1, actioned_at=f['detected_at'] + td(days=13))
    scen('SC03', 'Discrepancy first appears at the TRANSPORTATION stage (800 -> 760 -> 760)', [b],
         'Where-Did-It-Go should point to TRANSPORTATION, not RECEIVING. Finding ESCALATED.')

    b = sb('ITEW', MATERIALS['ITEW'][3][0], 1, 1200, D('2026-07-14 09:00'), exp=32)
    chain(b, 1, 5, 4, D('2026-07-14 09:40'), 1200, 1200, 1195.5, profile='network', unexplained=0.6, producer=14)
    scen('SC04', 'Variance inside tolerance (1200 -> 1195.500, 0.375%)', [b], 'Negative control: NO finding should be raised.')

    b = sb('ITEW', L, 3, 1000, D('2026-06-22 10:00'))
    chain(b, 3, 5, 4, D('2026-06-22 11:00'), 1000, 1000, 990, profile='laptop', unexplained=0.5, producer=13)
    FORCED_RISK[b['batch_id']] = (0.35, 0.08)
    scen('SC05', 'Exactly at the 1.000% tolerance boundary (1000 -> 990)', [b],
         'Rule is "difference > 1%", so NO finding. Latest risk_score = 0.3500 -> MEDIUM (boundary of the view).')

    b = sb('ITEW', MATERIALS['ITEW'][1][0], 2, 600, D('2026-05-18 09:30'))
    o = chain(b, 2, 7, 4, D('2026-05-18 10:00'), 600, 600, 624, profile='desktop', unexplained=0.4, producer=14)
    f = finding(b, 'QUANTITY_MISMATCH', 'HIGH', 'Receiving quantity 624.000 kg EXCEEDS transportation quantity 600.000 kg by 4.00%.',
                o['rec']['recorded_at'] + td(minutes=5), 'RESOLVED', exp=600, recv=624, e=o['rec'])
    invest(f, 21, f['detected_at'] + td(days=1), 'CLOSED', f['detected_at'] + td(days=6), 'TARE_WEIGHT_ERROR', 'RECEIVING',
           'Wooden pallets (24 kg) weighed with the load at receiving; net after tare is 600 kg.')
    recommend(b, 'CORRECTIVE_ACTION', 'MEDIUM', 'Update receiving SOP: deduct pallet tare before recording net weight.',
              f['detected_at'] + td(minutes=1), f=f, status='IMPLEMENTED', actioned_by=14, actioned_at=f['detected_at'] + td(days=8))
    scen('SC06', 'Quantity GAIN - more received than shipped (+24 kg)', [b], 'Verifier must use absolute difference; finding RESOLVED as tare error.')

    b = sb('ITEW', PCB, 1, 350, D('2026-11-02 11:00'), exp=25)
    e1 = ev(b, 'COLLECTION', 1, 1, 350, D('2026-11-02 11:20'))
    evid(b, e1, 'COLLECTION_RECEIPT', e1['recorded_at'] + td(minutes=10), {'quantity': 350})
    e2 = ev(b, 'RECEIVING', 9, 4, 348, D('2026-11-03 15:40'), veh='KA53C7719')
    evid(b, e2, 'RECEIVING_REPORT', e2['recorded_at'] + td(hours=2), {'quantity': 348})
    f = finding(b, 'MISSING_EVENT', 'MEDIUM', 'RECEIVING recorded without any TRANSPORTATION event for this batch.', e2['recorded_at'] + td(minutes=5),
                e=e2)
    recommend(b, 'REQUEST_EVIDENCE', 'MEDIUM', 'Ask Swift Haul (vehicle KA53C7719 seen at gate) to record the transport leg and upload the manifest.',
              f['detected_at'] + td(minutes=1), f=f)
    FORCED_RISK[b['batch_id']] = (0.65, 0.41)
    scen('SC07', 'Missing lifecycle stage - collection jumps straight to receiving', [b],
         'MISSING_EVENT MEDIUM, OPEN. Latest risk_score = 0.6500 -> HIGH (boundary).')

    b = sb('ITEW', L, 1, 410, D('2026-10-02 16:00'))
    e1 = ev(b, 'COLLECTION', 1, 1, 410, D('2026-10-03 08:15'))
    e2 = ev(b, 'TRANSPORTATION', 5, 4, 410, D('2026-10-03 14:30'), veh='KA51AF3382', src_city='Bengaluru')
    e3 = ev(b, 'RECEIVING', 9, 4, 409.2, D('2026-10-03 09:10'), veh='KA51AF3382', rem='Entered from paper gate register')
    for e_, d_ in [(e1, 'COLLECTION_RECEIPT'), (e2, 'TRANSPORT_MANIFEST'), (e3, 'RECEIVING_REPORT')]:
        evid(b, e_, d_, e_['recorded_at'] + td(minutes=30), {'quantity': e_['quantity']})
    f = finding(b, 'TIMESTAMP_INCONSISTENCY', 'MEDIUM', 'RECEIVING (03-10-2026 09:10) is earlier than TRANSPORTATION departure (03-10-2026 14:30).',
                e3['recorded_at'] + td(minutes=5), 'RESOLVED', e=e3)
    invest(f, 20, f['detected_at'] + td(hours=30), 'CLOSED', f['detected_at'] + td(days=3), 'DATA_ENTRY_ERROR', 'RECEIVING',
           'Gate register shows 21:10; clerk entered 09:10 (12-hour clock). Event left as recorded; correction logged in AUDIT_LOG.')
    aud(f['detected_at'] + td(days=3), 14, 'CORRECTION_NOTE', 'LIFECYCLE_EVENT', e3['event_id'],
        {'event_timestamp': '2026-10-03 09:10:00'}, {'event_timestamp_per_source': '2026-10-03 21:10:00'})
    ev(b, 'PROCESSING', 9, 4, 409.2, D('2026-10-08 09:00'))
    recovery(b, 4, 409.2, D('2026-10-11 10:00'), 'laptop', 0.7)
    scen('SC08', 'Receiving timestamp earlier than transport departure (AM/PM error)', [b],
         'TIMESTAMP_INCONSISTENCY, RESOLVED as DATA_ENTRY_ERROR; audit log carries old/new JSON.')

    b = sb('ITEW', MATERIALS['ITEW'][3][0], 3, 960, D('2026-11-06 10:00'), exp=32)
    o = chain(b, 3, 5, 4, D('2026-11-06 10:30'), 960, 960, 957.8, stop_after='RECEIVING')
    e = ev(b, 'PROCESSING', 9, 4, 957.8, D('2026-12-02 09:00'), rem='Pre-booked shredder slot', rec_delay=0)
    e['recorded_at'] = D('2026-11-14 17:42')
    f = finding(b, 'TIMESTAMP_INCONSISTENCY', 'LOW', 'PROCESSING event_timestamp 02-12-2026 is in the future relative to recorded_at.',
                D('2026-11-14 17:47'), e=e)
    recommend(b, 'VERIFY_TIMESTAMPS', 'LOW', 'Planned activities should be scheduled, not recorded as lifecycle events.', f['detected_at'] + td(minutes=1), f=f)
    scen('SC09', 'Future-dated event (processing on 2026-12-02)', [b], 'TIMESTAMP_INCONSISTENCY LOW. Status logic must ignore events after NOW.')

    b = sb('ITEW', PH, 2, 180, D('2026-09-16 12:00'), exp=28, by=23)
    o = chain(b, 2, 7, 4, D('2026-09-14 15:20'), 180, 180, 179.6, profile='phone', unexplained=0.8, producer=14)
    f = finding(b, 'TIMESTAMP_INCONSISTENCY', 'LOW', 'COLLECTION event (14-09-2026) predates batch creation (16-09-2026).',
                o['col']['recorded_at'] + td(minutes=5), 'DISMISSED', e=o['col'])
    invest(f, 19, f['detected_at'] + td(days=1), 'CLOSED', f['detected_at'] + td(days=2), 'LATE_REGISTRATION', 'COLLECTION',
           'Collection drive on Saturday; batch registered on Monday. Paper receipt confirms date.')
    scen('SC10', 'Event recorded before the batch was created (late registration)', [b], 'Finding DISMISSED - legitimate.')

    # --- Splits / merges ---------------------------------------------------------------------
    p = sb('ITEW', 'Mixed IT lot - laptops with loose PCBs', 1, 500, D('2026-08-11 09:00'))
    chain(p, 1, 5, 4, D('2026-08-11 09:30'), 500, 500, 500, stop_after='RECEIVING')
    p['status'] = 'SPLIT'
    c1 = sb('ITEW', L, 1, 300, D('2026-08-13 10:00'), by=13)
    c2 = sb('ITEW', PCB, 1, 200, D('2026-08-13 10:05'), by=13, exp=25)
    rel(p, c1, 'SPLIT', 300, D('2026-08-13 10:00'), 13, 'Sorted at EcoReclaim intake line')
    rel(p, c2, 'SPLIT', 200, D('2026-08-13 10:05'), 13)
    for c, prof in [(c1, 'laptop'), (c2, 'pcb')]:
        e = ev(c, 'PROCESSING', 9, 4, c['initial_quantity'], D('2026-08-16 08:30'))
        recovery(c, 4, c['initial_quantity'], D('2026-08-19 10:00'), prof, 0.7)
        c['status'] = 'PROCESSED'
    scen('SC11', 'Balanced split 500 -> 300 + 200', [p, c1, c2], 'Lineage sums match; parent status SPLIT; children have no COLLECTION events of their own.')

    p = sb('ITEW', 'Mixed IT lot - desktops and network gear', 3, 1000, D('2026-09-21 09:00'))
    chain(p, 3, 5, 4, D('2026-09-21 09:20'), 1000, 1000, 1000, stop_after='RECEIVING')
    p['status'] = 'SPLIT'
    c1 = sb('ITEW', MATERIALS['ITEW'][1][0], 3, 600, D('2026-09-23 11:00'), by=14)
    c2 = sb('ITEW', MATERIALS['ITEW'][3][0], 3, 350, D('2026-09-23 11:10'), by=14)
    r1 = rel(p, c1, 'SPLIT', 600, D('2026-09-23 11:00'), 14)
    rel(p, c2, 'SPLIT', 350, D('2026-09-23 11:10'), 14)
    f = finding(p, 'INVALID_LINEAGE', 'HIGH', 'Children of split total 950.000 kg; parent received 1000.000 kg (50.000 kg unaccounted).',
                D('2026-09-23 11:15'), 'UNDER_INVESTIGATION', exp=1000, recv=950)
    c1['status'] = c2['status'] = 'ON_HOLD'
    invest(f, 24, D('2026-09-24 10:00'), 'AWAITING_EVIDENCE', notes='Asked EcoReclaim whether a third child batch (cables) was created off-system.')
    scen('SC12', 'Split with unaccounted quantity 1000 -> 600 + 350', [p, c1, c2], 'INVALID_LINEAGE HIGH, -50.000.')

    a = sb('ITEW', L, 1, 250, D('2026-07-06 09:00'))
    bb = sb('ITEW', L, 2, 180, D('2026-07-06 10:00'))
    chain(a, 1, 5, 4, D('2026-07-06 09:30'), 250, 250, 249.4, stop_after='RECEIVING')
    chain(bb, 2, 7, 4, D('2026-07-06 10:30'), 180, 180, 179.8, stop_after='RECEIVING')
    m = sb('ITEW', L, 9, 429.2, D('2026-07-10 08:00'), by=13)
    rel(a, m, 'MERGE', 249.4, D('2026-07-10 08:00'), 13, 'Consolidated for single shredder run')
    rel(bb, m, 'MERGE', 179.8, D('2026-07-10 08:00'), 13)
    a['status'] = bb['status'] = 'MERGED'
    ev(m, 'PROCESSING', 9, 4, 429.2, D('2026-07-12 09:00'))
    recovery(m, 4, 429.2, D('2026-07-15 10:00'), 'laptop', 0.9)
    ce = ev(m, 'CERTIFICATION', 9, 4, 429, D('2026-07-24 12:00'))
    c = cert(9, 13, 'ITEW', 429, D('2026-07-24 12:00'))
    claim(c, m, 13, 429, D('2026-08-02 11:00'))
    c['status'] = 'FULLY_CLAIMED'
    scen('SC13', 'Merge of two batches from different collectors (249.4 + 179.8 -> 429.2)', [a, bb, m],
         'Merged batch source_organization_id is the recycler (9) - it was created at the plant. Lineage balanced.')

    a = sb('ITEW', PCB, 1, 300, D('2026-10-12 09:00'), exp=25)
    bb = sb('ITEW', PCB, 2, 150, D('2026-10-12 11:00'), exp=25)
    chain(a, 1, 5, 4, D('2026-10-12 09:30'), 300, 300, 300, stop_after='RECEIVING')
    chain(bb, 2, 7, 4, D('2026-10-12 11:20'), 150, 150, 149.7, stop_after='RECEIVING')
    m = sb('ITEW', PCB, 9, 469.7, D('2026-10-16 09:00'), by=14, exp=25)
    rel(a, m, 'MERGE', 320, D('2026-10-16 09:00'), 14)
    rel(bb, m, 'MERGE', 149.7, D('2026-10-16 09:00'), 14)
    a['status'] = bb['status'] = 'MERGED'
    f = finding(m, 'INVALID_LINEAGE', 'CRITICAL', f"Parent {a['batch_id']} transferred 320.000 kg but only 300.000 kg was received.",
                D('2026-10-16 09:05'), exp=300, recv=320)
    m['status'] = 'ON_HOLD'
    recommend(m, 'RECHECK_QUANTITY', 'URGENT', 'Hold processing of merged batch until transfer quantities are corrected.', D('2026-10-16 09:06'), f=f)
    scen('SC14', 'Merge transfers more than the parent holds (320 of 300)', [a, bb, m], 'INVALID_LINEAGE CRITICAL, OPEN.')

    g = sb('ITEW', 'Mixed IT lot - corporate refresh', 1, 900, D('2026-06-01 09:00'))
    chain(g, 1, 5, 4, D('2026-06-01 09:30'), 900, 900, 900, stop_after='RECEIVING')
    g['status'] = 'SPLIT'
    k1 = sb('ITEW', L, 1, 500, D('2026-06-04 10:00'), by=13)
    k2 = sb('ITEW', PCB, 1, 400, D('2026-06-04 10:00'), by=13, exp=25)
    o2 = sb('ITEW', PCB, 2, 300, D('2026-06-02 10:00'), exp=25)
    chain(o2, 2, 7, 4, D('2026-06-02 10:30'), 300, 300, 300, stop_after='RECEIVING')
    gg = sb('ITEW', PCB, 9, 700, D('2026-06-06 09:00'), by=13, exp=25)
    rel(g, k1, 'SPLIT', 500, D('2026-06-04 10:00'), 13)
    rel(g, k2, 'SPLIT', 400, D('2026-06-04 10:00'), 13)
    rel(k2, gg, 'MERGE', 400, D('2026-06-06 09:00'), 13)
    rel(o2, gg, 'MERGE', 300, D('2026-06-06 09:00'), 13)
    k2['status'] = o2['status'] = 'MERGED'
    for x, prof, q in [(k1, 'laptop', 500), (gg, 'pcb', 700)]:
        ev(x, 'PROCESSING', 9, 4, q, D('2026-06-08 09:00'))
        recovery(x, 4, q, D('2026-06-11 10:00'), prof, 0.8)
        x['status'] = 'PROCESSED'
    scen('SC15', 'Multi-level lineage: split, then one child merged with another batch', [g, k1, k2, o2, gg],
         'Recursive CTE from the grandchild must reach both original collected batches.')

    x1 = sb('ITEW', L, 1, 420, D('2026-10-20 09:00'))
    chain(x1, 1, 5, 4, D('2026-10-20 09:30'), 420, 420, 419.1, stop_after='RECEIVING')
    x2 = sb('ITEW', L, 1, 420, D('2026-10-22 10:00'), by=13)
    rel(x1, x2, 'SPLIT', 419.1, D('2026-10-22 10:00'), 13, 'Re-tagged after relabelling')
    rel(x2, x1, 'MERGE', 419.1, D('2026-10-23 15:00'), 22, 'Entered in error by new user')
    x1['status'] = 'SPLIT'
    x2['status'] = 'ON_HOLD'
    f = finding(x1, 'INVALID_LINEAGE', 'HIGH', f"Cycle detected: {x1['batch_id']} -> {x2['batch_id']} -> {x1['batch_id']}.", D('2026-10-23 15:05'))
    scen('SC16', 'Lineage cycle (A -> B -> A)', [x1, x2], 'Recursive lineage queries need a cycle guard. INVALID_LINEAGE HIGH.')

    # --- Mass balance ------------------------------------------------------------------------
    b = sb('CEEW', LED, 1, 900, D('2026-09-01 09:00'), exp=40)
    o = chain(b, 1, 6, 6, D('2026-09-01 09:30'), 900, 900, 900, profile='led', unexplained=6.67, certify=False, queue_days=9)
    last = [e for e in EVB[b['batch_id']] if e['event_type'] == 'RECOVERY'][-1]
    f = finding(b, 'MASS_BALANCE', 'HIGH', f"Recovered + residue = {o['recovered']:.3f} kg vs 900.000 kg input; ~6.67% unexplained.",
                last['recorded_at'] + td(minutes=5), 'UNDER_INVESTIGATION', exp=900, recv=o['recovered'], e=last)
    invest(f, 20, f['detected_at'] + td(days=2), 'IN_PROGRESS', stage='RECOVERY', notes='Requesting shift-wise dismantling logs from Vasudha.')
    scen('SC17', 'Mass-balance gap at processing (~60 kg unexplained)', [b], 'MASS_BALANCE HIGH.')

    b = sb('ITEW', L, 1, 400, D('2026-08-18 09:00'))
    chain(b, 1, 5, 4, D('2026-08-18 09:20'), 400, 400, 400, profile='laptop', unexplained=0.5, producer=13)
    scen('SC18', 'Clean mass balance (0.5% process loss)', [b], 'Negative control: NO MASS_BALANCE finding.')

    b = sb('ITEW', PH, 2, 120, D('2026-10-05 10:00'), exp=28)
    o = chain(b, 2, 7, 4, D('2026-10-05 10:30'), 120, 120, 120, profile='phone', unexplained=0, certify=False)
    # add a stray recovery record that pushes outputs above input
    stray = ev(b, 'RECOVERY', 9, 4, 11.5, EVB[b['batch_id']][-1]['event_timestamp'] + td(hours=20), frac='PCB_PRECIOUS_METAL_CONC',
               rem='Possibly belongs to another batch on the same line', by=22)
    f = finding(b, 'MASS_BALANCE', 'CRITICAL', f"Recovered outputs {o['recovered'] + 11.5:.3f} kg EXCEED processed input 120.000 kg.",
                stray['recorded_at'] + td(minutes=5), exp=120, recv=o['recovered'] + 11.5, e=stray)
    scen('SC19', 'Recovery exceeds input (impossible mass balance)', [b], 'MASS_BALANCE CRITICAL, positive difference.')

    # --- EPR certificates ---------------------------------------------------------------------
    b1 = sb('ITEW', L, 1, 1000, D('2026-06-08 09:00'))
    b2 = sb('ITEW', MATERIALS['ITEW'][1][0], 3, 900, D('2026-06-09 09:00'))
    chain(b1, 1, 5, 4, D('2026-06-08 09:30'), 1000, 1000, 1000, profile='laptop', unexplained=0.6, claim_mode=None)
    chain(b2, 3, 5, 4, D('2026-06-09 09:30'), 900, 900, 898.9, profile='desktop', unexplained=0.6, claim_mode=None)
    c = cert(9, 13, 'ITEW', 1500, D('2026-07-10 12:00'))
    cl1 = claim(c, b1, 13, 1000, D('2026-07-15 11:00'))
    cl2 = claim(c, b2, 13, 900, D('2026-07-19 16:30'), 'FLAGGED', 'Same certificate already used for another batch')
    f1 = finding(b2, 'DUPLICATE_CERTIFICATE_CLAIM', 'HIGH', f"Certificate {c['certificate_number']} already claimed against {b1['batch_id']}.",
                 D('2026-07-19 16:35'), 'UNDER_INVESTIGATION', claim=cl2)
    f2 = finding(b2, 'CERTIFICATE_OVERCLAIM', 'HIGH', f"Total claims 1900.000 kg exceed certified 1500.000 kg on {c['certificate_number']}.",
                 D('2026-07-19 16:35'), 'UNDER_INVESTIGATION', exp=1500, recv=1900, claim=cl2)
    invest(f1, 19, D('2026-07-21 10:00'), 'IN_PROGRESS', notes='Zentrix compliance team contacted.')
    invest(f2, 19, D('2026-07-21 10:00'), 'IN_PROGRESS')
    recommend(b2, 'INVESTIGATE_CLAIM', 'HIGH', 'Verify whether Zentrix holds a separate certificate for the second batch.', D('2026-07-19 16:36'), f=f1, status='ACCEPTED',
              actioned_by=19, actioned_at=D('2026-07-21 10:00'))
    scen('SC20', 'One certificate claimed for two batches, total > certified quantity', [b1, b2],
         'Both claims retained; second FLAGGED. DUPLICATE_CERTIFICATE_CLAIM + CERTIFICATE_OVERCLAIM.')

    b = sb('ITEW', PH, 1, 240, D('2026-07-27 09:00'), exp=28)
    o = chain(b, 1, 5, 4, D('2026-07-27 09:30'), 240, 240, 239.5, profile='phone', unexplained=0.7, claim_mode=None, producer=14)
    t = D('2026-08-25 15:02')
    claim(o['cert'], b, 14, 239, t)
    dup = claim(o['cert'], b, 14, 239, t + td(seconds=41), 'REJECTED', 'Duplicate submission (double click)')
    o['cert']['status'] = 'FULLY_CLAIMED'
    f = finding(b, 'DUPLICATE_CERTIFICATE_CLAIM', 'LOW', 'Identical claim submitted twice within one minute.', t + td(minutes=1), 'DISMISSED', claim=dup)
    invest(f, 20, t + td(hours=3), 'CLOSED', t + td(hours=5), 'NO_ISSUE', None, 'UI double-submit; second claim rejected, first stands.')
    scen('SC21', 'Exact duplicate claim row (double submit)', [b], 'Duplicate retained with REJECTED status; finding DISMISSED.')

    b = sb('ITEW', L, 2, 520, D('2026-08-10 10:00'))
    chain(b, 2, 7, 4, D('2026-08-10 10:30'), 520, 520, 518.6, profile='laptop', unexplained=0.8, claim_mode=None)
    oldc = cert(9, 13, 'ITEW', 2000, D('2025-06-10 12:00'), status='EXPIRED')
    cl = claim(oldc, b, 13, 518, D('2026-08-29 12:00'), 'REJECTED', 'Certificate expired on 2026-06-10')
    f = finding(b, 'INVALID_CERTIFICATE', 'MEDIUM', f"Claim against expired certificate {oldc['certificate_number']} (expired 2026-06-10).",
                D('2026-08-29 12:01'), 'RESOLVED', claim=cl)
    invest(f, 19, D('2026-08-30 10:00'), 'CLOSED', D('2026-09-02 17:00'), 'DATA_ENTRY_ERROR', 'CERTIFICATION',
           'Producer selected the wrong certificate from dropdown; resubmitted against the batch certificate.')
    scen('SC22', 'Claim against an expired certificate (issued before the data window)', [b], 'INVALID_CERTIFICATE; cert issue_date 2025-06-10.')

    b = sb('ITEW', L, 4, 380, D('2026-04-20 10:00'), exp=30)
    o = chain(b, 11, 8, 8, D('2026-04-20 10:30'), 380, 380, 379.2, profile='laptop', unexplained=1.0, claim_mode=None, producer=13)
    o['cert']['status'] = 'REVOKED'
    cl = claim(o['cert'], b, 13, 379, D('2026-07-08 10:00'), 'FLAGGED')
    f = finding(b, 'INVALID_CERTIFICATE', 'HIGH', f"Claim against REVOKED certificate {o['cert']['certificate_number']} (issuer authorization lapsed).",
                D('2026-07-08 10:01'), 'ESCALATED', claim=cl)
    invest(f, 21, D('2026-07-09 11:00'), 'CLOSED', D('2026-07-25 16:00'), 'REFERRED_TO_REGULATOR', 'CERTIFICATION', 'Referred to MPCB.')
    scen('SC23', 'Claim against a revoked certificate', [b], 'INVALID_CERTIFICATE HIGH, ESCALATED.')

    b1 = sb('CEEW', LED, 3, 1400, D('2026-04-06 09:00'), exp=40)
    b2 = sb('CEEW', CRT, 2, 4200, D('2026-04-08 09:00'), exp=45)
    o1 = chain(b1, 3, 6, 6, D('2026-04-06 09:30'), 1400, 1400, 1396.2, profile='led', unexplained=1, claim_mode='full', producer=15)
    o2 = chain(b2, 2, 7, 9, D('2026-04-08 09:30'), 4200, 4200, 4188, profile='crt', unexplained=1, claim_mode='full', producer=15)
    o2['cert']['certificate_number'] = o1['cert']['certificate_number']
    cl = o2['claims'][0]
    f = finding(b2, 'DUPLICATE_CERTIFICATE_NUMBER', 'MEDIUM',
                f"Certificate number {o1['cert']['certificate_number']} issued by two different recyclers (Vasudha, Bharat Urban Mining).",
                cl['claim_date'] + td(minutes=2), 'RESOLVED', claim=cl)
    invest(f, 20, cl['claim_date'] + td(days=1), 'CLOSED', cl['claim_date'] + td(days=4), 'NO_ISSUE', 'CERTIFICATION',
           'Both issuers use independent running sequences; composite key (number, issuer) is unique. Recommend issuer prefix.')
    scen('SC24', 'Same certificate number from two different issuers', [b1, b2],
         'Allowed by UNIQUE(certificate_number, issuing_organization_id); flagged for review.')

    b1 = sb('ITEW', MATERIALS['ITEW'][1][0], 1, 1210, D('2026-05-04 09:00'))
    b2 = sb('ITEW', MATERIALS['ITEW'][1][0], 3, 812, D('2026-05-05 09:00'))
    chain(b1, 1, 5, 4, D('2026-05-04 09:30'), 1210, 1210, 1208.4, profile='desktop', unexplained=0.6, certify=False)
    chain(b2, 3, 5, 4, D('2026-05-05 09:30'), 812, 812, 810.9, profile='desktop', unexplained=0.6, certify=False)
    for x, q in [(b1, 1208), (b2, 810)]:
        ev(x, 'CERTIFICATION', 9, 4, q, D('2026-06-01 12:00'))
    c = cert(9, 14, 'ITEW', 2000, D('2026-06-01 12:00'), status='FULLY_CLAIMED')
    claim(c, b1, 14, 1200, D('2026-06-05 10:00'))
    claim(c, b2, 14, 800, D('2026-06-05 10:04'))
    scen('SC25', 'One certificate covering two batches; claims sum EXACTLY to certified (1200 + 800 = 2000)', [b1, b2],
         'Boundary: NO overclaim finding. Certificate FULLY_CLAIMED.')

    b = sb('ITEW', L, 1, 700, D('2026-03-09 09:00'))
    o = chain(b, 1, 5, 4, D('2026-03-09 09:30'), 700, 700, 698.8, profile='laptop', unexplained=0.6, claim_mode=None, producer=13)
    cq = o['cert']['certified_quantity']
    cl = claim(o['cert'], b, 13, cq + 61, D('2026-04-14 11:00'), 'FLAGGED')
    f = finding(b, 'CERTIFICATE_OVERCLAIM', 'HIGH', f"Claimed {cq + 61:.3f} kg exceeds certified {cq:.3f} kg for this batch.",
                D('2026-04-14 11:01'), 'RESOLVED', exp=cq, recv=cq + 61, claim=cl)
    invest(f, 21, D('2026-04-15 09:00'), 'CLOSED', D('2026-04-18 15:00'), 'DATA_ENTRY_ERROR', 'CERTIFICATION', 'Producer typed 759 instead of 698.')
    scen('SC26', 'Single claim exceeds certified quantity', [b], 'CERTIFICATE_OVERCLAIM HIGH.')

    # --- Facility capacity / authorization ----------------------------------------------------
    batches = []
    for d0, q in [('2026-10-03 09:00', 900), ('2026-10-11 09:00', 750), ('2026-10-24 09:00', 800)]:
        x = sb('ITEW', L, 1, q, D(d0))
        o = chain(x, 1, 6, 7, D(d0) + td(minutes=40), q, q, q - R.uniform(0.5, 2.5), profile='laptop', unexplained=0.8,
                  certify=False, queue_days=2)
        batches.append((x, o))
    x, o = batches[-1]
    tot = sum(o_['rec']['quantity'] for _, o_ in batches)
    f = finding(x, 'CAPACITY_VIOLATION', 'HIGH', f"Vasudha Jeedimetla received {tot:.3f} kg in Oct-2026 against 2000.00 kg/month registered capacity.",
                o['rec']['recorded_at'] + td(minutes=5), 'OPEN', exp=2000, recv=tot, e=o['rec'], fac=7)
    recommend(x, 'REALLOCATE_FACILITY', 'HIGH', 'Route further ITEW batches to EcoReclaim Hosur Recycling Plant (spare capacity this month).',
              f['detected_at'] + td(minutes=1), f=f, sfac=4)
    recommend(x, 'REVIEW_CAPACITY', 'MEDIUM', 'Ask Vasudha to apply for capacity enhancement or cap monthly intake.', f['detected_at'] + td(minutes=1), f=f)
    scen('SC27', 'Facility capacity exceeded across three batches in one month', [b_ for b_, _ in batches],
         'Aggregate RECEIVING at facility 7 for Oct-2026 > 2000 kg. Finding on the batch that crossed the limit.')

    pair = []
    for d0, q in [('2026-09-04 09:00', 1200), ('2026-09-18 09:00', 800)]:
        x = sb('ITEW', MATERIALS['ITEW'][1][0], 1, q, D(d0))
        chain(x, 1, 6, 7, D(d0) + td(minutes=40), q, q, q, profile='desktop', unexplained=0.7, certify=False, queue_days=2)
        pair.append(x)
    scen('SC28', 'Facility load EXACTLY at capacity (1200 + 800 = 2000 kg in Sep-2026)', pair, 'Boundary: NO capacity finding.')

    b = sb('BATTERY', BAT, 1, 310, D('2026-09-29 09:00'), exp=45)
    o = chain(b, 1, 5, 4, D('2026-09-29 09:30'), 310, 310, 309.4, stop_after='RECEIVING')
    f = finding(b, 'UNAUTHORIZED_MATERIAL', 'HIGH', 'BATTERY batch received at a facility authorized only for ITEW.',
                o['rec']['recorded_at'] + td(minutes=5), 'RESOLVED', e=o['rec'], fac=4)
    recommend(b, 'REALLOCATE_FACILITY', 'URGENT', 'Move the lot to EcoReclaim Hosur Battery Unit.', f['detected_at'] + td(minutes=1), f=f, sfac=5,
              status='IMPLEMENTED', actioned_by=13, actioned_at=f['detected_at'] + td(hours=5))
    t2 = f['detected_at'] + td(hours=6)
    it = ev(b, 'TRANSPORTATION', 9, 5, 309.4, t2, veh=None, rem='Internal transfer by forklift between adjacent plots', src_city='Hosur')
    evid(b, it, 'OTHER', it['recorded_at'] + td(minutes=20), {'caption': 'Internal transfer note, Plot B-14 to Plot B-15'})
    e_ = ev(b, 'RECEIVING', 9, 5, 309.4, t2 + td(minutes=35))
    evid(b, e_, 'RECEIVING_REPORT', e_['recorded_at'] + td(minutes=40), {'quantity': 309.4})
    ev(b, 'PROCESSING', 9, 5, 309.4, t2 + td(days=4))
    recovery(b, 5, 309.4, t2 + td(days=8), 'battery', 0.9)
    invest(f, 19, f['detected_at'] + td(hours=2), 'CLOSED', f['detected_at'] + td(days=2), 'DATA_ENTRY_ERROR', 'TRANSPORTATION',
           'Driver delivered to wrong gate; lot moved to battery unit the same day.')
    scen('SC29', 'Material category not authorized at the receiving facility (batteries at ITEW plant)', [b],
         'Two RECEIVING events (wrong facility, then right one) and an internal transfer with NULL vehicle by the recycler itself.')

    b = sb('ITEW', L, 4, 640, D('2026-04-28 09:00'))
    o = chain(b, 11, 8, 8, D('2026-04-28 09:30'), 640, 640, 638.5, stop_after='PROCESSING', queue_days=4)
    x = sb('ITEW', L, 2, 455, D('2026-08-10 09:00'), exp=30)
    o2 = chain(x, 2, 7, 8, D('2026-08-10 09:30'), 455, 455, 454.1, stop_after='PROCESSING', queue_days=3)
    f = finding(x, 'EXPIRED_AUTHORIZATION', 'HIGH', 'Navya Chakan authorization valid until 30-06-2026; batch received 2026-08 after expiry.',
                o2['rec']['recorded_at'] + td(minutes=5), 'ESCALATED', e=o2['rec'], fac=8)
    invest(f, 20, f['detected_at'] + td(days=1), 'CLOSED', f['detected_at'] + td(days=9), 'REFERRED_TO_REGULATOR', 'RECEIVING',
           'Renewal application pending with MPCB; processing must stop until renewed.')
    x['status'] = 'ON_HOLD'
    scen('SC30', 'Batch received at a facility after its authorization expired', [b, x],
         f"{b['batch_id']} (April) is valid; {x['batch_id']} (August) is not -> EXPIRED_AUTHORIZATION, batch ON_HOLD.")

    b = sb('ITEW', L, 4, 290, D('2026-07-20 10:00'), by=7)
    o = chain(b, 11, 5, 4, D('2026-07-20 10:30'), 290, 290, 289.3, stop_after='RECEIVING')
    f = finding(b, 'SUSPENDED_STAKEHOLDER', 'HIGH', 'Batch created by UrbanBin Collection Services, suspended since 15-05-2026.', D('2026-07-20 10:05'),
                'UNDER_INVESTIGATION')
    invest(f, 24, D('2026-07-21 09:00'), 'IN_PROGRESS', notes='User account sneha.kulkarni still active though org is suspended.')
    b['status'] = 'ON_HOLD'
    recommend(b, 'CORRECTIVE_ACTION', 'HIGH', 'Deactivate user accounts of suspended organizations.', D('2026-07-21 09:30'), f=f, source='USER',
              created_by=24, status='PENDING')
    scen('SC31', 'Batch created by an active user of a SUSPENDED organization', [b], 'SUSPENDED_STAKEHOLDER; user-created (source USER) recommendation.')

    # --- Evidence ------------------------------------------------------------------------------
    b = sb('ITEW', MATERIALS['ITEW'][1][0], 1, 512, D('2026-10-06 09:00'))
    o = chain(b, 1, 5, 4, D('2026-10-06 09:30'), 512, 512, 512, profile='desktop', unexplained=0.8, docs=False, stop_after='RECOVERY')
    evid(b, o['col'], 'COLLECTION_RECEIPT', o['col']['recorded_at'] + td(minutes=20), {'quantity': 512})
    evid(b, o['tr'], 'TRANSPORT_MANIFEST', o['tr']['recorded_at'] + td(minutes=20), {'quantity': 512, 'vehicle_number': o['tr']['vehicle_number']})
    slip = evid(b, o['rec'], 'WEIGHBRIDGE_SLIP', o['rec']['recorded_at'] + td(minutes=30),
                {'quantity': 512, 'gross': 6312, 'tare': 5800, 'vehicle_number': o['rec']['vehicle_number']},
                integrity='MISMATCH', tamper_to={'quantity': 542, 'gross': 6342})
    slip['last_verified_at'] = D('2026-11-15 02:00')
    f = finding(b, 'EVIDENCE_HASH_MISMATCH', 'CRITICAL', 'Weighbridge slip hash changed after upload; file now shows NET 542 kg (event says 512 kg).',
                D('2026-11-15 02:05'), 'UNDER_INVESTIGATION', evd=slip, e=o['rec'])
    invest(f, 19, D('2026-11-15 11:00'), 'IN_PROGRESS', notes='Pulled MongoDB document history; requesting original slip from weighbridge operator.')
    FORCED_RISK[b['batch_id']] = (0.92, 0.55)
    scen('SC32', 'Evidence file modified after upload (SHA-256 mismatch)', [b],
         'Recompute sha256(file_body) from MongoDB != EVIDENCE.sha256_hash. integrity_status MISMATCH. CRITICAL.')

    b = sb('ITEW', L, 3, 610, D('2026-10-19 09:00'))
    o = chain(b, 3, 5, 4, D('2026-10-19 09:30'), 610, 610, 606.4, missing_docs=('WEIGHBRIDGE_SLIP', 'RECEIVING_REPORT'), stop_after='PROCESSING',
              queue_days=6)
    f = finding(b, 'MISSING_EVIDENCE', 'MEDIUM', 'No weighbridge slip or receiving report for the RECEIVING event.', o['rec']['recorded_at'] + td(hours=48),
                e=o['rec'])
    recommend(b, 'REQUEST_EVIDENCE', 'MEDIUM', 'Request weighbridge slip and GRN from EcoReclaim.', f['detected_at'] + td(minutes=1), f=f)
    scen('SC33', 'Receiving event with no supporting evidence', [b], 'MISSING_EVIDENCE MEDIUM, recommendation PENDING.')

    b = sb('ITEW', L, 1, 485, D('2026-09-15 09:00'))
    o = chain(b, 1, 5, 4, D('2026-09-15 09:30'), 485, 485, 470, docs=False, stop_after='RECOVERY', profile='laptop')
    evid(b, o['col'], 'COLLECTION_RECEIPT', o['col']['recorded_at'] + td(minutes=10), {'quantity': 485})
    evid(b, o['tr'], 'TRANSPORT_MANIFEST', o['tr']['recorded_at'] + td(minutes=10), {'quantity': 485, 'vehicle_number': o['tr']['vehicle_number']})
    fq = finding(b, 'QUANTITY_MISMATCH', 'HIGH', 'Receiving quantity 470.000 kg is short of transportation quantity 485.000 kg by 3.09%.',
                 o['rec']['recorded_at'] + td(minutes=5), 'RESOLVED', exp=485, recv=470, e=o['rec'])
    invest(fq, 20, fq['detected_at'] + td(days=1), 'CLOSED', fq['detected_at'] + td(days=4), 'DATA_ENTRY_ERROR', 'RECEIVING',
           'Weighbridge slip shows 485 kg; receiving clerk typed 470. No material missing.')
    slip = evid(b, o['rec'], 'WEIGHBRIDGE_SLIP', o['rec']['recorded_at'] + td(minutes=25),
                {'quantity': 485, 'gross': 6005, 'tare': 5520, 'vehicle_number': o['rec']['vehicle_number']},
                ocr_err={'quantity': '4B5', 'vehicle_number': misread(o['rec']['vehicle_number'])})
    f = finding(b, 'EVIDENCE_VALUE_MISMATCH', 'MEDIUM', 'Weighbridge slip (reviewed OCR) shows NET 485 kg; RECEIVING event records 470 kg.',
                slip['uploaded_at'] + td(minutes=10), 'RESOLVED', exp=485, recv=470, evd=slip, e=o['rec'])
    invest(f, 20, f['detected_at'] + td(days=1), 'CLOSED', f['detected_at'] + td(days=4), 'DATA_ENTRY_ERROR', 'RECEIVING',
           'Event quantity mistyped; slip is correct. Transport and collection also say 485.')
    scen('SC34', 'OCR value disagrees with recorded event; OCR misreads corrected by reviewer', [b],
         "Mongo: extracted_fields.quantity='4B5', reviewed_fields.quantity='485', corrections[] populated.")

    b = sb('ITEW', PH, 3, 95, D('2026-08-24 11:00'), exp=28)
    o = chain(b, 3, 5, 4, D('2026-08-24 11:30'), 95, 95, 94.6, docs=False, profile='phone', unexplained=0.8, producer=14)
    evid(b, o['col'], 'COLLECTION_RECEIPT', o['col']['recorded_at'] + td(minutes=15), {'quantity': 95}, ocr='FAILED')
    evid(b, o['tr'], 'TRANSPORT_MANIFEST', o['tr']['recorded_at'] + td(minutes=15), {'quantity': 95, 'vehicle_number': o['tr']['vehicle_number']})
    evid(b, o['rec'], 'RECEIVING_REPORT', o['rec']['recorded_at'] + td(hours=2), {'quantity': 94.6})
    scen('SC35', 'OCR failed on a handwritten receipt - fields entered manually', [b], "ocr_status FAILED; Mongo ocr.reviewed_fields filled, extracted_fields empty.")

    b = sb('CEEW', MATERIALS['CEEW'][2][0], 1, 730, D('2026-10-13 09:00'), exp=35)
    o = chain(b, 1, 6, 6, D('2026-10-13 09:40'), 730, 730, 727.3, profile='stb', stop_after='PROCESSING', queue_days=12)
    evid(b, None, 'PHOTO', D('2026-10-13 10:05'), {'caption': 'Loaded vehicle before dispatch, seal no. 448812'}, by=4)
    evid(b, None, 'OTHER', D('2026-10-14 12:30'), {'caption': 'Letter of authority from bulk consumer'}, by=4)
    scen('SC36', 'Evidence linked to the batch only (event_id NULL)', [b], 'Two evidence rows with NULL event_id; PHOTO has ocr_status NOT_APPLICABLE.')

    b1 = sb('ITEW', L, 2, 455, D('2026-09-29 09:00'))
    b2 = sb('ITEW', L, 2, 455, D('2026-10-06 09:00'))
    o1 = chain(b1, 2, 7, 4, D('2026-09-29 09:30'), 455, 455, 455, docs=False, stop_after='RECOVERY', profile='laptop', unexplained=0.6)
    o2 = chain(b2, 2, 7, 4, D('2026-10-06 09:30'), 455, 455, 455, docs=False, stop_after='PROCESSING', queue_days=4)
    for o_, b_ in [(o1, b1), (o2, b2)]:
        evid(b_, o_['col'], 'COLLECTION_RECEIPT', o_['col']['recorded_at'] + td(minutes=12), {'quantity': 455})
        evid(b_, o_['tr'], 'TRANSPORT_MANIFEST', o_['tr']['recorded_at'] + td(minutes=12), {'quantity': 455, 'vehicle_number': o_['tr']['vehicle_number']})
    s1 = evid(b1, o1['rec'], 'WEIGHBRIDGE_SLIP', o1['rec']['recorded_at'] + td(minutes=20),
              {'quantity': 455, 'gross': 5955, 'tare': 5500, 'vehicle_number': o1['rec']['vehicle_number']})
    s2 = evid(b2, o2['rec'], 'WEIGHBRIDGE_SLIP', o2['rec']['recorded_at'] + td(minutes=20), {}, reuse=s1,
              fname=f"{b2['batch_id']}_weighbridge_scan.jpg")
    f = finding(b2, 'DUPLICATE_EVIDENCE', 'HIGH', f"Weighbridge slip hash identical to evidence #{s1['evidence_id']} on {b1['batch_id']}.",
                s2['uploaded_at'] + td(minutes=3), evd=s2)
    recommend(b2, 'REQUEST_EVIDENCE', 'HIGH', 'Request the original weighbridge slip for this delivery.', f['detected_at'] + td(minutes=1), f=f)
    scen('SC37', 'Same document re-used for two batches (identical SHA-256)', [b1, b2], 'GROUP BY sha256_hash HAVING COUNT(DISTINCT batch_id) > 1.')

    # --- Units, sizes, precision, time ---------------------------------------------------------
    b = sb('ITEW', 'Feature phones and smartphones, counted at buy-back counters', 2, 1250, D('2026-10-26 10:00'), unit='UNITS', exp=28)
    o = chain(b, 2, 7, 4, D('2026-10-26 11:00'), 1250, 1250, 1250, stop_after='TRANSPORTATION')
    e = ev(b, 'RECEIVING', 9, 4, 186.4, o['tr']['event_timestamp'] + td(hours=8), unit='KG', veh=o['tr']['vehicle_number'])
    evid(b, e, 'RECEIVING_REPORT', e['recorded_at'] + td(hours=1), {'quantity': 186.4})
    f = finding(b, 'UNIT_INCONSISTENCY', 'MEDIUM', 'Batch tracked in UNITS (1250) but RECEIVING recorded in KG (186.400); stages cannot be compared.',
                e['recorded_at'] + td(minutes=5), e=e)
    recommend(b, 'CORRECTIVE_ACTION', 'MEDIUM', 'Record a unit count at receiving or define an average-weight conversion for this batch.',
              f['detected_at'] + td(minutes=1), f=f)
    scen('SC38', 'Unit-of-measure inconsistency (UNITS vs KG)', [b], 'Quantity comparisons must check unit first.')

    b = sb('BATTERY', 'Swollen power-bank cells from retail returns (12 cells)', 1, 0.85, D('2026-09-09 15:00'), exp=45)
    chain(b, 1, 5, 5, D('2026-09-09 15:20'), 0.85, 0.85, 0.85, profile='battery', unexplained=0, producer=14)
    scen('SC39', 'Very small batch (0.850 kg)', [b], 'Precision at 3 decimals end to end; certificate issued for 0.850 kg (no flooring below 1 kg).')

    b = sb('CEEW', CRT, 3, 18500, D('2026-07-01 08:00'), exp=45)
    e = ev(b, 'COLLECTION', 3, 3, 18500, D('2026-07-01 08:30'))
    evid(b, e, 'COLLECTION_RECEIPT', e['recorded_at'] + td(minutes=30), {'quantity': 18500})
    t = D('2026-07-02 06:00')
    for veh, q in [('TS08UB5516', 7000), ('TS09EX2204', 6500), ('TS07HJ8830', 5000)]:
        e1 = ev(b, 'TRANSPORTATION', 6, 6, q, t, veh=veh, src_city='Mysuru')
        evid(b, e1, 'TRANSPORT_MANIFEST', e1['recorded_at'] + td(minutes=15), {'quantity': q, 'vehicle_number': veh})
        evid(b, e1, 'E_WAY_BILL', e1['recorded_at'] + td(minutes=18), {'quantity': q, 'vehicle_number': veh})
        e2 = ev(b, 'RECEIVING', 10, 6, q - R.choice([0, 5, 10]), t + td(hours=R.uniform(18, 24)), veh=veh)
        evid(b, e2, 'WEIGHBRIDGE_SLIP', e2['recorded_at'] + td(minutes=20), {'quantity': e2['quantity'], 'gross': e2['quantity'] + 9800, 'tare': 9800,
                                                                            'vehicle_number': veh})
        t += td(hours=5)
    rq = sum(x['quantity'] for x in EVB[b['batch_id']] if x['event_type'] == 'RECEIVING')
    ev(b, 'PROCESSING', 10, 6, rq, D('2026-07-12 08:00'))
    recovery(b, 6, rq, D('2026-07-22 09:00'), 'crt', 1.2)
    ev(b, 'CERTIFICATION', 10, 6, math.floor(rq), D('2026-08-05 12:00'))
    c = cert(10, 15, 'CEEW', math.floor(rq), D('2026-08-05 12:00'))
    claim(c, b, 15, 10000, D('2026-08-20 12:00'))
    claim(c, b, 15, math.floor(rq) - 10000, D('2026-09-18 12:00'))
    c['status'] = 'FULLY_CLAIMED'
    scen('SC40', 'Very large batch moved on three trucks (18,500 kg CRT)', [b],
         'Several TRANSPORTATION/RECEIVING events per batch - verification must SUM by stage. Two partial claims.')

    b = sb('ITEW', MATERIALS['ITEW'][3][0], 1, 1234.567, D('2026-08-25 09:00'), exp=32)
    chain(b, 1, 5, 4, D('2026-08-25 09:30'), 1234.567, 1234.567, 1233.982, profile='network', unexplained=0.6, producer=14)
    scen('SC41', 'Three-decimal quantities (1234.567 -> 1233.982)', [b], 'DECIMAL(12,3) round-trip; 0.047% difference, no finding.')

    b = sb('ITEW', L, 1, 205, D('2026-09-02 13:00'))
    e1 = ev(b, 'COLLECTION', 1, 1, 205, D('2026-09-02 14:00'))
    e2 = ev(b, 'TRANSPORTATION', 5, 4, 205, D('2026-09-02 14:00'), veh='KA01AK4417', src_city='Bengaluru', rem='Doorstep pickup - loaded straight onto truck')
    e3 = ev(b, 'RECEIVING', 9, 4, 204.7, D('2026-09-02 16:45'), veh='KA01AK4417')
    for e_, d_ in [(e1, 'COLLECTION_RECEIPT'), (e2, 'TRANSPORT_MANIFEST'), (e3, 'RECEIVING_REPORT')]:
        evid(b, e_, d_, e_['recorded_at'] + td(minutes=20), {'quantity': e_['quantity']})
    ev(b, 'PROCESSING', 9, 4, 204.7, D('2026-09-06 09:00'))
    recovery(b, 4, 204.7, D('2026-09-09 10:00'), 'laptop', 0.7)
    scen('SC42', 'Two events with IDENTICAL timestamps (collection = transport)', [b], 'Ordering rule must be <=, not <. No finding.')

    b = sb('ITEW', L, 1, 333, D('2025-12-31 21:30'))
    e1 = ev(b, 'COLLECTION', 1, 1, 333, D('2025-12-31 23:48'), rem='Year-end office clearance')
    e2 = ev(b, 'TRANSPORTATION', 5, 4, 333, D('2026-01-01 00:20'), veh='KA51AF3382', src_city='Bengaluru')
    e3 = ev(b, 'RECEIVING', 9, 4, 332.6, D('2026-01-01 06:15'), veh='KA51AF3382')
    for e_, d_ in [(e1, 'COLLECTION_RECEIPT'), (e2, 'TRANSPORT_MANIFEST'), (e3, 'WEIGHBRIDGE_SLIP'), (e3, 'RECEIVING_REPORT')]:
        flds = {'quantity': e_['quantity']}
        if d_ == 'WEIGHBRIDGE_SLIP':
            flds.update(vehicle_number='KA51AF3382', tare=5120, gross=5452.6)
        evid(b, e_, d_, e_['recorded_at'] + td(minutes=25), flds)
    ev(b, 'PROCESSING', 9, 4, 332.6, D('2026-01-05 09:00'))
    recovery(b, 4, 332.6, D('2026-01-08 10:00'), 'laptop', 0.6)
    ev(b, 'CERTIFICATION', 9, 4, 332, D('2026-01-19 12:00'))
    c = cert(9, 13, 'ITEW', 332, D('2026-01-19 12:00'), status='FULLY_CLAIMED')
    claim(c, b, 13, 332, D('2026-01-27 12:00'))
    scen('SC43', 'Lifecycle crosses the year boundary (31-Dec 23:48 -> 01-Jan)', [b], 'Monthly/annual reports must not drop or double count it.')

    b = sb('ITEW', PCB, 1, 260, D('2026-10-30 09:00'), exp=25)
    o = chain(b, 1, 5, 4, D('2026-10-30 09:30'), 260, 260, 259.5, stop_after='RECEIVING', docs=False)
    o['tr']['vehicle_number'] = None
    o['rec']['vehicle_number'] = None
    f = finding(b, 'INCOMPLETE_RECORD', 'LOW', 'TRANSPORTATION event has no vehicle number.', o['tr']['recorded_at'] + td(minutes=5), e=o['tr'])
    f2 = finding(b, 'MISSING_EVIDENCE', 'MEDIUM', 'No manifest, weighbridge slip or receipt uploaded for any stage.', o['rec']['recorded_at'] + td(hours=48))
    recommend(b, 'REQUEST_EVIDENCE', 'MEDIUM', 'Request Form-6 manifest with vehicle number from Swift Haul.', f['detected_at'] + td(minutes=1), f=f,
              status='EXPIRED')
    scen('SC44', 'Transport record without a vehicle number; batch with zero evidence', [b], 'INCOMPLETE_RECORD + MISSING_EVIDENCE; recommendation EXPIRED (older than 14 days, no action).')

    b1 = sb('ITEW', L, 1, 380, D('2026-11-04 08:30'))
    b2 = sb('CEEW', LED, 1, 1100, D('2026-11-04 09:00'), exp=40)
    e1 = ev(b1, 'COLLECTION', 1, 1, 380, D('2026-11-04 09:00'))
    e2 = ev(b1, 'TRANSPORTATION', 5, 4, 380, D('2026-11-04 10:00'), veh='KA05MN4821', src_city='Bengaluru')
    e3 = ev(b1, 'RECEIVING', 9, 4, 379.4, D('2026-11-04 12:10'), veh='KA05MN4821')
    e4 = ev(b2, 'COLLECTION', 1, 1, 1100, D('2026-11-04 09:20'))
    e5 = ev(b2, 'TRANSPORTATION', 5, 6, 1100, D('2026-11-04 11:30'), veh='KA05MN4821', src_city='Bengaluru')
    e6 = ev(b2, 'RECEIVING', 10, 6, 1098.5, D('2026-11-05 03:40'), veh='KA05MN4821')
    for e_, d_ in [(e1, 'COLLECTION_RECEIPT'), (e2, 'TRANSPORT_MANIFEST'), (e3, 'RECEIVING_REPORT'),
                   (e4, 'COLLECTION_RECEIPT'), (e5, 'TRANSPORT_MANIFEST'), (e6, 'RECEIVING_REPORT')]:
        evid(b1 if e_['batch_id'] == b1['batch_id'] else b2, e_, d_, e_['recorded_at'] + td(minutes=30),
             {'quantity': e_['quantity'], **({'vehicle_number': e_['vehicle_number']} if e_['event_type'] == 'TRANSPORTATION' else {})})
    f = finding(b2, 'VEHICLE_CONFLICT', 'HIGH', f"Vehicle KA05MN4821 departed for Sangareddy at 11:30 while still en route to Hosur ({b1['batch_id']}, arrived 12:10).",
                e5['recorded_at'] + td(minutes=5), e=e5)
    recommend(b2, 'INVESTIGATE_DISCREPANCY', 'HIGH', 'Verify vehicle assignment with Swift Haul trip sheets and GPS.', f['detected_at'] + td(minutes=1), f=f)
    FORCED_RISK[b2['batch_id']] = (0.85, 0.33)
    scen('SC45', 'Same vehicle in two places at overlapping times', [b1, b2], 'VEHICLE_CONFLICT HIGH. Latest risk_score = 0.8500 -> CRITICAL (boundary).')

    # --- Delays, stalls, holds, investigations ------------------------------------------------
    b = sb('ITEW', MATERIALS['ITEW'][1][0], 2, 1450, D('2026-10-08 09:00'))
    o = chain(b, 2, 7, 4, D('2026-10-08 09:30'), 1450, 1450, stop_after='TRANSPORTATION')
    f = finding(b, 'OVERDUE_STAGE', 'MEDIUM', 'In transit for more than 14 days with no RECEIVING event (expected transit < 12 h).',
                o['tr']['event_timestamp'] + td(days=14), 'OPEN', e=o['tr'])
    recommend(b, 'PRIORITIZE_BATCH', 'HIGH', 'Contact Coromandel Carriers for the current location of the consignment.', f['detected_at'] + td(minutes=1), f=f)
    scen('SC46', 'Batch stalled in transit for ~40 days', [b], 'Status IN_TRANSIT; high delay_probability; OVERDUE_STAGE.')

    b = sb('CEEW', LED, 3, 2100, D('2026-09-16 09:00'), exp=40)
    o = chain(b, 3, 6, 6, D('2026-09-16 09:30'), 2100, 2100, 2094, stop_after='RECEIVING')
    f = finding(b, 'OVERDUE_STAGE', 'MEDIUM', 'Received 60+ days ago and not yet processed (expected total lifecycle 40 days).',
                o['rec']['event_timestamp'] + td(days=40), 'OPEN', e=o['rec'])
    recommend(b, 'PRIORITIZE_BATCH', 'HIGH', 'Schedule dismantling slot at Vasudha Patancheru this week.', f['detected_at'] + td(minutes=1), f=f)
    FORCED_RISK[b['batch_id']] = (0.58, 0.91)
    scen('SC47', 'Received but not processed - predicted delay', [b], 'delay_probability 0.91, predicted_delay_days > 0, risk MEDIUM: delay != fraud risk.')

    b = sb('ITEW', MATERIALS['ITEW'][1][0], 2, 2400, D('2026-08-19 09:00'))
    o = chain(b, 2, 7, 4, D('2026-08-19 09:30'), 2400, 2400, 1872, veh='TN09BQ6631', stop_after='RECEIVING')
    f = finding(b, 'QUANTITY_MISMATCH', 'CRITICAL', 'Receiving 1872.000 kg vs transport 2400.000 kg: 22.00% short.', o['rec']['recorded_at'] + td(minutes=5),
                'ESCALATED', exp=2400, recv=1872, e=o['rec'])
    invest(f, 19, f['detected_at'] + td(hours=4), 'CLOSED', f['detected_at'] + td(days=15), 'MATERIAL_DIVERSION_SUSPECTED', 'TRANSPORTATION',
           'GPS shows 3 h 40 min halt near Krishnagiri; seal number on arrival differs from manifest. Referred to admin and TNPCB.')
    b['status'] = 'ON_HOLD'
    FORCED_RISK[b['batch_id']] = (1.0, 0.97)
    scen('SC48', 'Large shortfall (22%) - suspected diversion, batch ON_HOLD', [b], 'CRITICAL; latest risk_score = 1.0000 (upper bound).')

    b = sb('ITEW', L, 1, 870, D('2026-03-02 09:00'))
    o = chain(b, 1, 5, 4, D('2026-03-02 09:30'), 870, 870, 851.7, profile='laptop', unexplained=0.6, producer=13)
    f = finding(b, 'QUANTITY_MISMATCH', 'MEDIUM', 'Receiving 851.700 kg vs transport 870.000 kg (2.10%).', o['rec']['recorded_at'] + td(minutes=5), 'RESOLVED',
                exp=870, recv=851.7, e=o['rec'])
    invest(f, 21, f['detected_at'] + td(days=1), 'CLOSED', f['detected_at'] + td(days=7), 'WEIGHBRIDGE_CALIBRATION', 'COLLECTION',
           'Peenya weighbridge stamping expired Feb-2026; over-read ~2%. Recalibrated 12-03-2026.')
    b2 = sb('ITEW', PCB, 3, 540, D('2026-04-13 09:00'), exp=25)
    o = chain(b2, 3, 5, 4, D('2026-04-13 09:30'), 540, 540, 532.4, profile='pcb', unexplained=0.6, producer=14)
    f = finding(b2, 'QUANTITY_MISMATCH', 'MEDIUM', 'Receiving 532.400 kg vs transport 540.000 kg (1.41%).', o['rec']['recorded_at'] + td(minutes=5), 'DISMISSED',
                exp=540, recv=532.4, e=o['rec'])
    invest(f, 20, f['detected_at'] + td(days=1), 'CLOSED', f['detected_at'] + td(days=2), 'NO_ISSUE', None,
           'Cardboard boxes removed before weighing per intake SOP.')
    recommend(b2, 'RECHECK_QUANTITY', 'MEDIUM', 'Re-weigh lot.', f['detected_at'] + td(minutes=1), f=f, status='REJECTED', actioned_by=20,
              actioned_at=f['detected_at'] + td(days=2))
    scen('SC49', 'False positives: one RESOLVED (calibration, root cause at COLLECTION), one DISMISSED', [b, b2],
         'root_cause_stage can differ from the stage where the mismatch appeared. Rejected recommendation.')

    b = sb('ITEW', L, 2, 760, D('2026-06-15 09:00'))
    o = chain(b, 2, 7, 4, D('2026-06-15 09:30'), 760, 760, 731.2, profile='laptop', unexplained=0.6, certify=False)
    f = finding(b, 'QUANTITY_MISMATCH', 'HIGH', 'Receiving 731.200 kg vs transport 760.000 kg (3.79%).', o['rec']['recorded_at'] + td(minutes=5),
                'UNDER_INVESTIGATION', exp=760, recv=731.2, e=o['rec'])
    d0 = f['detected_at']
    invest(f, 21, d0 + td(days=1), 'REASSIGNED', d0 + td(days=46), None, None, 'Auditor left the firm; handed over.')
    invest(f, 20, d0 + td(days=46), 'CLOSED', d0 + td(days=60), 'INCONCLUSIVE', 'RECEIVING', 'Transporter did not respond.')
    invest(f, 19, D('2026-10-28 10:00'), 'IN_PROGRESS', notes='Reopened: Coromandel submitted GPS logs on 27-10-2026.')
    scen('SC50', 'Investigation reassigned, closed inconclusive, then reopened', [b], 'Three INVESTIGATION rows for one finding; first assignee is now inactive.')

    b = sb('ITEW', 'Refrigerators mislabelled as IT equipment', 1, 940, D('2026-10-20 09:00'))
    e1 = ev(b, 'COLLECTION', 1, 1, 940, D('2026-10-20 09:30'))
    e2 = ev(b, 'TRANSPORTATION', 5, 4, 940, D('2026-10-20 13:00'), veh='KA53C7719', src_city='Bengaluru')
    e3 = ev(b, 'RECEIVING', 9, 4, 0, D('2026-10-20 15:20'), veh='KA53C7719', rem='Load rejected at gate: LSEEW (refrigerators) not authorized at this plant')
    e4 = ev(b, 'TRANSPORTATION', 5, 1, 940, D('2026-10-20 15:50'), veh='KA53C7719', src_city='Hosur', rem='Returned to origin')
    evid(b, e1, 'COLLECTION_RECEIPT', e1['recorded_at'] + td(minutes=15), {'quantity': 940})
    for e_ in (e2, e4):
        evid(b, e_, 'TRANSPORT_MANIFEST', e_['recorded_at'] + td(minutes=10), {'quantity': 940, 'vehicle_number': 'KA53C7719'})
    evid(b, e3, 'OTHER', e3['recorded_at'] + td(minutes=15), {'caption': 'Gate rejection note: LSEEW material not covered by authorization'})
    evid(b, e3, 'PHOTO', e3['recorded_at'] + td(minutes=16), {'caption': 'Refrigerators on rejected truck at gate'})
    f = finding(b, 'QUANTITY_MISMATCH', 'LOW', 'RECEIVING recorded 0.000 kg - load rejected and returned.', e3['recorded_at'] + td(minutes=5), 'RESOLVED',
                exp=940, recv=0, e=e3)
    invest(f, 19, f['detected_at'] + td(hours=3), 'CLOSED', f['detected_at'] + td(hours=20), 'NO_ISSUE', 'COLLECTION', 'Misclassification at source.')
    b['status'] = 'REJECTED'
    scen('SC51', 'Zero-quantity receiving (load rejected) and return trip', [b], 'quantity = 0 allowed by CHECK (>= 0); batch REJECTED.')

    b = sb('ITEW', L, 1, 300, D('2026-11-18 16:40'))
    scen('SC52', 'Batch just created - no events, no evidence, no risk assessment yet', [b], 'LEFT JOINs must handle NULLs.')

    b = sb('BATTERY', BAT, 1, 420, D('2026-06-29 09:00'), exp=45)
    chain(b, 1, 5, 5, D('2026-06-29 09:30'), 420, 420, 419.2, profile='battery', unexplained=0.9, producer=13)
    scen('SC53', 'Clean Li-ion battery batch with BLACK_MASS and HAZARDOUS_RESIDUE outputs', [b], 'Hazardous fractions; no findings.')

    # risk history for SC02 (rising) is created in risk() using these explicit points
    FORCED_RISK[SC02['batch_id']] = [(D('2026-10-27 11:00'), 0.12, 0.10, 'rf-v1.1'),
                                     (D('2026-10-28 18:00'), 0.47, 0.22, 'rf-v1.1'),
                                     (D('2026-11-04 09:00'), 0.78, 0.40, 'rf-v1.2')]


# ----------------------------------------------------------------------------------------------
# Risk assessments
# ----------------------------------------------------------------------------------------------
def sig(x):
    return 1 / (1 + math.exp(-x))


def risk():
    for b in BATCH.values():
        set_status(b)
    order = sorted(BATCH.values(), key=lambda b: b['created_at'])
    tr_of = {}
    fac_of = {}
    for b in order:
        evs = EVB[b['batch_id']]
        tr_of[b['batch_id']] = next((e['organization_id'] for e in evs if e['event_type'] == 'TRANSPORTATION'), None)
        fac_of[b['batch_id']] = next((e['facility_id'] for e in evs if e['event_type'] == 'RECEIVING'), None)

    def hist(key_map, key, t):
        prior = [bid for bid, k in key_map.items() if k == key and BATCH[bid]['created_at'] < t]
        if not prior:
            return 0.0, 0
        bad = sum(1 for bid in prior if any(f['detected_at'] < t and f['finding_type'] in ('QUANTITY_MISMATCH', 'MASS_BALANCE')
                                            for f in FINDB[bid]))
        return bad / len(prior), len(prior)

    def feats(b, t):
        bid = b['batch_id']
        evs = [e for e in EVB[bid] if e['event_timestamp'] <= t]
        by = defaultdict(float)
        for e in evs:
            if e['event_type'] != 'RECOVERY' and e['unit'] == b['unit']:
                by[e['event_type']] += e['quantity']
        stages = [s for s in ('COLLECTION', 'TRANSPORTATION', 'RECEIVING') if s in by]
        disc = 0.0
        for a, c in zip(stages, stages[1:]):
            if by[a] > 0:
                disc = max(disc, abs(by[c] - by[a]) / by[a] * 100)
        rec = sum(e['quantity'] for e in evs if e['event_type'] == 'RECOVERY')
        mb = abs(by['PROCESSING'] - rec) / by['PROCESSING'] * 100 if by.get('PROCESSING') and rec else 0.0
        fs = [f for f in FINDB[bid] if f['detected_at'] <= t]
        miss = sum(1 for f in fs if f['finding_type'] == 'MISSING_EVIDENCE')
        hi = sum(1 for f in fs if f['severity'] in ('HIGH', 'CRITICAL'))
        trr, trn = hist(tr_of, tr_of[bid], t) if tr_of[bid] else (0.0, 0)
        fcr, fcn = hist(fac_of, fac_of[bid], t) if fac_of[bid] else (0.0, 0)
        start = min((e['event_timestamp'] for e in evs), default=b['created_at'])
        age = max(0.0, (t - start).total_seconds() / 86400)
        done = any(e['event_type'] == 'CERTIFICATION' for e in evs)
        return dict(max_stage_discrepancy_pct=round(disc, 2), mass_balance_gap_pct=round(mb, 2), missing_evidence_count=miss,
                    high_severity_findings=hi, transporter_issue_rate=round(trr, 3), facility_issue_rate=round(fcr, 3),
                    days_in_lifecycle=round(age, 1), expected_days=b['expected_processing_days'], completed=done,
                    is_vasudha=fac_of[bid] in (6, 7))

    def score(fe):
        contrib = {'max_stage_discrepancy_pct': 0.42 * min(fe['max_stage_discrepancy_pct'], 15),
                   'mass_balance_gap_pct': 0.30 * min(fe['mass_balance_gap_pct'], 15),
                   'missing_evidence_count': 0.7 * fe['missing_evidence_count'],
                   'high_severity_findings': 0.9 * fe['high_severity_findings'],
                   'transporter_issue_rate': 3.0 * fe['transporter_issue_rate'],
                   'facility_issue_rate': 2.2 * fe['facility_issue_rate']}
        rs = sig(-3.1 + sum(contrib.values()) + R.gauss(0, 0.3))
        ratio = fe['days_in_lifecycle'] / fe['expected_days']
        dcon = {'days_in_lifecycle': 3.2 * ratio, 'facility_issue_rate': 1.4 * fe['facility_issue_rate'] + (0.8 if fe['is_vasudha'] else 0),
                'open_findings': 0.4 * fe['high_severity_findings']}
        dp = sig(-2.6 + sum(dcon.values()) + R.gauss(0, 0.3))
        if fe['completed']:
            dp = min(dp, R.uniform(0.01, 0.08))
        return rs, dp, contrib, dcon

    def emit(b, t, rs, dp, fe, contrib, ver=None):
        top = sorted(contrib.items(), key=lambda kv: -kv[1])[:3]
        tot = sum(v for _, v in top) or 1
        cf = {'top_factors': [{'factor': k, 'value': fe.get(k), 'weight': round(v / tot, 3)} for k, v in top if v > 0],
              'feature_snapshot': fe}
        pdd = int(round(dp * b['expected_processing_days'] * 0.6)) if dp >= 0.5 else 0
        ver = ver or ('rf-v1.0' if t < dt.datetime(2026, 6, 1) else ('rf-v1.1' if t < dt.datetime(2026, 11, 1) else 'rf-v1.2'))
        a = add('RISK_ASSESSMENT', assessment_id=None, batch_id=b['batch_id'], risk_score=round(rs, 4), delay_probability=round(dp, 4),
                predicted_delay_days=pdd if not fe['completed'] else None, contributing_factors=cf, model_version=ver, assessed_at=t)
        aud(t, None, 'RUN_RISK_MODEL', 'RISK_ASSESSMENT', None, None, {'batch_id': b['batch_id'], 'risk_score': round(rs, 4), 'model_version': ver})
        return a

    for b in order:
        bid = b['batch_id']
        evs = EVB[bid]
        if not evs:
            continue  # SC52: never scored
        forced = FORCED_RISK.get(bid)
        if isinstance(forced, list):
            for t, rs, dp, ver in forced:
                fe = feats(b, t)
                emit(b, t, rs, dp, fe, score(fe)[2], ver)
            continue
        times = []
        rec = next((e for e in evs if e['event_type'] == 'RECEIVING'), None)
        if rec:
            times.append(rec['recorded_at'] + td(hours=2))
        proc = next((e for e in evs if e['event_type'] == 'RECOVERY'), None)
        if proc and proc['recorded_at'] <= NOW:
            times.append(proc['recorded_at'] + td(hours=3))
        if not any(e['event_type'] == 'CERTIFICATION' for e in evs):
            times.append(dt.datetime(2026, 11, 18, 2, 0))  # nightly re-score
        if not times:
            times.append(evs[0]['recorded_at'] + td(hours=1))
        times = sorted(set(t for t in times if t <= NOW))
        for i, t in enumerate(times):
            fe = feats(b, t)
            rs, dp, contrib, _ = score(fe)
            if forced and i == len(times) - 1:
                rs, dp = forced
            emit(b, t, rs, dp, fe, contrib)
        latest = T['RISK_ASSESSMENT'][-1]
        if latest['risk_score'] >= 0.65 and b['status'] not in ('CERTIFIED', 'PROCESSED', 'SPLIT', 'MERGED', 'REJECTED') and \
                not any(r['batch_id'] == bid and r['recommendation_type'] == 'PRIORITIZE_BATCH' for r in T['RECOMMENDATION']):
            recommend(b, 'PRIORITIZE_BATCH', 'HIGH' if latest['risk_score'] < 0.85 else 'URGENT',
                      f"Risk score {latest['risk_score']:.2f}: prioritise auditor review of {bid}.", latest['assessed_at'] + td(minutes=2))
    T['RISK_ASSESSMENT'].sort(key=lambda a: a['assessed_at'])
    for i, a in enumerate(T['RISK_ASSESSMENT'], 1):
        a['assessment_id'] = i


# ----------------------------------------------------------------------------------------------
# Audit log extras (logins, admin actions) and finalisation
# ----------------------------------------------------------------------------------------------
def admin_audit():
    aud(D('2026-03-15 11:00'), 1, 'DEACTIVATE_USER', 'USER', 2, {'is_active': True}, {'is_active': False})
    aud(D('2026-05-15 10:30'), 1, 'UPDATE_STATUS', 'ORGANIZATION', 4, {'status': 'ACTIVE'}, {'status': 'SUSPENDED', 'reason': 'Show-cause notice from MPCB'})
    aud(D('2026-05-15 10:32'), 1, 'UPDATE_STATUS', 'FACILITY', 11, {'status': 'ACTIVE'}, {'status': 'SUSPENDED'})
    aud(D('2026-05-31 18:00'), 1, 'UPDATE_STATUS', 'ORGANIZATION', 8, {'status': 'ACTIVE'}, {'status': 'INACTIVE', 'reason': 'Ceased operations'})
    aud(D('2026-05-31 18:02'), 1, 'DEACTIVATE_USER', 'USER', 12, {'is_active': True}, {'is_active': False})
    aud(D('2026-07-01 09:00'), 1, 'UPDATE_STATUS', 'FACILITY', 10, {'status': 'ACTIVE'}, {'status': 'SUSPENDED', 'reason': 'Fire NOC expired'})
    aud(D('2026-08-01 09:15'), 1, 'DEACTIVATE_USER', 'USER', 21, {'is_active': True}, {'is_active': False})
    aud(D('2026-04-01 09:30'), 1, 'CREATE', 'USER', 24, None, {'role': 'AUDITOR', 'organization_id': None})
    aud(D('2026-06-02 14:10'), 1, 'UPDATE_ROLE', 'USER', 14, {'role': 'TRANSPORTER'}, {'role': 'RECYCLER'})
    aud(D('2026-11-03 12:00'), 1, 'CREATE', 'ORGANIZATION', 17, None, {'org_name': 'Kolkata Kabadi Collective'})
    aud(D('2026-10-28 16:20'), 1, 'CREATE', 'USER', 22, None, {'role': 'RECYCLER', 'organization_id': 9})
    # brute-force style failed logins against an auditor account
    t = D('2026-11-12 02:13')
    for i in range(6):
        AUD.append((t + td(seconds=37 * i), None, 'LOGIN_FAILED', 'USER', '19', None, {'email': USER[19]['email'], 'reason': 'bad_password'}, '185.220.101.%d' % (40 + i)))
    AUD.append((t + td(seconds=240), None, 'ACCOUNT_LOCKED', 'USER', '19', None, {'lock_minutes': 30}, None))
    # regular logins
    for u in USER.values():
        if u['user_id'] == 22:
            continue  # created recently, never logged in
        endt = {2: D('2026-03-15 11:00'), 12: D('2026-05-31 18:00'), 21: D('2026-08-01 09:15')}.get(u['user_id'], NOW)
        t = max(u['created_at'], dt.datetime(2025, 11, 20)) + td(days=R.uniform(0, 5))
        last = None
        while t < endt:
            if t.weekday() < 6:
                tt = t.replace(hour=R.randint(8, 19), minute=R.randint(0, 59))
                if tt < endt:
                    ipf = IP.get(u['organization_id'], IP[None])
                    AUD.append((tt, u['user_id'], 'LOGIN', 'USER', str(u['user_id']), None, None, ipf % R.randint(2, 250)))
                    last = tt
            t += td(days=R.uniform(2, 6) if u['role'] != 'ADMIN' else R.uniform(1, 3))
        u['last_login_at'] = last


def finalize():
    for b in BATCH.values():
        set_status(b)
    for e in T['LIFECYCLE_EVENT']:
        if e['event_timestamp'] > NOW:
            pass
    # certificates expiring
    for c in T['EPR_CERTIFICATE']:
        if c['status'] == 'ACTIVE' and c['expiry_date'] < NOW.date():
            c['status'] = 'EXPIRED'
    AUD.sort(key=lambda a: a[0])
    for i, a in enumerate(AUD, 1):
        if len(a) == 7:
            ts, u, act, et, eid, old, new = a
            ip = None if u is None else IP.get(USER[u]['organization_id'], IP[None]) % ((u * 37) % 200 + 20)
        else:
            ts, u, act, et, eid, old, new, ip = a
        T['AUDIT_LOG'].append(dict(log_id=i, user_id=u, action=act, entity_type=et, entity_id=eid, old_value=old, new_value=new,
                                   ip_address=ip, logged_at=ts))
    # evidence ids are already sequential; keep evidence sorted by id
    T['EVIDENCE'].sort(key=lambda r: r['evidence_id'])


# ----------------------------------------------------------------------------------------------
# Output
# ----------------------------------------------------------------------------------------------
def colspec(table):
    return next(s for s in SCHEMA if s[0] == table)


def fmt_val(v, ctype):
    if v is None:
        return None
    if ctype == 'JSON':
        return json.dumps(v, ensure_ascii=False, default=str)
    if isinstance(v, bool):
        return 1 if v else 0
    if isinstance(v, dt.datetime):
        return v.strftime('%Y-%m-%d %H:%M:%S')
    if isinstance(v, dt.date):
        return v.strftime('%Y-%m-%d')
    if isinstance(ctype, str) and ctype.startswith('DECIMAL'):
        s = int(ctype.split(',')[1].rstrip(')'))
        return f'{float(v):.{s}f}'
    return v


def rows_for(table):
    _, cols, *_ = colspec(table)
    out = []
    for r in T[table]:
        out.append([fmt_val(r.get(c), t) for c, t, _ in cols])
    return [c for c, _, _ in cols], out


def sql_lit(v):
    if v is None:
        return 'NULL'
    if isinstance(v, (int, float)):
        return str(v)
    s = str(v).replace('\\', '\\\\').replace("'", "''").replace('\n', '\\n')
    return f"'{s}'"


def write_all(outdir):
    os.makedirs(os.path.join(outdir, 'csv'), exist_ok=True)
    with open(os.path.join(outdir, '01_schema.sql'), 'w', encoding='utf-8') as fh:
        fh.write(mysql_ddl())
    with open(os.path.join(outdir, 'sqlite_schema.sql'), 'w', encoding='utf-8') as fh:
        fh.write('-- SQLite copy of the schema, used only by the offline demo mode (backend/scripts/init_offline.py)\n')
        fh.write(sqlite_ddl() + '\n')
    with open(os.path.join(outdir, '02_seed_data.sql'), 'w', encoding='utf-8') as fh:
        fh.write('-- E-WasteTrace synthetic seed data (generated, seed 20261119, reference NOW = 2026-11-19 12:00 IST)\n')
        fh.write('USE ewastetrace;\nSET NAMES utf8mb4;\nSTART TRANSACTION;\n\n')
        for name, *_ in SCHEMA:
            cols, rows = rows_for(name)
            fh.write(f'-- {name}: {len(rows)} rows\n')
            for i in range(0, len(rows), 200):
                chunk = rows[i:i + 200]
                fh.write(f"INSERT INTO `{name}` ({', '.join('`%s`' % c for c in cols)}) VALUES\n")
                fh.write(',\n'.join('(' + ', '.join(sql_lit(v) for v in r) + ')' for r in chunk) + ';\n')
            fh.write('\n')
        fh.write('COMMIT;\n')
    for name, *_ in SCHEMA:
        cols, rows = rows_for(name)
        with open(os.path.join(outdir, 'csv', f'{name}.csv'), 'w', newline='', encoding='utf-8') as fh:
            w = csv.writer(fh)
            w.writerow(cols)
            for r in rows:
                w.writerow(['' if v is None else v for v in r])
    with open(os.path.join(outdir, 'mongodb_evidence_documents.json'), 'w', encoding='utf-8') as fh:
        json.dump(MONGO, fh, ensure_ascii=False, indent=1, default=str)
    with open(os.path.join(outdir, 'scenarios.json'), 'w', encoding='utf-8') as fh:
        json.dump([{'code': c, 'title': t, 'batches': b, 'expect': e} for c, t, b, e in SCEN], fh, indent=1, ensure_ascii=False)


def sqlite_check(outdir):
    db = sqlite3.connect(':memory:')
    db.execute('PRAGMA foreign_keys = ON')
    db.executescript(sqlite_ddl())
    for name, *_ in SCHEMA:
        cols, rows = rows_for(name)
        db.executemany(f'INSERT INTO "{name}" ({",".join(cols)}) VALUES ({",".join("?" * len(cols))})', rows)
    db.commit()
    bad = db.execute('PRAGMA foreign_key_check').fetchall()
    assert not bad, bad
    return db


if __name__ == '__main__':
    outdir = sys.argv[1]
    scenarios()
    register_manual_trips()
    background()
    risk()
    admin_audit()
    finalize()
    write_all(outdir)
    db = sqlite_check(outdir)
    for name, *_ in SCHEMA:
        print(f'{name:24s}{db.execute(f"SELECT COUNT(*) FROM \"{name}\"").fetchone()[0]:>7d}')
    print('mongo docs', len(MONGO), 'scenarios', len(SCEN))
