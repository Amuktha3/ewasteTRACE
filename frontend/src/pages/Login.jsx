import React, { useEffect, useState } from 'react';
import { api } from '../api.js';
import { useAuth } from '../context.js';

const DEMO = [
  ['Admin', 'priya.raghavan@ewastetrace.in'],
  ['Auditor', 'nandini.rao@sterlingaudit.in'],
  ['Collection agency', 'anand.kumar@greenloop.in'],
  ['Transporter', 'ravi.teja@swifthaul.in'],
  ['Recycler', 'deepa.iyer@ecoreclaim.in'],
];
const EMAIL = /^[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}$/;

export default function Login() {
  const { login } = useAuth();
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [health, setHealth] = useState(null);
  useEffect(() => {
    api('/health').then((h) => setHealth({ ok: h.ok, text: h.message })).catch((e) => setHealth({ ok: false, text: e.message }));
  }, []);

  const submit = async (e) => {
    e.preventDefault();
    if (!EMAIL.test(email)) return setError('Enter a valid email address');
    if (!password) return setError('Enter your password');
    setBusy(true); setError('');
    try {
      const r = await api('/auth/login', { method: 'POST', body: { email: email.trim(), password } });
      login(r.access_token, r.user);
    } catch (err) {
      setError(err.message);
    } finally { setBusy(false); }
  };

  return (
    <div className="login">
      <div className="login-art">
        <div className="brand" style={{ padding: 0 }}>E-WasteTrace</div>
        <div>
          <h1>Trace every kilogram of e-waste from collection to certification.</h1>
          <p style={{ color: '#c9d7ea', maxWidth: 460, lineHeight: 1.6 }}>
            Lifecycle records from collectors, transporters and recyclers in one place, verified automatically,
            with an investigation trail when the numbers do not add up.
          </p>
          <div>{['Track', 'Verify', 'Investigate', 'Analyze', 'Predict', 'Recommend'].map((x) => <span key={x} className="pill">{x}</span>)}</div>
        </div>
        <div style={{ fontSize: 12, color: '#9fb2cc' }}>DBMS Lab project · MySQL + MongoDB · FastAPI · React</div>
      </div>
      <div className="login-form">
        <form onSubmit={submit} noValidate>
          <div><h1>Sign in</h1><p className="muted">Use your organization account.</p></div>
          <label className="field"><span>Email</span>
            <input type="email" autoComplete="username" value={email} onChange={(e) => setEmail(e.target.value)} maxLength={120} required />
          </label>
          <label className="field"><span>Password</span>
            <input type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} maxLength={128} required />
          </label>
          {health && <div className={health.ok ? 'sub' : 'err'} role="status">{health.ok ? '● ' : '⚠ '}{health.text}</div>}
          {error && <div className="err" role="alert">{error}</div>}
          <button className="primary" disabled={busy} type="submit">{busy ? 'Signing in…' : 'Sign in'}</button>
          <div className="demo-users">
            Demo accounts (password <code>Demo@1234</code>):<br />
            {DEMO.map(([role, mail]) => (
              <button key={mail} type="button" className="small" onClick={() => { setEmail(mail); setPassword('Demo@1234'); }}>{role}</button>
            ))}
          </div>
        </form>
      </div>
    </div>
  );
}
