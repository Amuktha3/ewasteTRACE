import React, { useState } from 'react';
import { api } from '../api.js';
import { isStaff, useAuth } from '../context.js';
import { Badge, Card, Loader, Pager, Table, useLoad, useToast } from '../components/ui.jsx';
import { fmtDate, pretty } from '../format.js';

export default function Recommendations() {
  const { user } = useAuth();
  const toast = useToast();
  const [f, setF] = useState({ status: 'PENDING', page: 1 });
  const st = useLoad(() => api(`/recommendations?status=${f.status}&page=${f.page}&size=25`), [f.status, f.page]);
  const act = async (r, status) => {
    try { await api(`/recommendations/${r.recommendation_id}`, { method: 'PUT', body: { status } }); toast(`Recommendation ${status.toLowerCase()}`); st.reload(); }
    catch (e) { toast(e.message, 'error'); }
  };
  return (
    <>
      <div className="page-head"><div><h1>Recommendations</h1><p>Suggested next actions from the verification rules and the risk model. People decide; the system suggests.</p></div></div>
      <Card>
        <div className="toolbar">
          {['PENDING', 'ACCEPTED', 'IMPLEMENTED', 'REJECTED', 'EXPIRED', 'ALL'].map((s) => (
            <button key={s} className={f.status === s ? 'primary small' : 'small'} onClick={() => setF({ status: s, page: 1 })}>{pretty(s)}</button>))}
        </div>
        <Loader state={st}>{(d) => (<>
          <Table rows={d.items} rowKey={(r) => r.recommendation_id} empty="Nothing here" columns={[
            { label: 'Priority', render: (r) => <Badge value={r.priority} /> },
            { label: 'Batch', render: (r) => <a href={`#/batches/${r.batch_id}`}>{r.batch_id}</a> },
            { label: 'Action', render: (r) => <b>{pretty(r.recommendation_type)}</b> },
            { label: 'Recommendation', render: (r) => <>{r.description}{r.suggested_facility && <div className="sub">Suggested facility: {r.suggested_facility}</div>}</> },
            { label: 'Because of', render: (r) => (r.finding_type ? pretty(r.finding_type) : <span className="sub">risk score</span>) },
            { label: 'Created', render: (r) => <>{fmtDate(r.created_at)}<div className="sub">{pretty(r.source)}</div></> },
            { label: 'Status', render: (r) => <Badge value={r.status} /> },
            { label: '', render: (r) => isStaff(user) && (
              <div className="row">
                {r.status === 'PENDING' && <><button className="small" onClick={() => act(r, 'ACCEPTED')}>Accept</button><button className="small" onClick={() => act(r, 'REJECTED')}>Reject</button></>}
                {r.status === 'ACCEPTED' && <button className="small" onClick={() => act(r, 'IMPLEMENTED')}>Implemented</button>}
              </div>) }]} />
          <Pager page={d.page} size={d.size} total={d.total} onPage={(p) => setF({ ...f, page: p })} />
        </>)}</Loader>
      </Card>
    </>
  );
}
