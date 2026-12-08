import React, { useState } from 'react';
import { api } from '../api.js';
import { Badge, Card, Table, useToast } from '../components/ui.jsx';
import { pretty } from '../format.js';

const RULES = [
  ['Quantity reconciliation', 'Collection → transport → receiving totals per stage, 1% tolerance, gains and losses'],
  ['Missing stages & unit checks', 'Receiving without transport; events recorded in a different unit than the batch'],
  ['Timestamps', 'Receiving before departure, future-dated events, collection long before registration'],
  ['Overdue stages', 'In transit > 3 days, received but unprocessed beyond the expected lifecycle'],
  ['Mass balance', 'Processing input vs recovered fractions + residue, 2% tolerance; outputs exceeding input'],
  ['Batch lineage', 'Split totals vs parent, merges transferring more than available, relationship cycles'],
  ['Facility capacity & authorization', 'Monthly receipts vs registered capacity; material category; authorization expiry'],
  ['Stakeholder status', 'Batches created by suspended organizations'],
  ['EPR certificates', 'Over-claims, re-claims across batches, double submissions, expired/revoked certificates, reused numbers'],
  ['Evidence', 'Missing documents after 48 h, same file on several batches, OCR-reviewed value vs recorded quantity'],
  ['Evidence integrity (optional)', 'Recompute SHA-256 of every stored file in MongoDB and compare with MySQL'],
  ['Vehicles', 'Same vehicle on two overlapping trips'],
];

export default function Verification() {
  const toast = useToast();
  const [integrity, setIntegrity] = useState(true);
  const [busy, setBusy] = useState(false);
  const [res, setRes] = useState(null);
  const run = async () => {
    setBusy(true);
    try { const r = await api('/verification/run', { method: 'POST', body: { integrity } }); setRes(r); toast(`Checked ${r.batches_checked} batches · ${r.new_findings.length} new finding(s)`); }
    catch (e) { toast(e.message, 'error'); } finally { setBusy(false); }
  };
  return (
    <>
      <div className="page-head">
        <div><h1>Verification engine</h1><p>The same rules run automatically after every event, upload, review and claim. Run them across all records here (for example as a nightly job).</p></div>
        <div className="row">
          <label className="field inline"><input type="checkbox" checked={integrity} onChange={(e) => setIntegrity(e.target.checked)} /> Include SHA-256 integrity check</label>
          <button className="primary" disabled={busy} onClick={run}>{busy ? 'Running…' : 'Run full verification'}</button>
        </div>
      </div>
      <div className="grid g2">
        <Card title="Rules"><Table rows={RULES} rowKey={(r) => r[0]} columns={[{ label: 'Rule', render: (r) => <b>{r[0]}</b> }, { label: 'What it checks', render: (r) => <span className="muted">{r[1]}</span> }]} /></Card>
        <Card title="Last run">
          {!res ? <div className="empty">Not run in this session yet.</div> : (<>
            <p>Checked <b>{res.batches_checked}</b> batches. New findings: <b>{res.new_findings.length}</b>{res.new_findings.length === 0 ? ' — existing findings already cover every discrepancy (rules are idempotent).' : ''}</p>
            <Table rows={res.new_findings} rowKey={(f) => f.finding_id} empty="" columns={[
              { label: 'Batch', render: (f) => <a href={`#/batches/${f.batch_id}`}>{f.batch_id}</a> }, { label: 'Type', render: (f) => pretty(f.finding_type) },
              { label: 'Severity', render: (f) => <Badge value={f.severity} /> }, { label: 'Description', render: (f) => <span className="muted">{f.description}</span> }]} />
          </>)}
        </Card>
      </div>
    </>
  );
}
