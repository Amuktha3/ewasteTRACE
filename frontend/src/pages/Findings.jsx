import React, { useState } from 'react';
import { api } from '../api.js';
import { isStaff, useAuth } from '../context.js';
import { Badge, Card, Field, KV, Loader, Modal, Pager, Table, useLoad, useToast } from '../components/ui.jsx';
import { fmtDateTime, fmtNum, pretty } from '../format.js';

const TYPES = ['QUANTITY_MISMATCH', 'MASS_BALANCE', 'TIMESTAMP_INCONSISTENCY', 'MISSING_EVENT', 'OVERDUE_STAGE', 'INVALID_LINEAGE', 'CAPACITY_VIOLATION',
  'UNAUTHORIZED_MATERIAL', 'EXPIRED_AUTHORIZATION', 'SUSPENDED_STAKEHOLDER', 'DUPLICATE_CERTIFICATE_CLAIM', 'DUPLICATE_CERTIFICATE_NUMBER',
  'CERTIFICATE_OVERCLAIM', 'INVALID_CERTIFICATE', 'MISSING_EVIDENCE', 'EVIDENCE_HASH_MISMATCH', 'EVIDENCE_VALUE_MISMATCH', 'DUPLICATE_EVIDENCE',
  'UNIT_INCONSISTENCY', 'INCOMPLETE_RECORD', 'VEHICLE_CONFLICT'];
const OUTCOMES = ['DATA_ENTRY_ERROR', 'TARE_WEIGHT_ERROR', 'WEIGHBRIDGE_CALIBRATION', 'PARTIAL_UNLOADING', 'PROCESS_LOSS_EXPLAINED', 'EVIDENCE_SUBMITTED_LATE',
  'LATE_REGISTRATION', 'MATERIAL_DIVERSION_SUSPECTED', 'DOCUMENT_TAMPERING_SUSPECTED', 'REFERRED_TO_REGULATOR', 'NO_ISSUE', 'INCONCLUSIVE'];
const STAGES = ['COLLECTION', 'TRANSPORTATION', 'RECEIVING', 'PROCESSING', 'RECOVERY', 'CERTIFICATION'];

