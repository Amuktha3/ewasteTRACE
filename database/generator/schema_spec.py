"""Single source of truth for the E-WasteTrace relational schema (14 tables).
Used to emit MySQL 8 DDL and an SQLite copy for validation."""

MATERIAL_CATS = ('ITEW', 'CEEW', 'LSEEW', 'EETW', 'MDW', 'LIW', 'BATTERY')
EVENT_TYPES = ('COLLECTION', 'TRANSPORTATION', 'RECEIVING', 'PROCESSING', 'RECOVERY', 'CERTIFICATION')
FRACTIONS = ('FERROUS', 'ALUMINIUM', 'COPPER', 'PLASTICS', 'GLASS', 'PCB_PRECIOUS_METAL_CONC',
             'BLACK_MASS', 'CRT_LEADED_GLASS', 'RESIDUE', 'HAZARDOUS_RESIDUE')
FINDING_TYPES = ('QUANTITY_MISMATCH', 'MASS_BALANCE', 'TIMESTAMP_INCONSISTENCY', 'MISSING_EVENT',
                 'OVERDUE_STAGE', 'INVALID_LINEAGE', 'CAPACITY_VIOLATION', 'UNAUTHORIZED_MATERIAL',
                 'EXPIRED_AUTHORIZATION', 'SUSPENDED_STAKEHOLDER', 'DUPLICATE_CERTIFICATE_CLAIM',
                 'DUPLICATE_CERTIFICATE_NUMBER', 'CERTIFICATE_OVERCLAIM', 'INVALID_CERTIFICATE',
                 'MISSING_EVIDENCE', 'EVIDENCE_HASH_MISMATCH', 'EVIDENCE_VALUE_MISMATCH',
                 'DUPLICATE_EVIDENCE', 'UNIT_INCONSISTENCY', 'INCOMPLETE_RECORD', 'VEHICLE_CONFLICT')
OUTCOMES = ('DATA_ENTRY_ERROR', 'TARE_WEIGHT_ERROR', 'WEIGHBRIDGE_CALIBRATION', 'PARTIAL_UNLOADING',
            'PROCESS_LOSS_EXPLAINED', 'EVIDENCE_SUBMITTED_LATE', 'LATE_REGISTRATION',
            'MATERIAL_DIVERSION_SUSPECTED', 'DOCUMENT_TAMPERING_SUSPECTED', 'REFERRED_TO_REGULATOR',
            'NO_ISSUE', 'INCONCLUSIVE')
REC_TYPES = ('REQUEST_EVIDENCE', 'RECHECK_QUANTITY', 'INVESTIGATE_DISCREPANCY', 'INVESTIGATE_CLAIM',
             'REVIEW_CAPACITY', 'REALLOCATE_FACILITY', 'PRIORITIZE_BATCH', 'CORRECTIVE_ACTION',
             'MONITOR_STAKEHOLDER', 'VERIFY_TIMESTAMPS')


def E(*v):
    return ('ENUM', v)


