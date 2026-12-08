"""PREDICT module: Random Forest models for batch risk and processing delay.

* Risk model   - will this batch end up with a material discrepancy finding (quantity, mass balance,
                 evidence tampering, lineage, vehicle conflict)? Features are point-in-time: only what was
                 known when the batch was received (stakeholder history, material, quantity, transit time,
                 documents uploaded so far, facility load). No outcome information leaks into training.
* Delay model  - will the batch exceed its expected processing duration? Uses facility history,
                 backlog, material, quantity and transit time.

The score written to RISK_ASSESSMENT is a hybrid: the model probability, floored by any open finding
the rules engine has already confirmed (a CRITICAL finding cannot be "low risk" just because the
stakeholders have a good history). Both parts are stored in contributing_factors.
"""
import datetime as dt
import math
from collections import defaultdict

import joblib
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.metrics import accuracy_score, confusion_matrix, f1_score, precision_score, recall_score, roc_auc_score
from sklearn.model_selection import StratifiedKFold, cross_val_predict

from .. import config
from ..audit import now, log

RISK_TYPES = ('QUANTITY_MISMATCH', 'MASS_BALANCE', 'EVIDENCE_HASH_MISMATCH', 'EVIDENCE_VALUE_MISMATCH',
              'DUPLICATE_EVIDENCE', 'VEHICLE_CONFLICT', 'INVALID_LINEAGE')
TRANSPORTERS = (5, 6, 7, 8)       # one-hot stakeholder identity, so the forest can learn who has a poor record
RECYCLER_FACS = (4, 5, 6, 7, 8, 9)
RISK_FEATURES = ['qty_log', 'is_itew', 'is_ceew', 'is_battery', 'transit_hours', 'handover_hours',
                 'transporter_issue_rate', 'facility_issue_rate', 'source_missing_doc_rate', 'docs_at_receipt',
                 'facility_load_ratio'] + [f'transporter_{t}' for t in TRANSPORTERS] + [f'facility_{f}' for f in RECYCLER_FACS]
DELAY_FEATURES = ['qty_log', 'is_itew', 'is_ceew', 'is_battery', 'transit_hours', 'expected_days',
                  'facility_delay_rate', 'facility_backlog', 'facility_load_ratio'] + [f'facility_{f}' for f in RECYCLER_FACS]
FLOOR = {'CRITICAL': 0.9, 'HIGH': 0.7, 'MEDIUM': 0.45, 'LOW': 0.2}
LABELS = {
    'qty_log': 'Batch size (log kg)', 'is_itew': 'IT & telecom material', 'is_ceew': 'Consumer electronics material',
    'is_battery': 'Battery material', 'transit_hours': 'Transit time (h)', 'handover_hours': 'Collection to dispatch (h)',
    'transporter_issue_rate': 'Transporter discrepancy history', 'facility_issue_rate': 'Facility discrepancy history',
    'source_missing_doc_rate': 'Collector missing-document history', 'docs_at_receipt': 'Documents at receipt',
    'facility_load_ratio': 'Facility load vs capacity', 'expected_days': 'Expected processing days',
    'facility_delay_rate': 'Facility delay history', 'facility_backlog': 'Facility backlog (batches)',
}


def _rate(bad, n):
    return (bad + 0.5) / (n + 5)  # Laplace-smoothed so new stakeholders are not 0 or 1


