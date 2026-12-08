import React, { useMemo, useState } from 'react';
import { api } from '../api.js';
import { go, isStaff, useAuth } from '../context.js';
import { Badge, Card, Field, KV, Loader, Modal, RiskBadge, Table, Tabs, useLoad, useToast } from '../components/ui.jsx';
import { ChartView, SERIES } from '../components/Chart.jsx';
import { fmtDate, fmtDateTime, fmtNum, nowLocal, pct, pretty } from '../format.js';
import { CATEGORIES } from './Batches.jsx';
import { FindingModal } from './Findings.jsx';

const EVENT_TYPES = ['COLLECTION', 'TRANSPORTATION', 'RECEIVING', 'PROCESSING', 'RECOVERY', 'CERTIFICATION'];
const FRACTIONS = ['FERROUS', 'ALUMINIUM', 'COPPER', 'PLASTICS', 'GLASS', 'PCB_PRECIOUS_METAL_CONC', 'BLACK_MASS', 'CRT_LEADED_GLASS', 'RESIDUE', 'HAZARDOUS_RESIDUE'];
const DOC_TYPES = ['COLLECTION_RECEIPT', 'TRANSPORT_MANIFEST', 'E_WAY_BILL', 'WEIGHBRIDGE_SLIP', 'RECEIVING_REPORT', 'PROCESSING_REPORT', 'EPR_CERTIFICATE', 'PHOTO', 'OTHER'];
const VEHICLE = /^[A-Z]{2}\d{1,2}[A-Z]{0,3}\d{4}$/;
const ROLE_EVENTS = { COLLECTION_AGENCY: ['COLLECTION'], TRANSPORTER: ['TRANSPORTATION'], RECYCLER: ['TRANSPORTATION', 'RECEIVING', 'PROCESSING', 'RECOVERY', 'CERTIFICATION'], ADMIN: EVENT_TYPES };

export default function BatchDetail({ id }) {
  const st = useLoad(() => api(`/batches/${id}`), [id]);
  const [tab, setTab] = useState('overview');
  return (
    <Loader state={st}>{(d) => <Detail d={d} tab={tab} setTab={setTab} reload={st.reload} />}</Loader>
  );
}

function Detail({ d, tab, setTab, reload }) {
  const { user } = useAuth();
  const toast = useToast();
  const b = d.batch;
  const staff = isStaff(user);
  const [modal, setModal] = useState(null);
  const latest = d.risk_history[d.risk_history.length - 1];
  const openF = d.findings.filter((f) => ['OPEN', 'UNDER_INVESTIGATION', 'ESCALATED'].includes(f.status));
  const closed = ['CLOSED', 'REJECTED', 'SPLIT', 'MERGED', 'ON_HOLD'].includes(b.status);
  const canRecord = ROLE_EVENTS[user.role] && !closed;
  const received = d.events.some((e) => e.event_type === 'RECEIVING' && e.quantity > 0);
  const canSplit = (user.role === 'RECYCLER' || user.role === 'ADMIN') && received && !closed;

  const action = async (label, fn) => {
    try { const r = await fn(); toast(label(r)); reload(); } catch (e) { toast(e.message, 'error'); }
  };

  const tabs = [
    { key: 'overview', label: 'Lifecycle' },
    { key: 'trace', label: 'Where did it go?' },
    { key: 'evidence', label: 'Evidence', count: d.evidence.length },
    { key: 'findings', label: 'Findings', count: d.findings.length },
    { key: 'claims', label: 'EPR claims', count: d.claims.length },
    { key: 'risk', label: 'Risk', count: d.risk_history.length },
    { key: 'lineage', label: 'Lineage', count: d.lineage.edges.length },
    { key: 'recs', label: 'Recommendations', count: d.recommendations.length },
  ];

  return (
    <>
      <div className="page-head">
        <div>
          <div className="sub"><a href="#/batches">Batches</a> / {b.batch_id}</div>
          <h1>{b.batch_id} <Badge value={b.status} /></h1>
          <p>{b.description} · {CATEGORIES[b.material_category] || b.material_category} · collected by {b.source_org}</p>
        </div>
        <div className="row">
          {canRecord && <button className="primary" onClick={() => setModal('event')}>+ Record event</button>}
          {canSplit && <button onClick={() => setModal('split')}>Split</button>}
          {canSplit && <button onClick={() => setModal('merge')}>Merge…</button>}
          {staff && <button onClick={() => action((r) => `Verification complete: ${r.new_findings.length} new finding(s)`, () => api(`/batches/${b.batch_id}/verify`, { method: 'POST' }))}>Run verification</button>}
          {staff && d.events.length > 0 && <button onClick={() => action((r) => `Risk ${fmtNum(r.risk_score, 2)} · delay ${pct(r.delay_probability * 100, 0)}`, () => api(`/batches/${b.batch_id}/score`, { method: 'POST' }))}>Re-score risk</button>}
        </div>
      </div>

      <div className="grid g4" style={{ marginBottom: 16 }}>
        <div className="card stat"><div className="label">Registered quantity</div><div className="value">{fmtNum(b.initial_quantity, 3)} <small className="sub">{b.unit.toLowerCase()}</small></div><div className="hint">Created {fmtDate(b.created_at)}</div></div>
        <div className="card stat"><div className="label">Lifecycle events</div><div className="value">{d.events.length}</div><div className="hint">Expected within {b.expected_processing_days} days</div></div>
        <div className="card stat"><div className="label">Open findings</div><div className="value">{openF.length}</div><div className="hint">{d.findings.length} in total</div></div>
        <div className="card stat"><div className="label">Latest risk</div><div className="value" style={{ fontSize: 18, marginTop: 10 }}><RiskBadge score={latest?.risk_score} /></div>
          <div className="hint">{latest ? `Delay probability ${pct(latest.delay_probability * 100, 0)}` : 'Not assessed yet'}</div></div>
      </div>

      <Tabs tabs={tabs} value={tab} onChange={setTab} />
      {tab === 'overview' && <Timeline events={d.events} />}
      {tab === 'trace' && <Trace id={b.batch_id} />}
      {tab === 'evidence' && <EvidenceTab d={d} reload={reload} />}
      {tab === 'findings' && <FindingsTab d={d} reload={reload} />}
      {tab === 'claims' && <Card title="EPR certificate claims against this batch">
        <Table rows={d.claims} rowKey={(r) => r.claim_id} empty="No claims recorded" columns={[
          { label: 'Certificate', key: 'certificate_number' }, { label: 'Certificate status', render: (r) => <Badge value={r.certificate_status} /> },
          { label: 'Certified', num: true, render: (r) => `${fmtNum(r.certified_quantity, 3)} kg` }, { label: 'Claimed', num: true, render: (r) => `${fmtNum(r.claimed_quantity, 3)} kg` },
          { label: 'Claimed by', key: 'claimed_by' }, { label: 'Date', render: (r) => fmtDateTime(r.claim_date) },
          { label: 'Status', render: (r) => <Badge value={r.claim_status} /> }, { label: 'Remarks', render: (r) => <span className="sub">{r.remarks || ''}</span> }]} />
      </Card>}
      {tab === 'risk' && <RiskTab rows={d.risk_history} />}
      {tab === 'lineage' && <Lineage l={d.lineage} id={b.batch_id} />}
      {tab === 'recs' && <RecsTab rows={d.recommendations} reload={reload} />}

      {modal === 'event' && <EventForm b={b} events={d.events} onClose={() => setModal(null)} onDone={() => { setModal(null); reload(); }} />}
      {modal === 'split' && <SplitForm b={b} events={d.events} onClose={() => setModal(null)} onDone={() => { setModal(null); reload(); }} />}
      {modal === 'merge' && <MergeForm b={b} events={d.events} onClose={() => setModal(null)} />}
    </>
  );
}

