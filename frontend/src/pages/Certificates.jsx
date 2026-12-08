import React, { useState } from 'react';
import { api } from '../api.js';
import { isStaff, useAuth } from '../context.js';
import { Badge, Card, Field, KV, Loader, MiniBar, Modal, Pager, Table, useLoad, useToast } from '../components/ui.jsx';
import { fmtDate, fmtDateTime, fmtNum, pretty } from '../format.js';

export default function Certificates() {
  const { user } = useAuth();
  const [f, setF] = useState({ status: '', q: '', page: 1 });
  const [open, setOpen] = useState(null);
  const qs = new URLSearchParams(Object.entries(f).filter(([, v]) => v)).toString();
  const st = useLoad(() => api(`/certificates?${qs}&size=25`), [qs]);
  return (
    <>
      <div className="page-head"><div><h1>EPR certificates</h1><p>Certificates issued by recyclers to producers and the batch claims made against them. Duplicate claims are kept for investigation, not deleted.</p></div></div>
      <Card>
        <div className="toolbar">
          <input placeholder="Certificate number…" value={f.q} maxLength={40} onChange={(e) => setF({ ...f, q: e.target.value, page: 1 })} aria-label="Search certificate" />
          <select value={f.status} onChange={(e) => setF({ ...f, status: e.target.value, page: 1 })} aria-label="Status"><option value="">All statuses</option>
            {['ACTIVE', 'FULLY_CLAIMED', 'EXPIRED', 'REVOKED'].map((s) => <option key={s} value={s}>{pretty(s)}</option>)}</select>
        </div>
        <Loader state={st}>{(d) => (<>
          <Table rows={d.items} rowKey={(r) => r.certificate_id} onRow={(r) => setOpen(r.certificate_id)} columns={[
            { label: 'Certificate', render: (r) => <b>{r.certificate_number}</b> }, { label: 'Issuer', key: 'issuer' }, { label: 'Producer', key: 'producer' },
            { label: 'Category', key: 'material_category' }, { label: 'Certified', num: true, render: (r) => `${fmtNum(r.certified_quantity, 3)} kg` },
            { label: 'Claimed', render: (r) => <div className="row" style={{ gap: 8 }}><MiniBar value={r.claimed_quantity} max={r.certified_quantity}
              tone={r.claimed_quantity > r.certified_quantity ? '#d03b3b' : undefined} /><span className="sub">{fmtNum(r.claimed_quantity, 0)} · {r.claims} claim(s)</span></div> },
            { label: 'Issued', render: (r) => fmtDate(r.issue_date) }, { label: 'Expires', render: (r) => fmtDate(r.expiry_date) },
            { label: 'Status', render: (r) => <Badge value={r.status} /> }]} />
          <Pager page={d.page} size={d.size} total={d.total} onPage={(p) => setF({ ...f, page: p })} />
        </>)}</Loader>
      </Card>
      {open && <CertModal id={open} staff={isStaff(user)} onClose={() => { setOpen(null); st.reload(); }} />}
    </>
  );
}

function CertModal({ id, staff, onClose }) {
  const toast = useToast();
  const st = useLoad(() => api(`/certificates/${id}`), [id]);
  const [v, setV] = useState({ batch_id: '', claimed_quantity: '' });
  const [err, setErr] = useState('');
  const submit = async () => {
    const bid = v.batch_id.trim().toUpperCase();
    if (!/^EWB-\d{2}-\d{4}$/.test(bid)) return setErr('Batch ID like EWB-26-0123');
    if (!(Number(v.claimed_quantity) > 0)) return setErr('Claimed quantity must be greater than 0');
    try {
      const r = await api('/claims', { method: 'POST', body: { certificate_id: id, batch_id: bid, claimed_quantity: Number(v.claimed_quantity) } });
      toast(`Claim ${pretty(r.claim.claim_status)}${r.reason ? `: ${r.reason}` : ''}`, r.claim.claim_status === 'ACCEPTED' ? 'info' : 'error');
      r.new_findings.forEach((f) => toast(`Flagged ${pretty(f.finding_type)}`, 'error'));
      st.reload(); setV({ batch_id: '', claimed_quantity: '' }); setErr('');
    } catch (e) { setErr(e.message); }
  };
  return (
    <Modal wide title="EPR certificate" onClose={onClose}>
      <Loader state={st}>{(c) => (
        <div className="grid g2">
          <div>
            <KV items={[['Number', <b key="n">{c.certificate_number}</b>], ['Issuer', c.issuer], ['Producer', c.producer || '—'], ['Category', c.material_category],
              ['Certified', `${fmtNum(c.certified_quantity, 3)} kg`], ['Valid', `${fmtDate(c.issue_date)} – ${fmtDate(c.expiry_date)}`], ['Status', <Badge key="s" value={c.status} />]]} />
            {staff && (
              <div className="card" style={{ marginTop: 14, boxShadow: 'none' }}>
                <h3>Record a claim</h3>
                <div className="form-grid">
                  <Field label="Batch ID"><input value={v.batch_id} placeholder="EWB-26-0123" onChange={(e) => setV({ ...v, batch_id: e.target.value })} /></Field>
                  <Field label="Claimed quantity (kg)"><input type="number" min="0" step="0.001" value={v.claimed_quantity} onChange={(e) => setV({ ...v, claimed_quantity: e.target.value })} /></Field>
                </div>
                <button style={{ marginTop: 10 }} onClick={submit}>Submit claim</button>
                <p className="sub">Expired or revoked certificates are rejected. Claims beyond the certified quantity are flagged and kept.</p>
                {err && <div className="err">{err}</div>}
              </div>
            )}
          </div>
          <div>
            <h3>Claims</h3>
            <Table rows={c.claims} rowKey={(r) => r.claim_id} empty="No claims yet" columns={[
              { label: 'Batch', render: (r) => <a href={`#/batches/${r.batch_id}`} onClick={onClose}>{r.batch_id}</a> },
              { label: 'Quantity', num: true, render: (r) => fmtNum(r.claimed_quantity, 3) }, { label: 'Date', render: (r) => fmtDateTime(r.claim_date) },
              { label: 'Status', render: (r) => <Badge value={r.claim_status} /> }, { label: 'Remarks', render: (r) => <span className="sub">{r.remarks || ''}</span> }]} />
          </div>
        </div>
      )}</Loader>
    </Modal>
  );
}