class FeatureBuilder:
    def __init__(self, db):
        self.batches = {b['batch_id']: b for b in db.all('SELECT * FROM BATCH')}
        self.events = defaultdict(list)
        for e in db.all('SELECT * FROM LIFECYCLE_EVENT ORDER BY event_timestamp, event_id'):
            self.events[e['batch_id']].append(e)
        self.findings = defaultdict(list)
        for f in db.all('SELECT batch_id, finding_type, severity, status, detected_at FROM RECONCILIATION_FINDING'):
            self.findings[f['batch_id']].append(f)
        self.evidence = defaultdict(list)
        for x in db.all('SELECT batch_id, uploaded_at FROM EVIDENCE'):
            self.evidence[x['batch_id']].append(x['uploaded_at'])
        facs = db.all('SELECT facility_id, facility_name, capacity_kg_per_month FROM FACILITY')
        self.cap = {f['facility_id']: f['capacity_kg_per_month'] for f in facs}
        self.names = {f'facility_{f["facility_id"]}': f'Facility: {f["facility_name"]}' for f in facs}
        self.names.update({f'transporter_{o["organization_id"]}': f'Transporter: {o["org_name"]}'
                           for o in db.all("SELECT organization_id, org_name FROM ORGANIZATION WHERE org_type = 'TRANSPORTER'")})
        self.info = {}
        for bid, b in self.batches.items():
            evs = self.events[bid]
            first = lambda t: next((e for e in evs if e['event_type'] == t), None)
            col, tr, rec = first('COLLECTION'), first('TRANSPORTATION'), first('RECEIVING')
            proc = first('PROCESSING')
            done = next((e for e in reversed(evs) if e['event_type'] in ('CERTIFICATION', 'RECOVERY')), None)
            self.info[bid] = dict(col=col, tr=tr, rec=rec, proc=proc, done=done,
                                  transporter=tr['organization_id'] if tr else None,
                                  facility=rec['facility_id'] if rec else None)
        self.group = defaultdict(list)
        for bid, i in self.info.items():
            self.group[('transporter', i['transporter'])].append(bid)
            self.group[('facility', i['facility'])].append(bid)
            self.group[('source', self.batches[bid]['source_organization_id'])].append(bid)
        self.receipts = sorted((e for evs in self.events.values() for e in evs if e['event_type'] == 'RECEIVING'
                                and e['facility_id'] and e['unit'] == 'KG'), key=lambda e: e['event_timestamp'])

    def _bad(self, bid, t, types):
        return any(f['detected_at'] < t and f['finding_type'] in types and f['status'] != 'DISMISSED' for f in self.findings[bid])

    def history(self, key, value, t, types):
        if value is None:
            return _rate(0, 0)
        prior = [bid for bid in self.group[(key, value)] if self.batches[bid]['created_at'] < t]
        return _rate(sum(self._bad(bid, t, types) for bid in prior), len(prior))

    def delay_outcome(self, bid, t=None):
        """1 delayed, 0 on time, None unknown at time t."""
        t = t or now()
        i, b = self.info[bid], self.batches[bid]
        if not i['col']:
            return None
        limit = i['col']['event_timestamp'] + dt.timedelta(days=b['expected_processing_days'])
        if i['done'] and i['done']['event_timestamp'] <= t:
            return int(i['done']['event_timestamp'] > limit)
        return 1 if t > limit else None

    def features(self, bid, t=None):
        b, i = self.batches[bid], self.info[bid]
        t = t or (i['rec']['event_timestamp'] + dt.timedelta(hours=2) if i['rec'] else now())
        cat = b['material_category']
        ts = lambda e: e['event_timestamp'] if e else None
        transit = (ts(i['rec']) - ts(i['tr'])).total_seconds() / 3600 if i['rec'] and i['tr'] else 0.0
        handover = (ts(i['tr']) - ts(i['col'])).total_seconds() / 3600 if i['tr'] and i['col'] else 0.0
        fac = i['facility']
        load = 0.0
        if fac and i['rec']:
            m = i['rec']['event_timestamp'].strftime('%Y-%m')
            load = sum(e['quantity'] for e in self.receipts if e['facility_id'] == fac and e['event_timestamp'].strftime('%Y-%m') == m
                       and e['event_timestamp'] <= i['rec']['event_timestamp']) / self.cap[fac]
        prior_fac = [x for x in self.group[('facility', fac)] if fac and self.batches[x]['created_at'] < t]
        delays = [self.delay_outcome(x, t) for x in prior_fac]
        delays = [d for d in delays if d is not None]
        backlog = sum(1 for x in prior_fac if self.info[x]['rec'] and self.info[x]['rec']['event_timestamp'] <= t
                      and (self.info[x]['proc'] is None or self.info[x]['proc']['event_timestamp'] > t))
        return {
            'qty_log': math.log1p(b['initial_quantity']) if b['unit'] == 'KG' else math.log1p(b['initial_quantity'] * 0.15),
            'is_itew': int(cat == 'ITEW'), 'is_ceew': int(cat == 'CEEW'), 'is_battery': int(cat == 'BATTERY'),
            'transit_hours': round(transit, 2), 'handover_hours': round(handover, 2),
            'transporter_issue_rate': round(self.history('transporter', i['transporter'], t, ('QUANTITY_MISMATCH',)), 4),
            'facility_issue_rate': round(self.history('facility', fac, t, ('QUANTITY_MISMATCH', 'MASS_BALANCE')), 4),
            'source_missing_doc_rate': round(self.history_src(b['source_organization_id'], t), 4),
            'docs_at_receipt': sum(1 for u in self.evidence[bid] if u <= t),
            'facility_load_ratio': round(load, 4), 'expected_days': b['expected_processing_days'],
            'facility_delay_rate': round(_rate(sum(delays), len(delays)), 4), 'facility_backlog': backlog,
            **{f'transporter_{x}': int(i['transporter'] == x) for x in TRANSPORTERS},
            **{f'facility_{x}': int(fac == x) for x in RECYCLER_FACS},
        }

    def history_src(self, org, t):
        prior = [x for x in self.group[('source', org)] if self.batches[x]['created_at'] < t]
        return _rate(sum(self._bad(x, t, ('MISSING_EVIDENCE',)) for x in prior), len(prior))

    def risk_label(self, bid):
        return int(any(f['finding_type'] in RISK_TYPES and f['status'] != 'DISMISSED' for f in self.findings[bid]))