// ---------------------------------------------------------------- lifecycle timeline
function Timeline({ events }) {
  if (!events.length) return <Card><div className="empty">No lifecycle events yet. The collection agency records the first one.</div></Card>;
  return (
    <Card title="Lifecycle events" sub="In the order they happened. Organization = who performed it; facility = where.">
      <ul className="timeline">
        {events.map((e) => (
          <li key={e.event_id}>
            <div className="when">{fmtDateTime(e.event_timestamp)}<br /><span className="sub">recorded {fmtDateTime(e.recorded_at)}</span></div>
            <span className="dot" style={{ background: SERIES[EVENT_TYPES.indexOf(e.event_type)] }} />
            <div>
              <b>{pretty(e.event_type)}</b>{e.output_fraction ? ` · ${pretty(e.output_fraction)}` : ''} — {fmtNum(e.quantity, 3)} {e.unit.toLowerCase()}
              <div className="muted">{e.org_name}{e.facility_name ? ` at ${e.facility_name}` : ''}{e.vehicle_number ? ` · vehicle ${e.vehicle_number}` : ''}</div>
              <div className="sub">{e.location}{e.remarks ? ` · ${e.remarks}` : ''} · by {e.recorded_by_name}</div>
            </div>
          </li>
        ))}
      </ul>
    </Card>
  );
}