# column: (name, type, flags)   flags: PK, NN, UQ, AI
# table: (name, columns, foreign_keys[(col, ref_table, ref_col)], checks[sql], uniques[(cols)])
SCHEMA = [
    ('ORGANIZATION', [
        ('organization_id', 'INT', 'PK AI'),
        ('org_name', 'VARCHAR(150)', 'NN'),
        ('org_type', E('COLLECTION_AGENCY', 'TRANSPORTER', 'RECYCLER', 'PRODUCER', 'AUDIT_FIRM'), 'NN'),
        ('registration_number', 'VARCHAR(50)', 'NN UQ'),
        ('gstin', 'CHAR(15)', 'UQ'),
        ('contact_email', 'VARCHAR(120)', 'NN'),
        ('contact_phone', 'VARCHAR(20)', ''),
        ('address_line', 'VARCHAR(255)', 'NN'),
        ('city', 'VARCHAR(60)', 'NN'),
        ('state', 'VARCHAR(60)', 'NN'),
        ('pincode', 'CHAR(6)', 'NN'),
        ('status', E('ACTIVE', 'SUSPENDED', 'INACTIVE'), 'NN'),
        ('registered_on', 'DATE', 'NN'),
    ], [], [], []),

    ('USER', [
        ('user_id', 'INT', 'PK AI'),
        ('organization_id', 'INT', ''),
        ('full_name', 'VARCHAR(120)', 'NN'),
        ('email', 'VARCHAR(120)', 'NN UQ'),
        ('phone', 'VARCHAR(20)', ''),
        ('role', E('ADMIN', 'COLLECTION_AGENCY', 'TRANSPORTER', 'RECYCLER', 'AUDITOR'), 'NN'),
        ('password_hash', 'VARCHAR(255)', 'NN'),
        ('is_active', 'BOOLEAN', 'NN'),
        ('created_at', 'DATETIME', 'NN'),
        ('last_login_at', 'DATETIME', ''),
    ], [('organization_id', 'ORGANIZATION', 'organization_id')], [], []),

    ('FACILITY', [
        ('facility_id', 'INT', 'PK AI'),
        ('organization_id', 'INT', 'NN'),
        ('facility_name', 'VARCHAR(150)', 'NN'),
        ('facility_type', E('COLLECTION_CENTRE', 'STORAGE', 'DISMANTLING', 'RECYCLING'), 'NN'),
        ('authorized_material_category', E(*MATERIAL_CATS), 'NN'),
        ('capacity_kg_per_month', 'DECIMAL(12,2)', 'NN'),
        ('authorization_number', 'VARCHAR(50)', 'NN UQ'),
        ('authorization_valid_until', 'DATE', 'NN'),
        ('address_line', 'VARCHAR(255)', 'NN'),
        ('city', 'VARCHAR(60)', 'NN'),
        ('state', 'VARCHAR(60)', 'NN'),
        ('pincode', 'CHAR(6)', 'NN'),
        ('latitude', 'DECIMAL(9,6)', ''),
        ('longitude', 'DECIMAL(9,6)', ''),
        ('status', E('ACTIVE', 'SUSPENDED', 'DECOMMISSIONED'), 'NN'),
        ('created_at', 'DATETIME', 'NN'),
    ], [('organization_id', 'ORGANIZATION', 'organization_id')],
        ['capacity_kg_per_month > 0'], []),

    ('BATCH', [
        ('batch_id', 'VARCHAR(20)', 'PK'),
        ('material_category', E(*MATERIAL_CATS), 'NN'),
        ('description', 'VARCHAR(255)', ''),
        ('source_organization_id', 'INT', 'NN'),
        ('initial_quantity', 'DECIMAL(12,3)', 'NN'),
        ('unit', E('KG', 'UNITS'), 'NN'),
        ('status', E('CREATED', 'COLLECTED', 'IN_TRANSIT', 'RECEIVED', 'PROCESSING', 'PROCESSED',
                     'CERTIFIED', 'ON_HOLD', 'UNDER_INVESTIGATION', 'SPLIT', 'MERGED', 'REJECTED',
                     'CLOSED'), 'NN'),
        ('expected_processing_days', 'INT', 'NN'),
        ('created_by', 'INT', 'NN'),
        ('created_at', 'DATETIME', 'NN'),
    ], [('source_organization_id', 'ORGANIZATION', 'organization_id'), ('created_by', 'USER', 'user_id')],
        ['initial_quantity > 0', 'expected_processing_days > 0'], []),

    ('LIFECYCLE_EVENT', [
        ('event_id', 'INT', 'PK AI'),
        ('batch_id', 'VARCHAR(20)', 'NN'),
        ('organization_id', 'INT', 'NN'),
        ('facility_id', 'INT', ''),
        ('event_type', E(*EVENT_TYPES), 'NN'),
        ('quantity', 'DECIMAL(12,3)', 'NN'),
        ('unit', E('KG', 'UNITS'), 'NN'),
        ('output_fraction', E(*FRACTIONS), ''),
        ('event_timestamp', 'DATETIME', 'NN'),
        ('location', 'VARCHAR(150)', ''),
        ('vehicle_number', 'VARCHAR(15)', ''),
        ('recorded_by', 'INT', 'NN'),
        ('recorded_at', 'DATETIME', 'NN'),
        ('remarks', 'VARCHAR(500)', ''),
    ], [('batch_id', 'BATCH', 'batch_id'), ('organization_id', 'ORGANIZATION', 'organization_id'),
        ('facility_id', 'FACILITY', 'facility_id'), ('recorded_by', 'USER', 'user_id')],
        ['quantity >= 0'], []),

    ('BATCH_RELATIONSHIP', [
        ('relationship_id', 'INT', 'PK AI'),
        ('parent_batch_id', 'VARCHAR(20)', 'NN'),
        ('child_batch_id', 'VARCHAR(20)', 'NN'),
        ('relationship_type', E('SPLIT', 'MERGE'), 'NN'),
        ('transferred_quantity', 'DECIMAL(12,3)', 'NN'),
        ('relationship_date', 'DATETIME', 'NN'),
        ('recorded_by', 'INT', 'NN'),
        ('remarks', 'VARCHAR(500)', ''),
    ], [('parent_batch_id', 'BATCH', 'batch_id'), ('child_batch_id', 'BATCH', 'batch_id'),
        ('recorded_by', 'USER', 'user_id')],
        ['parent_batch_id <> child_batch_id', 'transferred_quantity > 0'],
        [('parent_batch_id', 'child_batch_id', 'relationship_type')]),

    ('EVIDENCE', [
        ('evidence_id', 'INT', 'PK AI'),
        ('batch_id', 'VARCHAR(20)', 'NN'),
        ('event_id', 'INT', ''),
        ('document_type', E('COLLECTION_RECEIPT', 'TRANSPORT_MANIFEST', 'E_WAY_BILL', 'WEIGHBRIDGE_SLIP',
                            'RECEIVING_REPORT', 'PROCESSING_REPORT', 'EPR_CERTIFICATE', 'PHOTO', 'OTHER'), 'NN'),
        ('file_name', 'VARCHAR(255)', 'NN'),
        ('mime_type', 'VARCHAR(80)', 'NN'),
        ('file_size_bytes', 'INT', 'NN'),
        ('sha256_hash', 'CHAR(64)', 'NN'),
        ('mongo_document_id', 'CHAR(24)', 'NN UQ'),
        ('uploaded_by', 'INT', 'NN'),
        ('uploaded_at', 'DATETIME', 'NN'),
        ('ocr_status', E('NOT_APPLICABLE', 'PENDING', 'EXTRACTED', 'REVIEWED', 'FAILED'), 'NN'),
        ('integrity_status', E('NOT_CHECKED', 'MATCH', 'MISMATCH'), 'NN'),
        ('last_verified_at', 'DATETIME', ''),
    ], [('batch_id', 'BATCH', 'batch_id'), ('event_id', 'LIFECYCLE_EVENT', 'event_id'),
        ('uploaded_by', 'USER', 'user_id')],
        ['file_size_bytes > 0'], []),

    ('EPR_CERTIFICATE', [
        ('certificate_id', 'INT', 'PK AI'),
        ('certificate_number', 'VARCHAR(40)', 'NN'),
        ('issuing_organization_id', 'INT', 'NN'),
        ('producer_organization_id', 'INT', ''),
        ('material_category', E(*MATERIAL_CATS), 'NN'),
        ('certified_quantity', 'DECIMAL(12,3)', 'NN'),
        ('issue_date', 'DATE', 'NN'),
        ('expiry_date', 'DATE', 'NN'),
        ('status', E('ACTIVE', 'EXPIRED', 'REVOKED', 'FULLY_CLAIMED'), 'NN'),
    ], [('issuing_organization_id', 'ORGANIZATION', 'organization_id'),
        ('producer_organization_id', 'ORGANIZATION', 'organization_id')],
        ['certified_quantity > 0', 'expiry_date >= issue_date'],
        [('certificate_number', 'issuing_organization_id')]),

    ('CERTIFICATE_CLAIM', [
        ('claim_id', 'INT', 'PK AI'),
        ('certificate_id', 'INT', 'NN'),
        ('batch_id', 'VARCHAR(20)', 'NN'),
        ('claimed_by_organization_id', 'INT', 'NN'),
        ('claimed_quantity', 'DECIMAL(12,3)', 'NN'),
        ('claim_date', 'DATETIME', 'NN'),
        ('claim_status', E('PENDING', 'ACCEPTED', 'FLAGGED', 'REJECTED'), 'NN'),
        ('remarks', 'VARCHAR(500)', ''),
    ], [('certificate_id', 'EPR_CERTIFICATE', 'certificate_id'), ('batch_id', 'BATCH', 'batch_id'),
        ('claimed_by_organization_id', 'ORGANIZATION', 'organization_id')],
        ['claimed_quantity > 0'], []),

    ('RECONCILIATION_FINDING', [
        ('finding_id', 'INT', 'PK AI'),
        ('batch_id', 'VARCHAR(20)', 'NN'),
        ('event_id', 'INT', ''),
        ('evidence_id', 'INT', ''),
        ('claim_id', 'INT', ''),
        ('facility_id', 'INT', ''),
        ('finding_type', E(*FINDING_TYPES), 'NN'),
        ('severity', E('LOW', 'MEDIUM', 'HIGH', 'CRITICAL'), 'NN'),
        ('expected_value', 'DECIMAL(12,3)', ''),
        ('recorded_value', 'DECIMAL(12,3)', ''),
        ('difference_value', 'DECIMAL(12,3)', ''),
        ('description', 'VARCHAR(500)', 'NN'),
        ('detected_by', E('SYSTEM', 'USER'), 'NN'),
        ('detected_by_user_id', 'INT', ''),
        ('detected_at', 'DATETIME', 'NN'),
        ('status', E('OPEN', 'UNDER_INVESTIGATION', 'RESOLVED', 'DISMISSED', 'ESCALATED'), 'NN'),
    ], [('batch_id', 'BATCH', 'batch_id'), ('event_id', 'LIFECYCLE_EVENT', 'event_id'),
        ('evidence_id', 'EVIDENCE', 'evidence_id'), ('claim_id', 'CERTIFICATE_CLAIM', 'claim_id'),
        ('facility_id', 'FACILITY', 'facility_id'), ('detected_by_user_id', 'USER', 'user_id')],
        [], []),

    ('INVESTIGATION', [
        ('investigation_id', 'INT', 'PK AI'),
        ('finding_id', 'INT', 'NN'),
        ('assigned_to', 'INT', 'NN'),
        ('assigned_by', 'INT', ''),
        ('status', E('ASSIGNED', 'IN_PROGRESS', 'AWAITING_EVIDENCE', 'REASSIGNED', 'CLOSED'), 'NN'),
        ('opened_at', 'DATETIME', 'NN'),
        ('closed_at', 'DATETIME', ''),
        ('outcome', E(*OUTCOMES), ''),
        ('root_cause_stage', E(*EVENT_TYPES), ''),
        ('notes', 'VARCHAR(1000)', ''),
    ], [('finding_id', 'RECONCILIATION_FINDING', 'finding_id'), ('assigned_to', 'USER', 'user_id'),
        ('assigned_by', 'USER', 'user_id')],
        ['closed_at IS NULL OR closed_at >= opened_at'], []),

    ('RISK_ASSESSMENT', [
        ('assessment_id', 'INT', 'PK AI'),
        ('batch_id', 'VARCHAR(20)', 'NN'),
        ('risk_score', 'DECIMAL(5,4)', 'NN'),
        ('delay_probability', 'DECIMAL(5,4)', 'NN'),
        ('predicted_delay_days', 'INT', ''),
        ('contributing_factors', 'JSON', 'NN'),
        ('model_version', 'VARCHAR(20)', 'NN'),
        ('assessed_at', 'DATETIME', 'NN'),
    ], [('batch_id', 'BATCH', 'batch_id')],
        ['risk_score BETWEEN 0 AND 1', 'delay_probability BETWEEN 0 AND 1'], []),

    ('RECOMMENDATION', [
        ('recommendation_id', 'INT', 'PK AI'),
        ('batch_id', 'VARCHAR(20)', 'NN'),
        ('finding_id', 'INT', ''),
        ('recommendation_type', E(*REC_TYPES), 'NN'),
        ('priority', E('LOW', 'MEDIUM', 'HIGH', 'URGENT'), 'NN'),
        ('description', 'VARCHAR(500)', 'NN'),
        ('suggested_facility_id', 'INT', ''),
        ('source', E('SYSTEM', 'USER'), 'NN'),
        ('created_by', 'INT', ''),
        ('created_at', 'DATETIME', 'NN'),
        ('status', E('PENDING', 'ACCEPTED', 'REJECTED', 'IMPLEMENTED', 'EXPIRED'), 'NN'),
        ('actioned_by', 'INT', ''),
        ('actioned_at', 'DATETIME', ''),
    ], [('batch_id', 'BATCH', 'batch_id'), ('finding_id', 'RECONCILIATION_FINDING', 'finding_id'),
        ('suggested_facility_id', 'FACILITY', 'facility_id'), ('created_by', 'USER', 'user_id'),
        ('actioned_by', 'USER', 'user_id')],
        [], []),

    ('AUDIT_LOG', [
        ('log_id', 'BIGINT', 'PK AI'),
        ('user_id', 'INT', ''),
        ('action', 'VARCHAR(50)', 'NN'),
        ('entity_type', 'VARCHAR(40)', 'NN'),
        ('entity_id', 'VARCHAR(40)', ''),
        ('old_value', 'JSON', ''),
        ('new_value', 'JSON', ''),
        ('ip_address', 'VARCHAR(45)', ''),
        ('logged_at', 'DATETIME', 'NN'),
    ], [('user_id', 'USER', 'user_id')], [], []),
]