def _fit(X, y, names, labels):
    X, y = np.array(X, dtype=float), np.array(y)
    params = dict(n_estimators=300, max_depth=5, min_samples_leaf=3, class_weight='balanced_subsample', random_state=42, n_jobs=1)
    folds = max(2, min(5, int(np.bincount(y).min())))
    # out-of-fold probabilities: every row is predicted by a model that never saw it
    p = cross_val_predict(RandomForestClassifier(**params), X, y, cv=StratifiedKFold(folds, shuffle=True, random_state=42),
                          method='predict_proba')[:, 1]
    yte = y
    pred = (p >= 0.5).astype(int)
    metrics = {'rows': int(len(y)), 'validation': f'{folds}-fold stratified cross-validation', 'positive_rate': round(float(y.mean()), 3),
               'accuracy': round(accuracy_score(yte, pred), 3), 'precision': round(precision_score(yte, pred, zero_division=0), 3),
               'recall': round(recall_score(yte, pred, zero_division=0), 3), 'f1': round(f1_score(yte, pred, zero_division=0), 3),
               'roc_auc': round(roc_auc_score(yte, p), 3) if len(set(yte)) > 1 else None,
               'confusion_matrix': confusion_matrix(yte, pred, labels=[0, 1]).tolist()}
    final = RandomForestClassifier(**params).fit(X, y)  # refit on all rows for scoring
    imp = sorted(zip(names, final.feature_importances_), key=lambda kv: -kv[1])
    metrics['feature_importance'] = [{'feature': k, 'label': LABELS.get(k) or labels.get(k, k), 'importance': round(float(v), 4)} for k, v in imp]
    return final, metrics, X.mean(axis=0).tolist(), (X.std(axis=0) + 1e-9).tolist()


def train(db, user_id=None, ip=None):
    fb = FeatureBuilder(db)
    rX, ry, dX, dy = [], [], [], []
    for bid, i in fb.info.items():
        if not i['rec']:
            continue
        f = fb.features(bid)
        rX.append([f[k] for k in RISK_FEATURES])
        ry.append(fb.risk_label(bid))
        out = fb.delay_outcome(bid)
        if out is not None:
            dX.append([f[k] for k in DELAY_FEATURES])
            dy.append(out)
    if len(set(ry)) < 2 or len(set(dy)) < 2:
        raise ValueError('Not enough labelled history to train (need both classes).')
    rm, rmet, rmean, rstd = _fit(rX, ry, RISK_FEATURES, fb.names)
    dm, dmet, dmean, dstd = _fit(dX, dy, DELAY_FEATURES, fb.names)
    version = 'rf-v2-' + now().strftime('%Y%m%d%H%M')
    bundle = {'version': version, 'trained_at': now().isoformat(), 'risk': rm, 'delay': dm,
              'risk_stats': (rmean, rstd), 'delay_stats': (dmean, dstd), 'risk_metrics': rmet, 'delay_metrics': dmet}
    config.MODEL_DIR.mkdir(parents=True, exist_ok=True)
    joblib.dump(bundle, config.MODEL_DIR / 'models.joblib')
    log(db, user_id, 'TRAIN_MODEL', 'ML_MODEL', version, None,
        {'risk_auc': rmet['roc_auc'], 'delay_auc': dmet['roc_auc'], 'rows': len(ry)}, ip)
    return summary(bundle)


def summary(bundle):
    return {'version': bundle['version'], 'trained_at': bundle['trained_at'],
            'risk': bundle['risk_metrics'], 'delay': bundle['delay_metrics']}


def load():
    p = config.MODEL_DIR / 'models.joblib'
    return joblib.load(p) if p.exists() else None