// ---------------------------------------------------------------- Where did it go?
function Trace({ id }) {
  const st = useLoad(() => api(`/batches/${id}/trace`), [id]);
  return <Loader state={st}>{(t) => {
    const flow = t.stages.filter((s) => s.present && ['COLLECTION', 'TRANSPORTATION', 'RECEIVING', 'PROCESSING'].includes(s.stage));
    return (
      <div className="grid">
        <Card title="Where did it go?" sub="Quantity recorded at each stage, the first point where it changes, and who handled it">
          <div className="flow">
            {t.stages.map((s) => {
              const flag = t.first_change && t.first_change.to_stage === s.stage;
              return (
                <div key={s.stage} className={`stage ${!s.present ? 'absent' : ''} ${flag ? 'flag' : ''}`}>
                  <h3>{pretty(s.stage)}</h3>
                  {s.present ? (<>
                    <div className="q">{fmtNum(s.quantity, 3)} <small className="sub">{s.unit.toLowerCase()}</small></div>
                    {s.change !== undefined && <div className="delta" style={{ color: s.beyond_tolerance ? '#a32121' : '#52514e' }}>
                      {s.change > 0 ? '+' : ''}{fmtNum(s.change, 3)} ({s.change_pct > 0 ? '+' : ''}{s.change_pct}%){s.beyond_tolerance ? ' · beyond tolerance' : ''}</div>}
                    <div className="sub" style={{ marginTop: 6 }}>{s.organizations.join(', ')}</div>
                    {s.vehicles.length > 0 && <div className="sub">Vehicle {s.vehicles.join(', ')}</div>}
                    <div className="sub">{s.evidence.length} document(s){s.evidence.some((x) => x.integrity_status === 'MISMATCH') ? ' · hash mismatch' : ''}</div>
                    {s.unit_mismatch && <div className="err">Unit differs from batch</div>}
                  </>) : <div className="sub" style={{ marginTop: 8 }}>Not recorded</div>}
                </div>
              );
            })}
          </div>
          {t.first_change
            ? <div className="callout warn"><b>First change:</b> between {pretty(t.first_change.from_stage)} ({t.first_change.handed_over_by.join(', ')}) and {pretty(t.first_change.to_stage)} ({t.first_change.recorded_by.join(', ')}): {t.first_change.change > 0 ? '+' : ''}{fmtNum(t.first_change.change, 3)} ({t.first_change.change_pct}%).</div>
            : flow.length > 1 && <div className="callout">All recorded stage quantities agree within tolerance.</div>}
          <ol className="narrative">{t.narrative.map((n, i) => <li key={i}>{n}</li>)}</ol>
        </Card>
        <div className="grid g2">
          <Card title="Stage quantities">
            {flow.length ? <ChartView labels={flow.map((s) => pretty(s.stage))} height={220} ariaLabel="Stage quantities"
              datasets={[{ label: t.batch.unit, data: flow.map((s) => s.quantity), colors: flow.map((s) => (t.first_change && s.stage === t.first_change.to_stage ? '#d03b3b' : SERIES[0])) }]} />
              : <div className="empty">No quantities recorded yet</div>}
            {t.mass_balance && <div className={`callout ${Math.abs(t.mass_balance.gap_pct) > 2 ? 'warn' : ''}`}>
              Processing mass balance: {fmtNum(t.mass_balance.input, 3)} kg in, {fmtNum(t.mass_balance.output, 3)} kg recovered incl. residue — gap {fmtNum(t.mass_balance.gap, 3)} kg ({t.mass_balance.gap_pct}%).</div>}
          </Card>
          <Card title="Stakeholder history" sub="Other batches each organization handled that had a discrepancy finding">
            <Table rows={t.stakeholder_history} rowKey={(r) => r.organization_id} columns={[
              { label: 'Organization', key: 'org_name' }, { label: 'Type', render: (r) => pretty(r.org_type) },
              { label: 'Batches', key: 'batches_handled', num: true }, { label: 'With findings', key: 'batches_with_findings', num: true },
              { label: 'Rate', num: true, render: (r) => pct(r.issue_rate_pct) }]} />
          </Card>
        </div>
        <Card title="Evidence at each stage">
          <Table rows={t.stages.filter((s) => s.present).flatMap((s) => s.evidence.map((x) => ({ ...x, stage: s.stage })))} rowKey={(r) => r.evidence_id}
            empty="No documents attached to events" columns={[
              { label: 'Stage', render: (r) => pretty(r.stage) }, { label: 'Document', render: (r) => pretty(r.document_type) },
              { label: 'Quantity on document', render: (r) => r.document_quantity ?? '—' }, { label: 'OCR', render: (r) => <Badge value={r.ocr_status} /> },
              { label: 'Integrity', render: (r) => <Badge value={r.integrity_status} /> }, { label: 'SHA-256', render: (r) => <code>{r.sha256_hash.slice(0, 16)}…</code> }]} />
        </Card>
      </div>
    );
  }}</Loader>;
}

// ---------------------------------------------------------------- evidence
function EvidenceTab({ d, reload }) {
  const { user } = useAuth();
  const toast = useToast();
  const [view, setView] = useState(null);
  const [upload, setUpload] = useState(false);
  const verify = async (x) => {
    try {
      const r = await api(`/evidence/${x.evidence_id}/verify`, { method: 'POST' });
      toast(r.integrity_status === 'MATCH' ? 'Hash matches: file unchanged since upload' : 'Hash MISMATCH: file changed after upload — finding raised', r.integrity_status === 'MATCH' ? 'info' : 'error');
      reload();
    } catch (e) { toast(e.message, 'error'); }
  };
  const canUpload = !['SPLIT', 'MERGED'].includes(d.batch.status);
  return (
    <Card title="Supporting documents" sub="Files live in MongoDB; MySQL keeps the metadata, SHA-256 and the document reference"
      actions={canUpload && <button className="primary" onClick={() => setUpload(true)}>Upload document</button>}>
      <Table rows={d.evidence} rowKey={(r) => r.evidence_id} empty="No documents uploaded yet" columns={[
        { label: 'Document', render: (r) => <><b>{pretty(r.document_type)}</b><div className="sub">{r.file_name}</div></> },
        { label: 'Event', render: (r) => (r.event_id ? `#${r.event_id}` : <span className="sub">batch-level</span>) },
        { label: 'Uploaded', render: (r) => <>{fmtDateTime(r.uploaded_at)}<div className="sub">{r.uploaded_by_name}</div></> },
        { label: 'OCR', render: (r) => <Badge value={r.ocr_status} /> },
        { label: 'Integrity', render: (r) => <><Badge value={r.integrity_status} /><div className="sub">{r.last_verified_at ? `checked ${fmtDate(r.last_verified_at)}` : 'never checked'}</div></> },
        { label: '', render: (r) => <div className="row"><button className="small" onClick={() => setView(r)}>View</button><button className="small" onClick={() => verify(r)}>Verify hash</button></div> },
      ]} />
      {view && <EvidenceView x={view} onClose={() => { setView(null); reload(); }} canReview={isStaff(user) || view.uploaded_by === user.user_id} />}
      {upload && <UploadForm d={d} onClose={() => setUpload(false)} onDone={(x) => { setUpload(false); reload(); setView(x); }} />}
    </Card>
  );
}