VIEW_SQL = """CREATE {replace}VIEW v_risk_assessment AS
SELECT ra.*,
       CASE WHEN ra.risk_score >= 0.85 THEN 'CRITICAL'
            WHEN ra.risk_score >= 0.65 THEN 'HIGH'
            WHEN ra.risk_score >= 0.35 THEN 'MEDIUM'
            ELSE 'LOW' END AS risk_category
FROM RISK_ASSESSMENT ra;"""


def _flags(f):
    return set(f.split())


def mysql_ddl():
    out = ['-- E-WasteTrace relational schema (MySQL 8.0.16+; CHECK constraints are enforced)',
           'SET NAMES utf8mb4;', 'DROP DATABASE IF EXISTS ewastetrace;',
           'CREATE DATABASE ewastetrace CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;',
           'USE ewastetrace;', '']
    for name, cols, fks, checks, uniques in SCHEMA:
        lines = []
        for c, t, f in cols:
            fl = _flags(f)
            ty = "ENUM(%s)" % ','.join("'%s'" % v for v in t[1]) if isinstance(t, tuple) else t
            s = f'  `{c}` {ty}'
            if 'NN' in fl or 'PK' in fl:
                s += ' NOT NULL'
            if 'AI' in fl:
                s += ' AUTO_INCREMENT'
            lines.append(s)
        pk = [c for c, t, f in cols if 'PK' in _flags(f)]
        lines.append(f'  PRIMARY KEY (`{pk[0]}`)')
        for c, t, f in cols:
            if 'UQ' in _flags(f):
                lines.append(f'  UNIQUE KEY `uq_{name.lower()}_{c}` (`{c}`)')
        for i, u in enumerate(uniques):
            lines.append(f'  UNIQUE KEY `uq_{name.lower()}_{i+1}` (' + ','.join(f'`{x}`' for x in u) + ')')
        for c, rt, rc in fks:
            lines.append(f'  CONSTRAINT `fk_{name.lower()}_{c}` FOREIGN KEY (`{c}`) REFERENCES `{rt}` (`{rc}`)')
        for i, ck in enumerate(checks):
            lines.append(f'  CONSTRAINT `chk_{name.lower()}_{i+1}` CHECK ({ck})')
        out.append(f'CREATE TABLE `{name}` (\n' + ',\n'.join(lines) + '\n) ENGINE=InnoDB;\n')
    out.append(VIEW_SQL.format(replace='OR REPLACE '))
    return '\n'.join(out) + '\n'


