import React, { useState } from 'react';
import { api } from '../api.js';
import { useAuth } from '../context.js';
import { Badge, Card, Field, Loader, Modal, Pager, Table, useLoad, useToast } from '../components/ui.jsx';
import { fmtDateTime, pretty } from '../format.js';

const ROLES = ['ADMIN', 'COLLECTION_AGENCY', 'TRANSPORTER', 'RECYCLER', 'AUDITOR'];
const ROLE_ORG = { COLLECTION_AGENCY: 'COLLECTION_AGENCY', TRANSPORTER: 'TRANSPORTER', RECYCLER: 'RECYCLER', AUDITOR: 'AUDIT_FIRM' };
const STRONG = /^(?=.*[a-z])(?=.*[A-Z])(?=.*\d)(?=.*[^A-Za-z0-9]).{8,64}$/;
const EMAIL = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

export function Users() {
  const { user } = useAuth();
  const toast = useToast();
  const st = useLoad(() => api('/admin/users'));
  const [adding, setAdding] = useState(false);
  const toggle = async (u) => {
    try { await api(`/admin/users/${u.user_id}`, { method: 'PATCH', body: { is_active: !u.is_active } }); toast(`${u.full_name} ${u.is_active ? 'deactivated' : 'activated'}`); st.reload(); }
    catch (e) { toast(e.message, 'error'); }
  };
  return (
    <>
      <div className="page-head"><div><h1>Users</h1><p>Role-based access: each user has one role and belongs to at most one organization.</p></div>
        <button className="primary" onClick={() => setAdding(true)}>+ Add user</button></div>
      <Card>
        <Loader state={st}>{(rows) => (
          <Table rows={rows} rowKey={(r) => r.user_id} columns={[
            { label: 'Name', render: (r) => <><b>{r.full_name}</b><div className="sub">{r.email}</div></> },
            { label: 'Role', render: (r) => pretty(r.role) },
            { label: 'Organization', render: (r) => <>{r.org_name || <span className="sub">none</span>}{r.org_status && r.org_status !== 'ACTIVE' && <> <Badge value={r.org_status} /></>}</> },
            { label: 'Status', render: (r) => <Badge value={r.is_active ? 'ACTIVE' : 'INACTIVE'} /> },
            { label: 'Last login', render: (r) => (r.last_login_at ? fmtDateTime(r.last_login_at) : <span className="sub">never</span>) },
            { label: '', render: (r) => r.user_id !== user.user_id && <button className={`small ${r.is_active ? 'danger' : ''}`} onClick={() => toggle(r)}>{r.is_active ? 'Deactivate' : 'Activate'}</button> }]} />
        )}</Loader>
      </Card>
      {adding && <AddUser onClose={() => setAdding(false)} onDone={() => { setAdding(false); st.reload(); }} />}
    </>
  );
}

