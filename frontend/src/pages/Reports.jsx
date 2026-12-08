import React, { useState } from 'react';
import { api, download } from '../api.js';
import { Card, Loader, Table, useLoad, useToast } from '../components/ui.jsx';
import { fmtDateTime, pretty } from '../format.js';

const show = (v) => {
  if (v === null || v === undefined) return '—';
  if (typeof v === 'number') return Number.isInteger(v) ? v.toLocaleString('en-IN') : v.toLocaleString('en-IN', { maximumFractionDigits: 3 });
  if (typeof v === 'string' && /^\d{4}-\d{2}-\d{2}T/.test(v)) return fmtDateTime(v);
  return String(v);
};

export default function Reports() {
  const toast = useToast();
  const list = useLoad(() => api('/reports'));
  const [key, setKey] = useState('stage_discrepancies');
  const rep = useLoad(() => api(`/reports/${key}`), [key]);
  const [showSql, setShowSql] = useState(false);
  return (
    <>
      <div className="page-head"><div><h1>Reports</h1><p>Named SQL reports over the relational database. Each one can be exported as CSV.</p></div></div>
      <div className="grid" style={{ gridTemplateColumns: '280px 1fr' }}>
        <Card title="Reports">
          <Loader state={list}>{(rs) => (
            <div className="grid" style={{ gap: 2 }}>
              {Object.entries(rs.reduce((g, r) => ({ ...g, [r.module]: [...(g[r.module] || []), r] }), {})).map(([mod, items]) => (
                <div key={mod}>
                  <h3 style={{ marginTop: 10 }}>{mod}</h3>
                  {items.map((r) => (
                    <button key={r.key} onClick={() => setKey(r.key)} style={{ width: '100%', justifyContent: 'flex-start', whiteSpace: 'normal', textAlign: 'left',
                      border: 'none', background: key === r.key ? '#e6effb' : 'none', color: key === r.key ? '#1c5cab' : undefined }}>{r.title}</button>))}
                </div>))}
            </div>)}</Loader>
        </Card>
        <Card title={rep.data?.title || pretty(key)} sub={rep.data ? `${rep.data.total_rows} row(s)` : ''}
          actions={<><button className="small" onClick={() => setShowSql(!showSql)}>{showSql ? 'Hide SQL' : 'Show SQL'}</button>
            <button className="small primary" onClick={() => download(`/reports/${key}?format=csv`, `${key}.csv`).catch((e) => toast(e.message, 'error'))}>Export CSV</button></>}>
          <Loader state={rep}>{(r) => (<>
            {showSql && <pre className="mono" style={{ whiteSpace: 'pre-wrap', background: '#f3f2ee', padding: 10, borderRadius: 8 }}>{r.sql}</pre>}
            <Table rows={r.rows} empty="No rows — nothing to report" columns={r.columns.map((c) => ({ label: pretty(c), key: c, num: typeof r.rows[0]?.[c] === 'number', render: (x) => show(x[c]) }))} />
          </>)}</Loader>
        </Card>
      </div>
    </>
  );
}