def _top(names, x, model, stats, labels, k=3):
    mean, std = stats
    imp = model.feature_importances_  # computed once (it is a property that walks every tree)
    out = []
    for j, n in enumerate(names):
        z = (x[j] - mean[j]) / std[j]
        out.append((n, imp[j] * z, x[j]))
    out.sort(key=lambda t: -t[1])
    tot = sum(max(c, 0) for _, c, _ in out[:k]) or 1
    return [{'factor': n, 'label': LABELS.get(n) or labels.get(n, n), 'value': round(v, 4), 'weight': round(max(c, 0) / tot, 3)}
            for n, c, v in out[:k] if c > 0]


def score(db, batch_ids=None, user_id=None, ip=None):
    bundle = load()
    if bundle is None:
        train(db, user_id, ip)
        bundle = load()
    fb = FeatureBuilder(db)
    targets = batch_ids or [bid for bid, b in fb.batches.items() if fb.events[bid] and
                            b['status'] not in ('CERTIFIED', 'REJECTED', 'CLOSED', 'SPLIT', 'MERGED')]
    open_f = defaultdict(list)
    for bid, fs in fb.findings.items():
        open_f[bid] = [f for f in fs if f['status'] in ('OPEN', 'UNDER_INVESTIGATION', 'ESCALATED')]
    t_now = now()
    results = []
    for bid in targets:
        if bid not in fb.batches or not fb.events[bid]:
            continue
        b = fb.batches[bid]
        f = fb.features(bid, t_now if not fb.info[bid]['rec'] else None)
        xr = [f[k] for k in RISK_FEATURES]
        xd = [f[k] for k in DELAY_FEATURES]
        p_model = float(bundle['risk'].predict_proba([xr])[0, 1])
        floor = max((FLOOR[x['severity']] for x in open_f[bid]), default=0.0)
        risk = max(p_model, floor)
        completed = fb.info[bid]['done'] is not None and fb.info[bid]['done']['event_type'] == 'CERTIFICATION'
        f_now = fb.features(bid, t_now)
        p_delay = 0.02 if completed else float(bundle['delay'].predict_proba([[f_now[k] for k in DELAY_FEATURES]])[0, 1])
        if not completed and fb.info[bid]['col']:
            elapsed = (t_now - fb.info[bid]['col']['event_timestamp']).days
            if elapsed > b['expected_processing_days']:
                p_delay = max(p_delay, 0.95)  # already late
        top = _top(RISK_FEATURES, xr, bundle['risk'], bundle['risk_stats'], fb.names)
        if floor > p_model:
            worst = max(open_f[bid], key=lambda x: FLOOR[x['severity']])
            top.insert(0, {'factor': 'open_finding', 'label': f"Open {worst['severity']} finding: {worst['finding_type']}",
                           'value': floor, 'weight': 1.0})
        cf = {'model_probability': round(p_model, 4), 'rule_floor': floor, 'top_factors': top,
              'delay_top_factors': _top(DELAY_FEATURES, xd, bundle['delay'], bundle['delay_stats'], fb.names), 'feature_snapshot': f}
        pdd = int(round(p_delay * b['expected_processing_days'] * 0.5)) if (p_delay >= 0.5 and not completed) else (None if completed else 0)
        row = dict(batch_id=bid, risk_score=round(risk, 4), delay_probability=round(p_delay, 4), predicted_delay_days=pdd,
                   contributing_factors=cf, model_version=bundle['version'], assessed_at=t_now)
        row['assessment_id'] = db.insert('RISK_ASSESSMENT', row)
        if risk >= 0.65 and not completed and not db.one(
                "SELECT 1 AS x FROM RECOMMENDATION WHERE batch_id = %s AND recommendation_type = 'PRIORITIZE_BATCH' "
                "AND status IN ('PENDING','ACCEPTED')", (bid,)):
            db.insert('RECOMMENDATION', dict(batch_id=bid, finding_id=None, recommendation_type='PRIORITIZE_BATCH',
                                             priority='URGENT' if risk >= 0.85 else 'HIGH',
                                             description=f'Risk score {risk:.2f}: prioritise auditor review of {bid}.',
                                             suggested_facility_id=None, source='SYSTEM', created_by=None, created_at=t_now,
                                             status='PENDING', actioned_by=None, actioned_at=None))
        results.append(row)
    log(db, user_id, 'RUN_RISK_MODEL', 'RISK_ASSESSMENT', None, None, {'scored': len(results), 'model_version': bundle['version']}, ip)
    return results