function UploadForm({ d, onClose, onDone }) {
  const toast = useToast();
  const { user } = useAuth();
  const [v, setV] = useState({ document_type: 'WEIGHBRIDGE_SLIP', event_id: '' });
  const [file, setFile] = useState(null);
  const [err, setErr] = useState('');
  const [busy, setBusy] = useState(false);
  const myEvents = d.events.filter((e) => isStaff(user) || e.organization_id === user.organization_id);
  const submit = async () => {
    if (!file) return setErr('Choose a file');
    if (file.size > 10 * 1024 * 1024) return setErr('File must be 10 MB or smaller');
    if (!/\.(pdf|png|jpe?g)$/i.test(file.name)) return setErr('Only PDF, PNG or JPEG files');
    const form = new FormData();
    form.append('batch_id', d.batch.batch_id); form.append('document_type', v.document_type);
    if (v.event_id) form.append('event_id', v.event_id);
    form.append('file', file);
    setBusy(true); setErr('');
    try {
      const r = await api('/evidence', { method: 'POST', form });
      toast(`Uploaded · SHA-256 ${r.evidence.sha256_hash.slice(0, 12)}… · OCR ${pretty(r.ocr.status)}`);
      if (r.duplicate_of) toast(`This exact file is already attached to ${r.duplicate_of.batch_id}`, 'error');
      onDone(r.evidence);
    } catch (e) { setErr(e.message); } finally { setBusy(false); }
  };
  return (
    <Modal title="Upload supporting document" onClose={onClose}
      footer={<><button onClick={onClose}>Cancel</button><button className="primary" disabled={busy} onClick={submit}>{busy ? 'Uploading & reading…' : 'Upload'}</button></>}>
      <div className="form-grid">
        <Field label="Document type"><select value={v.document_type} onChange={(e) => setV({ ...v, document_type: e.target.value })}>{DOC_TYPES.map((t) => <option key={t} value={t}>{pretty(t)}</option>)}</select></Field>
        <Field label="Lifecycle event (optional)"><select value={v.event_id} onChange={(e) => setV({ ...v, event_id: e.target.value })}>
          <option value="">Batch-level document</option>{myEvents.map((e) => <option key={e.event_id} value={e.event_id}>#{e.event_id} · {pretty(e.event_type)} · {fmtDate(e.event_timestamp)}</option>)}</select></Field>
        <Field label="File (PDF, PNG or JPEG, max 10 MB)" full error={err}>
          <input type="file" accept=".pdf,.png,.jpg,.jpeg,application/pdf,image/png,image/jpeg" onChange={(e) => setFile(e.target.files[0] || null)} />
        </Field>
      </div>
      <p className="sub">The server checks the real file type, stores the file in MongoDB, records its SHA-256 hash and runs Tesseract OCR. You will review the extracted values next.</p>
    </Modal>
  );
}

function EvidenceView({ x, onClose, canReview }) {
  const toast = useToast();
  const st = useLoad(() => api(`/evidence/${x.evidence_id}`), [x.evidence_id]);
  const [fields, setFields] = useState(null);
  const [err, setErr] = useState('');
  const open = async () => {
    try {
      const res = await api(`/evidence/${x.evidence_id}/file`, { raw: true });
      const url = URL.createObjectURL(await res.blob());
      window.open(url, '_blank', 'noopener');
    } catch (e) { toast(e.message, 'error'); }
  };
  const save = async () => {
    if (fields.vehicle_number && !VEHICLE.test(fields.vehicle_number.replace(/[\s-]/g, '').toUpperCase())) return setErr('Vehicle number must look like KA05MN4821');
    for (const k of ['quantity', 'gross', 'tare']) if (fields[k] && !(Number(String(fields[k]).replace(/,/g, '')) >= 0)) return setErr(`${k} must be a number`);
    try {
      const r = await api(`/evidence/${x.evidence_id}/review`, { method: 'PUT', body: { fields: Object.fromEntries(Object.entries(fields).filter(([, v]) => v !== '')) } });
      toast(`Saved reviewed values (${r.corrections.length} correction(s))${r.new_findings.length ? ` · ${r.new_findings.length} new finding(s)` : ''}`);
      onClose();
    } catch (e) { setErr(e.message); }
  };
  return (
    <Modal wide title={`${pretty(x.document_type)} · evidence #${x.evidence_id}`} onClose={onClose}
      footer={<><button onClick={open}>Open file</button>{fields && <button className="primary" onClick={save}>Save reviewed values</button>}</>}>
      <Loader state={st}>{({ evidence: e, document: doc }) => {
        const o = doc.ocr || {};
        const base = o.reviewed_fields || o.extracted_fields || {};
        const keys = ['quantity', 'gross', 'tare', 'vehicle_number', 'date', 'document_number'];
        return (
          <div className="grid g2">
            <div>
              <KV items={[['File', e.file_name], ['Type / size', `${e.mime_type} · ${fmtNum(e.file_size_bytes / 1024, 0)} KB`],
                ['SHA-256 (stored in MySQL)', <code key="h" style={{ wordBreak: 'break-all' }}>{e.sha256_hash}</code>],
                ['MongoDB document', <code key="m">{e.mongo_document_id}</code>], ['Integrity', <Badge key="i" value={e.integrity_status} />],
                ['OCR', <span key="o"><Badge value={e.ocr_status} /> {o.mean_confidence ? ` confidence ${pct(o.mean_confidence * 100, 0)}` : ''}</span>],
                o.error && ['OCR error', <span key="er" className="err">{o.error}</span>]]} />
              <h3 style={{ marginTop: 16 }}>Text in document</h3>
              <pre className="mono" style={{ whiteSpace: 'pre-wrap', background: '#f3f2ee', padding: 10, borderRadius: 8, maxHeight: 220, overflow: 'auto' }}>{o.raw_text || doc.file_body || '(no text layer)'}</pre>
            </div>
            <div>
              <h3>Extracted vs reviewed values</h3>
              {o.corrections?.length > 0 && <div className="callout">Reviewer corrected {o.corrections.map((c) => `${c.field} "${c.ocr_value}" → "${c.corrected_value}"`).join(', ')}</div>}
              {!fields ? (
                <>
                  <Table rows={keys.filter((k) => (o.extracted_fields || {})[k] || (o.reviewed_fields || {})[k]).map((k) => ({ k, ex: (o.extracted_fields || {})[k], rv: (o.reviewed_fields || {})[k] }))}
                    rowKey={(r) => r.k} empty="No values extracted" columns={[{ label: 'Field', render: (r) => pretty(r.k) }, { label: 'OCR extracted', render: (r) => r.ex ?? '—' }, { label: 'Reviewed', render: (r) => r.rv ?? '—' }]} />
                  {canReview && e.document_type !== 'PHOTO' && <button style={{ marginTop: 12 }} onClick={() => setFields(Object.fromEntries(keys.map((k) => [k, base[k] || ''])))}>Review & correct values</button>}
                </>
              ) : (
                <div className="form-grid">
                  {keys.map((k) => <Field key={k} label={pretty(k)}><input value={fields[k]} maxLength={60} onChange={(ev) => setFields({ ...fields, [k]: ev.target.value })} /></Field>)}
                  {err && <div className="err full">{err}</div>}
                  <p className="sub full">OCR can misread characters (8↔B, 0↔O). Check against the document before saving; saved values are compared with the recorded event quantity.</p>
                </div>
              )}
            </div>
          </div>
        );
      }}</Loader>
    </Modal>
  );
}

// ---------------------------------------------------------------- findings
function FindingsTab({ d, reload }) {
  const [open, setOpen] = useState(null);
  return (
    <Card title="Reconciliation findings">
      <Table rows={d.findings} rowKey={(r) => r.finding_id} onRow={(r) => setOpen(r.finding_id)} empty="No findings — records agree." columns={[
        { label: 'Type', render: (r) => <b>{pretty(r.finding_type)}</b> }, { label: 'Severity', render: (r) => <Badge value={r.severity} /> },
        { label: 'Description', render: (r) => <span className="muted">{r.description}</span> },
        { label: 'Expected → recorded', render: (r) => (r.expected_value !== null ? `${fmtNum(r.expected_value, 3)} → ${fmtNum(r.recorded_value, 3)}` : '—') },
        { label: 'Detected', render: (r) => fmtDateTime(r.detected_at) }, { label: 'Status', render: (r) => <Badge value={r.status} /> },
        { label: 'Investigations', num: true, render: (r) => r.investigations.length }]} />
      {open && <FindingModal id={open} onClose={() => { setOpen(null); reload(); }} />}
    </Card>
  );
}

// ---------------------------------------------------------------- risk
function RiskTab({ rows }) {
  if (!rows.length) return <Card><div className="empty">Not assessed yet. An auditor can score this batch with “Re-score risk”.</div></Card>;
  const last = rows[rows.length - 1];
  const cf = last.contributing_factors || {};
  return (
    <div className="grid g2">
      <Card title="Risk over time" sub="Each point is one assessment">
        <ChartView type="line" labels={rows.map((r) => fmtDate(r.assessed_at))} height={240} ariaLabel="Risk history"
          datasets={[{ label: 'Risk score', data: rows.map((r) => r.risk_score), color: SERIES[0] }, { label: 'Delay probability', data: rows.map((r) => r.delay_probability), color: SERIES[1] }]} />
      </Card>
      <Card title="Why this score" sub={`${last.model_version} · ${fmtDateTime(last.assessed_at)}`}>
        <KV items={[['Risk score', <RiskBadge key="r" score={last.risk_score} />], ['Delay probability', pct(last.delay_probability * 100, 0)],
          ['Predicted delay', last.predicted_delay_days === null ? 'completed' : `${last.predicted_delay_days} days`],
          cf.model_probability !== undefined && ['Model probability', fmtNum(cf.model_probability, 3)],
          cf.rule_floor ? ['Rule floor (open finding)', fmtNum(cf.rule_floor, 2)] : null]} />
        <h3 style={{ marginTop: 14 }}>Top contributing factors</h3>
        <Table rows={cf.top_factors || []} rowKey={(r) => r.factor} empty="No factor breakdown" columns={[
          { label: 'Factor', render: (r) => r.label || pretty(r.factor) }, { label: 'Value', num: true, render: (r) => fmtNum(r.value, 3) },
          { label: 'Weight', num: true, render: (r) => pct((r.weight || 0) * 100, 0) }]} />
      </Card>
    </div>
  );
}

// ---------------------------------------------------------------- lineage
function Lineage({ l, id }) {
  const node = Object.fromEntries(l.nodes.map((n) => [n.batch_id, n]));
  if (!l.edges.length) return <Card><div className="empty">This batch has not been split or merged.</div></Card>;
  return (
    <Card title="Batch lineage" sub="Splits and merges connected to this batch (parents → children)">
      {l.has_cycle && <div className="callout warn">The relationships contain a cycle — a batch appears as its own ancestor. This is a data error.</div>}
      <Table rows={l.edges} rowKey={(r) => r.relationship_id} columns={[
        { label: 'Parent', render: (r) => <a href={`#/batches/${r.parent_batch_id}`} style={{ fontWeight: r.parent_batch_id === id ? 700 : 400 }}>{r.parent_batch_id}</a> },
        { label: 'Relationship', render: (r) => <Badge value={r.relationship_type} tone="info" /> },
        { label: 'Child', render: (r) => <a href={`#/batches/${r.child_batch_id}`} style={{ fontWeight: r.child_batch_id === id ? 700 : 400 }}>{r.child_batch_id}</a> },
        { label: 'Transferred', num: true, render: (r) => fmtNum(r.transferred_quantity, 3) },
        { label: 'Parent quantity', num: true, render: (r) => fmtNum(node[r.parent_batch_id]?.initial_quantity, 3) },
        { label: 'Date', render: (r) => fmtDate(r.relationship_date) }]} />
    </Card>
  );
}

// ---------------------------------------------------------------- recommendations
export function RecsTab({ rows, reload }) {
  const { user } = useAuth();
  const toast = useToast();
  const act = async (r, status) => {
    try { await api(`/recommendations/${r.recommendation_id}`, { method: 'PUT', body: { status } }); toast(`Recommendation ${status.toLowerCase()}`); reload(); }
    catch (e) { toast(e.message, 'error'); }
  };
  return (
    <Card title="Recommendations" sub="Decision support — final actions remain with authorized users">
      <Table rows={rows} rowKey={(r) => r.recommendation_id} empty="No recommendations" columns={[
        { label: 'Type', render: (r) => <b>{pretty(r.recommendation_type)}</b> }, { label: 'Priority', render: (r) => <Badge value={r.priority} /> },
        { label: 'Recommendation', render: (r) => <>{r.description}{r.suggested_facility && <div className="sub">Suggested facility: {r.suggested_facility}</div>}</> },
        { label: 'Source', render: (r) => pretty(r.source) }, { label: 'Created', render: (r) => fmtDate(r.created_at) },
        { label: 'Status', render: (r) => <Badge value={r.status} /> },
        { label: '', render: (r) => isStaff(user) && (
          <div className="row">
            {r.status === 'PENDING' && <><button className="small" onClick={() => act(r, 'ACCEPTED')}>Accept</button><button className="small" onClick={() => act(r, 'REJECTED')}>Reject</button></>}
            {r.status === 'ACCEPTED' && <button className="small" onClick={() => act(r, 'IMPLEMENTED')}>Mark implemented</button>}
          </div>) }]} />
    </Card>
  );
}

// ---------------------------------------------------------------- forms
function EventForm({ b, events, onClose, onDone }) {
  const { user, meta } = useAuth();
  const toast = useToast();
  const types = ROLE_EVENTS[user.role] || [];
  const lastQty = events.length ? events.filter((e) => e.unit === b.unit && e.event_type !== 'RECOVERY').slice(-1)[0]?.quantity : b.initial_quantity;
  const nextType = types.find((t) => !events.some((e) => e.event_type === t)) || types[0];
  const [v, setV] = useState({ event_type: nextType, quantity: lastQty ?? b.initial_quantity, unit: b.unit, facility_id: '', event_timestamp: nowLocal(),
    vehicle_number: '', output_fraction: 'PLASTICS', remarks: '', organization_id: '', producer_organization_id: '' });
  const [err, setErr] = useState({});
  const [busy, setBusy] = useState(false);
  const set = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const org = user.role === 'ADMIN' ? Number(v.organization_id) : user.organization_id;

  const facilities = useMemo(() => {
    const fs = (meta?.facilities || []).filter((f) => f.status === 'ACTIVE');
    if (v.event_type === 'COLLECTION') return fs.filter((f) => f.organization_id === org);
    if (v.event_type === 'TRANSPORTATION') return fs.filter((f) => ['RECYCLING', 'DISMANTLING'].includes(f.facility_type) && (user.role !== 'RECYCLER' || f.organization_id === org));
    return fs.filter((f) => f.organization_id === org);
  }, [meta, v.event_type, org, user.role]);

  const validate = () => {
    const e = {};
    const q = Number(v.quantity);
    if (v.quantity === '' || !(q >= 0)) e.quantity = 'Enter a quantity of 0 or more';
    else if (q > 100000) e.quantity = 'Quantity cannot exceed 100,000';
    if (!v.event_timestamp) e.event_timestamp = 'Required';
    else if (new Date(v.event_timestamp) > new Date(Date.now() + 10 * 60000)) e.event_timestamp = 'Cannot be in the future';
    if (v.event_type !== 'COLLECTION' && !v.facility_id) e.facility_id = v.event_type === 'TRANSPORTATION' ? 'Choose the destination facility' : 'Choose the facility';
    if (v.event_type === 'TRANSPORTATION' && user.role === 'TRANSPORTER') {
      const p = v.vehicle_number.replace(/[\s-]/g, '').toUpperCase();
      if (!VEHICLE.test(p)) e.vehicle_number = 'Vehicle number like KA05MN4821';
    }
    if (user.role === 'ADMIN' && !v.organization_id) e.organization_id = 'Choose who performed the event';
    setErr(e);
    return !Object.keys(e).length;
  };

  const submit = async () => {
    if (!validate()) return;
    setBusy(true);
    const body = { event_type: v.event_type, quantity: Number(v.quantity), event_timestamp: new Date(v.event_timestamp).toISOString(),
      unit: ['RECOVERY', 'CERTIFICATION'].includes(v.event_type) ? 'KG' : v.unit,
      facility_id: v.facility_id ? Number(v.facility_id) : null, remarks: v.remarks || null,
      vehicle_number: v.event_type === 'TRANSPORTATION' && v.vehicle_number ? v.vehicle_number : null,
      output_fraction: v.event_type === 'RECOVERY' ? v.output_fraction : null,
      organization_id: user.role === 'ADMIN' ? Number(v.organization_id) : null,
      producer_organization_id: v.event_type === 'CERTIFICATION' && v.producer_organization_id ? Number(v.producer_organization_id) : null };
    try {
      const r = await api(`/batches/${b.batch_id}/events`, { method: 'POST', body });
      toast(`${pretty(v.event_type)} recorded · batch now ${pretty(r.batch_status)}`);
      if (r.certificate) toast(`EPR certificate ${r.certificate.certificate_number} issued`);
      r.new_findings.forEach((f) => toast(`Verification flagged ${pretty(f.finding_type)} (${pretty(f.severity)}): ${f.description}`, 'error'));
      onDone();
    } catch (e) { setErr({ ...e.fields, form: e.message }); } finally { setBusy(false); }
  };

  const orgs = (meta?.organizations || []).filter((o) => o.status === 'ACTIVE' && ['COLLECTION_AGENCY', 'TRANSPORTER', 'RECYCLER'].includes(o.org_type));
  return (
    <Modal title={`Record lifecycle event · ${b.batch_id}`} onClose={onClose}
      footer={<><button onClick={onClose}>Cancel</button><button className="primary" disabled={busy} onClick={submit}>{busy ? 'Saving & verifying…' : 'Record event'}</button></>}>
      <div className="form-grid">
        <Field label="Event type"><select value={v.event_type} onChange={(e) => setV({ ...v, event_type: e.target.value, facility_id: '' })}>{types.map((t) => <option key={t} value={t}>{pretty(t)}</option>)}</select></Field>
        {user.role === 'ADMIN' && <Field label="Performed by" error={err.organization_id}><select value={v.organization_id} onChange={(e) => setV({ ...v, organization_id: e.target.value, facility_id: '' })} className={err.organization_id ? 'invalid' : ''}>
          <option value="">Choose…</option>{orgs.map((o) => <option key={o.organization_id} value={o.organization_id}>{o.org_name}</option>)}</select></Field>}
        <Field label={v.event_type === 'TRANSPORTATION' ? 'Destination facility' : 'Facility'} error={err.facility_id}>
          <select value={v.facility_id} onChange={set('facility_id')} className={err.facility_id ? 'invalid' : ''}>
            <option value="">{v.event_type === 'COLLECTION' ? 'Optional' : 'Choose…'}</option>
            {facilities.map((f) => {
              const owner = (meta?.organizations || []).find((o) => o.organization_id === f.organization_id);
              const expired = f.authorization_valid_until && new Date(f.authorization_valid_until) < new Date();
              return <option key={f.facility_id} value={f.facility_id}>{f.facility_name} ({f.authorized_material_category}){v.event_type === 'TRANSPORTATION' && owner ? ` · ${owner.org_name}` : ''}{expired ? ' · authorization expired' : ''}</option>;
            })}</select></Field>
        {v.event_type === 'TRANSPORTATION' && <p className="sub full" style={{ margin: 0 }}>Only the recycler that owns the destination facility will see this batch after dispatch.</p>}
        <Field label="When" error={err.event_timestamp}><input type="datetime-local" value={v.event_timestamp} max={nowLocal()} onChange={set('event_timestamp')} className={err.event_timestamp ? 'invalid' : ''} /></Field>
        <Field label={`Quantity (${['RECOVERY', 'CERTIFICATION'].includes(v.event_type) ? 'kg' : v.unit.toLowerCase()})`} error={err.quantity}>
          <input type="number" min="0" step="0.001" value={v.quantity} onChange={set('quantity')} className={err.quantity ? 'invalid' : ''} /></Field>
        {!['RECOVERY', 'CERTIFICATION'].includes(v.event_type) && <Field label="Unit" hint={v.unit !== b.unit ? 'Differs from the batch unit — will be flagged' : ''}>
          <select value={v.unit} onChange={set('unit')}><option value="KG">KG</option><option value="UNITS">UNITS</option></select></Field>}
        {v.event_type === 'TRANSPORTATION' && <Field label="Vehicle number" error={err.vehicle_number} hint={user.role === 'RECYCLER' ? 'Optional for internal transfers' : ''}>
          <input value={v.vehicle_number} onChange={set('vehicle_number')} maxLength={15} placeholder="KA05MN4821" className={err.vehicle_number ? 'invalid' : ''} /></Field>}
        {v.event_type === 'RECOVERY' && <Field label="Output fraction"><select value={v.output_fraction} onChange={set('output_fraction')}>{FRACTIONS.map((f) => <option key={f} value={f}>{pretty(f)}</option>)}</select></Field>}
        {v.event_type === 'CERTIFICATION' && <Field label="Issue EPR certificate to producer (optional)"><select value={v.producer_organization_id} onChange={set('producer_organization_id')}>
          <option value="">Do not issue</option>{(meta?.producers || []).map((p) => <option key={p.organization_id} value={p.organization_id}>{p.org_name}</option>)}</select></Field>}
        <Field label="Remarks" full><input value={v.remarks} onChange={set('remarks')} maxLength={500} /></Field>
        {err.form && <div className="err full">{err.form}</div>}
      </div>
      <p className="sub">After saving, the verification engine re-checks this batch (quantities, timestamps, capacity, authorization, vehicles) and raises findings automatically.</p>
    </Modal>
  );
}

function SplitForm({ b, events, onClose, onDone }) {
  const toast = useToast();
  const avail = events.filter((e) => e.event_type === 'RECEIVING' && e.unit === b.unit).reduce((s, e) => s + e.quantity, 0);
  const [rows, setRows] = useState([{ quantity: '', description: '' }, { quantity: '', description: '' }]);
  const [err, setErr] = useState('');
  const total = rows.reduce((s, r) => s + (Number(r.quantity) || 0), 0);
  const submit = async () => {
    if (rows.some((r) => !(Number(r.quantity) > 0) || r.description.trim().length < 3)) return setErr('Each child needs a quantity > 0 and a description');
    if (total > avail * 1.01) return setErr(`Children total ${fmtNum(total, 3)} exceeds the ${fmtNum(avail, 3)} received`);
    try {
      const r = await api(`/batches/${b.batch_id}/split`, { method: 'POST', body: { children: rows.map((x) => ({ quantity: Number(x.quantity), description: x.description })) } });
      toast(`Split into ${r.children.map((c) => c.batch_id).join(', ')}`);
      r.new_findings.forEach((f) => toast(`Flagged ${pretty(f.finding_type)}: ${f.description}`, 'error'));
      onDone();
    } catch (e) { setErr(e.message); }
  };
  return (
    <Modal title={`Split ${b.batch_id}`} onClose={onClose} footer={<><button onClick={onClose}>Cancel</button><button className="primary" onClick={submit}>Split batch</button></>}>
      <p className="muted">Received: <b>{fmtNum(avail, 3)} {b.unit.toLowerCase()}</b> · children total: <b>{fmtNum(total, 3)}</b>{avail - total > avail * 0.01 && total > 0 ? ` · ${fmtNum(avail - total, 3)} would be unaccounted (flagged)` : ''}</p>
      {rows.map((r, i) => (
        <div className="form-grid" key={i} style={{ marginBottom: 8 }}>
          <Field label={`Child ${i + 1} quantity`}><input type="number" min="0" step="0.001" value={r.quantity} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, quantity: e.target.value } : x)))} /></Field>
          <Field label="Description"><input value={r.description} maxLength={255} onChange={(e) => setRows(rows.map((x, j) => (j === i ? { ...x, description: e.target.value } : x)))} /></Field>
        </div>
      ))}
      <div className="row"><button className="small" disabled={rows.length >= 10} onClick={() => setRows([...rows, { quantity: '', description: '' }])}>+ Add child</button>
        {rows.length > 2 && <button className="small" onClick={() => setRows(rows.slice(0, -1))}>Remove last</button>}</div>
      {err && <div className="err" style={{ marginTop: 10 }}>{err}</div>}
    </Modal>
  );
}

