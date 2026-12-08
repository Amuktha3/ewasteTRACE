import React, { useState } from 'react';
import { api } from '../api.js';
import { go, useAuth } from '../context.js';
import { Badge, Card, Field, Loader, Modal, Pager, RiskBadge, Table, useLoad, useToast } from '../components/ui.jsx';
import { fmtDate, fmtNum, pretty } from '../format.js';

const STATUSES = ['CREATED', 'COLLECTED', 'IN_TRANSIT', 'RECEIVED', 'PROCESSING', 'PROCESSED', 'CERTIFIED', 'UNDER_INVESTIGATION', 'ON_HOLD', 'SPLIT', 'MERGED', 'REJECTED'];
export const CATEGORIES = { ITEW: 'IT & telecom equipment', CEEW: 'Consumer electrical & electronics', LSEEW: 'Large & small EEE',
  EETW: 'Electrical & electronic tools', MDW: 'Medical devices', LIW: 'Laboratory instruments', BATTERY: 'Batteries' };

export default function Batches() {
  const { user } = useAuth();
  const [f, setF] = useState({ q: '', status: '', category: '', risk: '', page: 1 });
  const [creating, setCreating] = useState(false);
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v !== '' && v !== null)).toString();
  const st = useLoad(() => api(`/batches?${qs}&size=25`), [qs]);
  const set = (k) => (e) => setF({ ...f, [k]: e.target.value, page: 1 });
  const canCreate = user.role === 'COLLECTION_AGENCY' || user.role === 'ADMIN';

  return (
    <>
      <div className="page-head">
        <div><h1>{user.role === 'ADMIN' || user.role === 'AUDITOR' ? 'Batches' : 'My batches'}</h1>
          <p>Every e-waste batch with its current stage, open findings and latest risk.</p></div>
        {canCreate && <button className="primary" onClick={() => setCreating(true)}>+ New batch</button>}
      </div>
      <Card>
        <div className="toolbar">
          <input placeholder="Search batch, description, collector…" value={f.q} onChange={set('q')} maxLength={60} style={{ minWidth: 260 }} aria-label="Search" />
          <select value={f.status} onChange={set('status')} aria-label="Status"><option value="">All statuses</option>{STATUSES.map((s) => <option key={s} value={s}>{pretty(s)}</option>)}</select>
          <select value={f.category} onChange={set('category')} aria-label="Category"><option value="">All categories</option>{Object.keys(CATEGORIES).map((c) => <option key={c} value={c}>{c}</option>)}</select>
          <select value={f.risk} onChange={set('risk')} aria-label="Risk"><option value="">Any risk</option>{['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((r) => <option key={r} value={r}>{pretty(r)} risk</option>)}</select>
        </div>
        <Loader state={st}>{(d) => (
          <>
            <Table rows={d.items} rowKey={(r) => r.batch_id} onRow={(r) => go(`/batches/${r.batch_id}`)} empty="No batches match these filters" columns={[
              { label: 'Batch', render: (r) => <b>{r.batch_id}</b> },
              { label: 'Material', render: (r) => <><div>{r.description}</div><span className="sub">{r.material_category}</span></> },
              { label: 'Collector', key: 'source_org' },
              { label: 'Quantity', num: true, render: (r) => `${fmtNum(r.initial_quantity, 3)} ${r.unit.toLowerCase()}` },
              { label: 'Status', render: (r) => <Badge value={r.status} /> },
              { label: 'Open findings', num: true, render: (r) => (r.open_findings ? <Badge value={String(r.open_findings)} tone="critical" /> : '0') },
              { label: 'Risk', render: (r) => <RiskBadge score={r.risk_score} /> },
              { label: 'Last activity', render: (r) => fmtDate(r.last_event_at || r.created_at) },
            ]} />
            <Pager page={d.page} size={d.size} total={d.total} onPage={(p) => setF({ ...f, page: p })} />
          </>
        )}</Loader>
      </Card>
      {creating && <NewBatch onClose={() => setCreating(false)} />}
    </>
  );
}

function NewBatch({ onClose }) {
  const { user, meta } = useAuth();
  const toast = useToast();
  const [v, setV] = useState({ material_category: 'ITEW', description: '', initial_quantity: '', unit: 'KG', expected_processing_days: 30, source_organization_id: '' });
  const [err, setErr] = useState({});
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setV({ ...v, [k]: e.target.value });

  const validate = () => {
    const e = {};
    if (v.description.trim().length < 3) e.description = 'Describe the material (at least 3 characters)';
    const q = Number(v.initial_quantity);
    if (!v.initial_quantity || !(q > 0)) e.initial_quantity = 'Quantity must be greater than 0';
    else if (q > 100000) e.initial_quantity = 'Quantity cannot exceed 100,000';
    else if (!/^\d+(\.\d{1,3})?$/.test(String(v.initial_quantity))) e.initial_quantity = 'Up to 3 decimal places';
    const d = Number(v.expected_processing_days);
    if (!(d >= 1 && d <= 365)) e.expected_processing_days = '1 to 365 days';
    if (user.role === 'ADMIN' && !v.source_organization_id) e.source_organization_id = 'Choose the collection agency';
    setErr(e);
    return Object.keys(e).length === 0;
  };

  const submit = async () => {
    if (!validate()) return;
    setBusy(true);
    try {
      const b = await api('/batches', { method: 'POST', body: { ...v, initial_quantity: Number(v.initial_quantity),
        expected_processing_days: Number(v.expected_processing_days), source_organization_id: v.source_organization_id ? Number(v.source_organization_id) : null } });
      toast(`Batch ${b.batch_id} registered`);
      go(`/batches/${b.batch_id}`);
    } catch (e) { setErr(e.fields || {}); toast(e.message, 'error'); } finally { setBusy(false); }
  };

  const agencies = (meta?.organizations || []).filter((o) => o.org_type === 'COLLECTION_AGENCY' && o.status === 'ACTIVE');
  return (
    <Modal title="Register a new batch" onClose={onClose}
      footer={<><button onClick={onClose}>Cancel</button><button className="primary" disabled={busy} onClick={submit}>Register batch</button></>}>
      <div className="form-grid">
        {user.role === 'ADMIN' && (
          <Field label="Collection agency" error={err.source_organization_id} full>
            <select value={v.source_organization_id} onChange={set('source_organization_id')} className={err.source_organization_id ? 'invalid' : ''}>
              <option value="">Choose…</option>{agencies.map((o) => <option key={o.organization_id} value={o.organization_id}>{o.org_name}</option>)}
            </select>
          </Field>
        )}
        <Field label="Material category" error={err.material_category}>
          <select value={v.material_category} onChange={set('material_category')}>{Object.entries(CATEGORIES).map(([c, n]) => <option key={c} value={c}>{c} · {n}</option>)}</select>
        </Field>
        <Field label="Unit">
          <select value={v.unit} onChange={set('unit')}><option value="KG">Kilograms</option><option value="UNITS">Units (pieces)</option></select>
        </Field>
        <Field label="Description" error={err.description} full>
          <input value={v.description} onChange={set('description')} maxLength={255} placeholder="e.g. End-of-life laptops from corporate refresh" className={err.description ? 'invalid' : ''} />
        </Field>
        <Field label={`Initial quantity (${v.unit.toLowerCase()})`} error={err.initial_quantity}>
          <input type="number" min="0" step="0.001" value={v.initial_quantity} onChange={set('initial_quantity')} className={err.initial_quantity ? 'invalid' : ''} />
        </Field>
        <Field label="Expected processing days" error={err.expected_processing_days} hint="Collection to certification">
          <input type="number" min="1" max="365" value={v.expected_processing_days} onChange={set('expected_processing_days')} className={err.expected_processing_days ? 'invalid' : ''} />
        </Field>
      </div>
    </Modal>
  );
}