export default function Findings() {
  const [f, setF] = useState({ status: 'ACTIVE', severity: '', finding_type: '', page: 1 });
  const [open, setOpen] = useState(null);
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  const st = useLoad(() => api(`/findings?${qs}&size=25`), [qs]);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value, page: 1 });
  return (
    <>
      <div className="page-head"><div><h1>Findings</h1><p>Discrepancies the verification engine detected. A finding means the records need checking — not proof of wrongdoing.</p></div></div>
      <Card>
        <div className="toolbar">
          <select value={f.status} onChange={set('status')} aria-label="Status">
            <option value="ACTIVE">Active (open, investigating, escalated)</option><option value="">All</option>
            {['OPEN', 'UNDER_INVESTIGATION', 'ESCALATED', 'RESOLVED', 'DISMISSED'].map((s) => <option key={s} value={s}>{pretty(s)}</option>)}</select>
          <select value={f.severity} onChange={set('severity')} aria-label="Severity"><option value="">Any severity</option>{['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((s) => <option key={s} value={s}>{pretty(s)}</option>)}</select>
          <select value={f.finding_type} onChange={set('finding_type')} aria-label="Type"><option value="">Any type</option>{TYPES.map((t) => <option key={t} value={t}>{pretty(t)}</option>)}</select>
        </div>
        <Loader state={st}>{(d) => (<>
          <Table rows={d.items} rowKey={(r) => r.finding_id} onRow={(r) => setOpen(r.finding_id)} empty="No findings match" columns={[
            { label: '#', key: 'finding_id', num: true }, { label: 'Batch', render: (r) => <a href={`#/batches/${r.batch_id}`} onClick={(e) => e.stopPropagation()}>{r.batch_id}</a> },
            { label: 'Type', render: (r) => <b>{pretty(r.finding_type)}</b> }, { label: 'Severity', render: (r) => <Badge value={r.severity} /> },
            { label: 'Description', render: (r) => <span className="muted">{r.description}</span> },
            { label: 'Detected', render: (r) => <>{fmtDateTime(r.detected_at)}<div className="sub">{pretty(r.detected_by)}</div></> },
            { label: 'Status', render: (r) => <Badge value={r.status} /> }, { label: 'Inv.', key: 'investigations', num: true }]} />
          <Pager page={d.page} size={d.size} total={d.total} onPage={(p) => setF({ ...f, page: p })} />
        </>)}</Loader>
      </Card>
      {open && <FindingModal id={open} onClose={() => { setOpen(null); st.reload(); }} />}
    </>
  );
}

export function FindingModal({ id, onClose }) {
  const { user, meta } = useAuth();
  const toast = useToast();
  const st = useLoad(() => api(`/findings/${id}`), [id]);
  const [assign, setAssign] = useState({ assigned_to: '', notes: '' });
  const [upd, setUpd] = useState({ status: 'IN_PROGRESS', outcome: '', root_cause_stage: '', notes: '' });
  const [err, setErr] = useState('');
  const staff = isStaff(user);

  const openInv = async () => {
    if (!assign.assigned_to) return setErr('Choose an auditor');
    try { await api('/investigations', { method: 'POST', body: { finding_id: id, assigned_to: Number(assign.assigned_to), notes: assign.notes || null } }); toast('Investigation assigned'); st.reload(); setErr(''); }
    catch (e) { setErr(e.message); }
  };
  const update = async (inv) => {
    if (upd.status === 'CLOSED' && !upd.outcome) return setErr('Choose an outcome to close the investigation');
    try {
      await api(`/investigations/${inv.investigation_id}`, { method: 'PUT', body: { status: upd.status, outcome: upd.status === 'CLOSED' ? upd.outcome : null,
        root_cause_stage: upd.root_cause_stage || null, notes: upd.notes || null } });
      toast(upd.status === 'CLOSED' ? 'Investigation closed' : 'Investigation updated'); st.reload(); setErr('');
    } catch (e) { setErr(e.message); }
  };

  return (
    <Modal wide title={`Finding #${id}`} onClose={onClose}>
      <Loader state={st}>{(f) => {
        const active = f.investigations.find((i) => ['ASSIGNED', 'IN_PROGRESS', 'AWAITING_EVIDENCE'].includes(i.status));
        const mine = active && (user.role === 'ADMIN' || active.assigned_to === user.user_id);
        return (
          <div className="grid g2">
            <div>
              <KV items={[['Type', <b key="t">{pretty(f.finding_type)}</b>], ['Severity', <Badge key="s" value={f.severity} />], ['Status', <Badge key="st" value={f.status} />],
                ['Batch', <a key="b" href={`#/batches/${f.batch_id}`} onClick={onClose}>{f.batch_id}</a>], ['Description', f.description],
                f.expected_value !== null && ['Expected → recorded', `${fmtNum(f.expected_value, 3)} → ${fmtNum(f.recorded_value, 3)} (${f.difference_value > 0 ? '+' : ''}${fmtNum(f.difference_value, 3)})`],
                ['Detected', `${fmtDateTime(f.detected_at)} by ${pretty(f.detected_by)}`],
                f.event_id && ['Event', `#${f.event_id}`], f.evidence_id && ['Evidence', `#${f.evidence_id}`], f.claim_id && ['Claim', `#${f.claim_id}`]]} />
              <h3 style={{ marginTop: 16 }}>Recommendations</h3>
              <Table rows={f.recommendations} rowKey={(r) => r.recommendation_id} empty="None" columns={[
                { label: 'Type', render: (r) => pretty(r.recommendation_type) }, { label: 'Description', key: 'description' }, { label: 'Status', render: (r) => <Badge value={r.status} /> }]} />
            </div>
            <div>
              <h3>Investigation history</h3>
              <Table rows={f.investigations} rowKey={(r) => r.investigation_id} empty="Not investigated yet" columns={[
                { label: 'Auditor', key: 'assigned_to_name' }, { label: 'Status', render: (r) => <Badge value={r.status} /> },
                { label: 'Outcome', render: (r) => (r.outcome ? pretty(r.outcome) : '—') }, { label: 'Opened', render: (r) => fmtDateTime(r.opened_at) },
                { label: 'Notes', render: (r) => <span className="sub">{r.notes || ''}{r.root_cause_stage ? ` · root cause at ${pretty(r.root_cause_stage)}` : ''}</span> }]} />
              {staff && !['RESOLVED', 'DISMISSED'].includes(f.status) && (
                <div className="card" style={{ marginTop: 14, boxShadow: 'none' }}>
                  <h3>{active ? 'Reassign' : 'Assign investigation'}</h3>
                  <div className="form-grid">
                    <Field label="Auditor"><select value={assign.assigned_to} onChange={(e) => setAssign({ ...assign, assigned_to: e.target.value })}>
                      <option value="">Choose…</option>{(meta?.auditors || []).map((a) => <option key={a.user_id} value={a.user_id}>{a.full_name}</option>)}</select></Field>
                    <Field label="Notes"><input value={assign.notes} maxLength={1000} onChange={(e) => setAssign({ ...assign, notes: e.target.value })} /></Field>
                  </div>
                  <button style={{ marginTop: 10 }} onClick={openInv}>{active ? 'Reassign' : 'Assign'}</button>
                </div>
              )}
              {active && mine && (
                <div className="card" style={{ marginTop: 14, boxShadow: 'none' }}>
                  <h3>Update investigation</h3>
                  <div className="form-grid">
                    <Field label="Status"><select value={upd.status} onChange={(e) => setUpd({ ...upd, status: e.target.value })}>
                      {['IN_PROGRESS', 'AWAITING_EVIDENCE', 'CLOSED'].map((s) => <option key={s} value={s}>{pretty(s)}</option>)}</select></Field>
                    {upd.status === 'CLOSED' && <Field label="Outcome"><select value={upd.outcome} onChange={(e) => setUpd({ ...upd, outcome: e.target.value })}>
                      <option value="">Choose…</option>{OUTCOMES.map((o) => <option key={o} value={o}>{pretty(o)}</option>)}</select></Field>}
                    <Field label="Root-cause stage"><select value={upd.root_cause_stage} onChange={(e) => setUpd({ ...upd, root_cause_stage: e.target.value })}>
                      <option value="">Unknown</option>{STAGES.map((s) => <option key={s} value={s}>{pretty(s)}</option>)}</select></Field>
                    <Field label="Notes" full><textarea rows={3} maxLength={1000} value={upd.notes} onChange={(e) => setUpd({ ...upd, notes: e.target.value })} /></Field>
                  </div>
                  <button className="primary" style={{ marginTop: 10 }} onClick={() => update(active)}>Save</button>
                </div>
              )}
              {err && <div className="err" style={{ marginTop: 10 }}>{err}</div>}
            </div>
          </div>
        );
      }}</Loader>
    </Modal>
  );
}