function MergeForm({ b, events, onClose }) {
  const toast = useToast();
  const avail = events.filter((e) => e.event_type === 'RECEIVING' && e.unit === b.unit).reduce((s, e) => s + e.quantity, 0);
  const [others, setOthers] = useState([{ batch_id: '', quantity: '' }]);
  const [desc, setDesc] = useState(b.description);
  const [err, setErr] = useState('');
  const submit = async () => {
    const parents = [{ batch_id: b.batch_id, quantity: avail }, ...others.map((o) => ({ batch_id: o.batch_id.trim().toUpperCase(), quantity: Number(o.quantity) }))];
    if (parents.some((p) => !/^EWB-\d{2}-\d{4}$/.test(p.batch_id) || !(p.quantity > 0))) return setErr('Each batch needs an ID like EWB-26-0123 and a quantity > 0');
    try {
      const r = await api('/batches/merge', { method: 'POST', body: { parents, description: desc } });
      toast(`Merged into ${r.child.batch_id}`);
      go(`/batches/${r.child.batch_id}`);
    } catch (e) { setErr(e.message); }
  };
  return (
    <Modal title={`Merge ${b.batch_id} with other batches`} onClose={onClose} footer={<><button onClick={onClose}>Cancel</button><button className="primary" onClick={submit}>Create merged batch</button></>}>
      <p className="muted">{b.batch_id} contributes its received {fmtNum(avail, 3)} {b.unit.toLowerCase()}. Add the other received batches of the same category.</p>
      {others.map((o, i) => (
        <div className="form-grid" key={i} style={{ marginBottom: 8 }}>
          <Field label="Batch ID"><input value={o.batch_id} placeholder="EWB-26-0123" onChange={(e) => setOthers(others.map((x, j) => (j === i ? { ...x, batch_id: e.target.value } : x)))} /></Field>
          <Field label="Quantity transferred"><input type="number" min="0" step="0.001" value={o.quantity} onChange={(e) => setOthers(others.map((x, j) => (j === i ? { ...x, quantity: e.target.value } : x)))} /></Field>
        </div>
      ))}
      <button className="small" onClick={() => setOthers([...others, { batch_id: '', quantity: '' }])}>+ Add batch</button>
      <Field label="Description of merged batch"><input value={desc} maxLength={255} onChange={(e) => setDesc(e.target.value)} /></Field>
      {err && <div className="err" style={{ marginTop: 10 }}>{err}</div>}
    </Modal>
  );
}