def sqlite_ddl():
    out = []
    for name, cols, fks, checks, uniques in SCHEMA:
        lines = []
        for c, t, f in cols:
            fl = _flags(f)
            if isinstance(t, tuple):
                ty = 'TEXT CHECK (%s IS NULL OR %s IN (%s))' % (c, c, ','.join("'%s'" % v for v in t[1]))
            elif t.startswith(('INT', 'BIGINT', 'BOOLEAN')):
                ty = 'INTEGER'
            elif t.startswith('DECIMAL'):
                ty = 'NUMERIC'
            elif t == 'JSON':
                ty = f'TEXT CHECK ({c} IS NULL OR json_valid({c}))'
            else:
                ty = 'TEXT'
            s = f'"{c}" {ty}'
            if 'PK' in fl:
                s += ' PRIMARY KEY'
            if 'NN' in fl:
                s += ' NOT NULL'
            if 'UQ' in fl:
                s += ' UNIQUE'
            lines.append(s)
        for u in uniques:
            lines.append('UNIQUE (' + ','.join(u) + ')')
        for c, rt, rc in fks:
            lines.append(f'FOREIGN KEY ("{c}") REFERENCES "{rt}" ("{rc}")')
        for ck in checks:
            lines.append(f'CHECK ({ck})')
        out.append(f'CREATE TABLE "{name}" (' + ', '.join(lines) + ');')
    out.append(VIEW_SQL.format(replace=''))
    return '\n'.join(out)
