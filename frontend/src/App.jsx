import React, { useEffect, useMemo, useState } from 'react';
import { AuthCtx, useAuth, isStaff, go } from './context.js';
import { api, session, setUnauthorizedHandler } from './api.js';
import { ToastProvider } from './components/ui.jsx';
import Login from './pages/Login.jsx';
import Dashboard from './pages/Dashboard.jsx';
import Batches from './pages/Batches.jsx';
import BatchDetail from './pages/BatchDetail.jsx';
import Findings from './pages/Findings.jsx';
import Recommendations from './pages/Recommendations.jsx';
import Certificates from './pages/Certificates.jsx';
import Risk from './pages/Risk.jsx';
import Verification from './pages/Verification.jsx';
import Reports from './pages/Reports.jsx';
import { Users, AuditLog } from './pages/Admin.jsx';

// ---------------------------------------------------------------- tiny hash router
function useRoute() {
  const read = () => window.location.hash.replace(/^#/, '') || '/';
  const [path, setPath] = useState(read);
  useEffect(() => {
    const f = () => { setPath(read()); window.scrollTo(0, 0); };
    window.addEventListener('hashchange', f);
    return () => window.removeEventListener('hashchange', f);
  }, []);
  return path;
}

const NAV = [
  { group: 'Overview' },
  { path: '/', label: 'Dashboard', icon: '◧', roles: ['ADMIN', 'AUDITOR'] },
  { path: '/batches', label: 'Batches', icon: '▤' },
  { group: 'Verify & investigate' },
  { path: '/findings', label: 'Findings', icon: '⚑' },
  { path: '/verification', label: 'Verification engine', icon: '✓', roles: ['ADMIN', 'AUDITOR'] },
  { path: '/certificates', label: 'EPR certificates', icon: '◎' },
  { group: 'Decide' },
  { path: '/risk', label: 'Risk & ML', icon: '◔', roles: ['ADMIN', 'AUDITOR'] },
  { path: '/recommendations', label: 'Recommendations', icon: '➜' },
  { path: '/reports', label: 'Reports', icon: '☰', roles: ['ADMIN', 'AUDITOR'] },
  { group: 'Administration', roles: ['ADMIN', 'AUDITOR'] },
  { path: '/admin/users', label: 'Users', icon: '☺', roles: ['ADMIN'] },
  { path: '/admin/audit', label: 'Audit log', icon: '⌚', roles: ['ADMIN', 'AUDITOR'] },
];

function Shell({ path, children }) {
  const { user, logout } = useAuth();
  const items = NAV.filter((n) => !n.roles || n.roles.includes(user.role));
  const active = (p) => (p === '/' ? path === '/' : path === p || path.startsWith(`${p}/`));
  return (
    <div className="app">
      <aside className="sidebar">
        <div className="brand">
          <svg width="28" height="28" viewBox="0 0 32 32" aria-hidden="true"><rect width="32" height="32" rx="8" fill="#2a78d6" />
            <path d="M9 22V10h10M9 16h8M9 22h10" stroke="white" strokeWidth="3" fill="none" strokeLinecap="round" /></svg>
          <div>E-WasteTrace<small>Lifecycle verification</small></div>
        </div>
        <nav className="nav">
          {items.map((n, i) => (n.group
            ? <div key={i} className="group">{n.group}</div>
            : <a key={n.path} href={`#${n.path}`} className={active(n.path) ? 'active' : ''}><span aria-hidden="true">{n.icon}</span>{n.label}</a>))}
        </nav>
        <div className="whoami">
          <b>{user.full_name}</b>
          {user.role.replace('_', ' ').toLowerCase()}{user.org_name ? ` · ${user.org_name}` : ''}
          <div style={{ marginTop: 8 }}><button className="small" onClick={logout}>Sign out</button></div>
        </div>
      </aside>
      <main className="main">{children}</main>
    </div>
  );
}

function Router({ path }) {
  const { user } = useAuth();
  const staff = isStaff(user);
  const m = path.match(/^\/batches\/(EWB-\d{2}-\d{4})/);
  if (m) return <BatchDetail id={m[1]} />;
  switch (path.split('?')[0]) {
    case '/': return staff ? <Dashboard /> : <Batches />;
    case '/batches': return <Batches />;
    case '/findings': return <Findings />;
    case '/recommendations': return <Recommendations />;
    case '/certificates': return <Certificates />;
    case '/risk': return staff ? <Risk /> : <Forbidden />;
    case '/verification': return staff ? <Verification /> : <Forbidden />;
    case '/reports': return staff ? <Reports /> : <Forbidden />;
    case '/admin/users': return user.role === 'ADMIN' ? <Users /> : <Forbidden />;
    case '/admin/audit': return staff ? <AuditLog /> : <Forbidden />;
    default: return <div className="empty">Page not found. <a href="#/">Go home</a></div>;
  }
}
const Forbidden = () => <div className="empty">Your role does not have access to this page.</div>;

export default function App() {
  const [user, setUser] = useState(session.user);
  const [meta, setMeta] = useState(null);
  const path = useRoute();

  const logout = () => { session.clear(); setUser(null); setMeta(null); go('/'); };
  useEffect(() => { setUnauthorizedHandler(logout); }, []);
  useEffect(() => {
    if (!user) return;
    api('/meta').then(setMeta).catch(() => {});
  }, [user]);

  const ctx = useMemo(() => ({
    user, meta, logout,
    login: (token, u) => { session.set(token, u); setUser(u); go('/'); },
  }), [user, meta]);

  return (
    <ToastProvider>
      <AuthCtx.Provider value={ctx}>
        {!user ? <Login /> : <Shell path={path}>{meta ? <Router path={path} /> : <div className="empty">Loading…</div>}</Shell>}
      </AuthCtx.Provider>
    </ToastProvider>
  );
}