function AddUser({ onClose, onDone }) {
  const { meta } = useAuth();
  const toast = useToast();
  const [v, setV] = useState({ full_name: '', email: '', role: 'COLLECTION_AGENCY', organization_id: '', phone: '', password: '' });
  const [err, setErr] = useState({});
  const set = (k) => (e) => setV({ ...v, [k]: e.target.value });
  const orgs = (meta?.organizations || []).filter((o) => o.org_type === ROLE_ORG[v.role]);
  const submit = async () => {
    const e = {};
    if (v.full_name.trim().length < 2) e.full_name = 'Enter the full name';
    if (!EMAIL.test(v.email)) e.email = 'Enter a valid email';
    if (['COLLECTION_AGENCY', 'TRANSPORTER', 'RECYCLER'].includes(v.role) && !v.organization_id) e.organization_id = 'Required for this role';
    if (v.phone && !/^\+?[0-9 ]{10,16}$/.test(v.phone)) e.phone = '10–16 digits';
    if (!STRONG.test(v.password)) e.password = '8+ characters with upper and lower case, a digit and a symbol';
    setErr(e);
    if (Object.keys(e).length) return;
    try {
      await api('/admin/users', { method: 'POST', body: { ...v, organization_id: v.organization_id ? Number(v.organization_id) : null, phone: v.phone || null } });
      toast('User created'); onDone();
    } catch (ex) { setErr({ ...ex.fields, form: ex.message }); }
  };
  return (
    <Modal title="Add user" onClose={onClose} footer={<><button onClick={onClose}>Cancel</button><button className="primary" onClick={submit}>Create user</button></>}>
      <div className="form-grid">
        <Field label="Full name" error={err.full_name}><input value={v.full_name} maxLength={120} onChange={set('full_name')} /></Field>
        <Field label="Email" error={err.email}><input value={v.email} maxLength={120} onChange={set('email')} /></Field>
        <Field label="Role"><select value={v.role} onChange={(e) => setV({ ...v, role: e.target.value, organization_id: '' })}>{ROLES.map((r) => <option key={r} value={r}>{pretty(r)}</option>)}</select></Field>
        <Field label="Organization" error={err.organization_id}><select value={v.organization_id} onChange={set('organization_id')} disabled={v.role === 'ADMIN'}>
          <option value="">{v.role === 'AUDITOR' ? 'Independent' : v.role === 'ADMIN' ? 'Not applicable' : 'Choose…'}</option>
          {orgs.map((o) => <option key={o.organization_id} value={o.organization_id}>{o.org_name}</option>)}</select></Field>
        <Field label="Phone" error={err.phone}><input value={v.phone} maxLength={16} onChange={set('phone')} placeholder="+91 98450 12345" /></Field>
        <Field label="Temporary password" error={err.password}><input type="password" value={v.password} maxLength={64} autoComplete="new-password" onChange={set('password')} /></Field>
        {err.form && <div className="err full">{err.form}</div>}
      </div>
    </Modal>
  );
}

export function AuditLog() {
  const [f, setF] = useState({ action: '', page: 1 });
  const st = useLoad(() => api(`/admin/audit?page=${f.page}&size=50${f.action ? `&action=${f.action}` : ''}`), [f.action, f.page]);
  const [view, setView] = useState(null);
  return (
    <>
      <div className="page-head"><div><h1>Audit log</h1><p>Every user and system action, with before/after values. Written by the API on every change.</p></div></div>
      <Card>
        <Loader state={st}>{(d) => (<>
          <div className="toolbar">
            <select value={f.action} onChange={(e) => setF({ action: e.target.value, page: 1 })} aria-label="Action"><option value="">All actions</option>{d.actions.map((a) => <option key={a} value={a}>{pretty(a)}</option>)}</select>
          </div>
          <Table rows={d.items} rowKey={(r) => r.log_id} onRow={(r) => (r.old_value || r.new_value) && setView(r)} columns={[
            { label: 'When', render: (r) => fmtDateTime(r.logged_at) }, { label: 'Who', render: (r) => r.full_name || <span className="sub">system</span> },
            { label: 'Action', render: (r) => <b>{pretty(r.action)}</b> }, { label: 'Entity', render: (r) => `${pretty(r.entity_type)}${r.entity_id ? ` #${r.entity_id}` : ''}` },
            { label: 'Change', render: (r) => <code className="sub">{(r.new_value ? (typeof r.new_value === 'string' ? r.new_value : JSON.stringify(r.new_value)) : '').slice(0, 80)}</code> },
            { label: 'IP', render: (r) => <span className="sub">{r.ip_address || '—'}</span> }]} />
          <Pager page={d.page} size={d.size} total={d.total} onPage={(p) => setF({ ...f, page: p })} />
        </>)}</Loader>
      </Card>
      {view && <Modal title={`${pretty(view.action)} · ${pretty(view.entity_type)} ${view.entity_id || ''}`} onClose={() => setView(null)}>
        <div className="grid g2">
          <div><h3>Before</h3><pre className="mono" style={{ whiteSpace: 'pre-wrap' }}>{fmtJson(view.old_value)}</pre></div>
          <div><h3>After</h3><pre className="mono" style={{ whiteSpace: 'pre-wrap' }}>{fmtJson(view.new_value)}</pre></div>
        </div>
      </Modal>}
    </>
  );
}

const fmtJson = (v) => { if (!v) return '—'; try { return JSON.stringify(typeof v === 'string' ? JSON.parse(v) : v, null, 2); } catch { return String(v); } };
