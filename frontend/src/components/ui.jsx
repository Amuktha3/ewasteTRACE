import React, { createContext, useCallback, useContext, useEffect, useState } from 'react';
import { pretty, fmtNum } from '../format.js';

// ---------------------------------------------------------------- toasts
const ToastCtx = createContext(() => {});
export function ToastProvider({ children }) {
  const [items, setItems] = useState([]);
  const push = useCallback((text, kind = 'info') => {
    const id = Math.random();
    setItems((xs) => [...xs, { id, text, kind }]);
    setTimeout(() => setItems((xs) => xs.filter((x) => x.id !== id)), kind === 'error' ? 6000 : 3500);
  }, []);
  return (
    <ToastCtx.Provider value={push}>
      {children}
      <div className="toasts" role="status" aria-live="polite">
        {items.map((t) => <div key={t.id} className={`toast ${t.kind}`}>{t.text}</div>)}
      </div>
    </ToastCtx.Provider>
  );
}
export const useToast = () => useContext(ToastCtx);

// ---------------------------------------------------------------- data loading
export function useLoad(fn, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const [tick, setTick] = useState(0);
  useEffect(() => {
    let live = true;
    setState((s) => ({ ...s, loading: true }));
    fn().then((data) => live && setState({ data, error: null, loading: false }))
      .catch((error) => live && setState({ data: null, error, loading: false }));
    return () => { live = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);
  return { ...state, reload: () => setTick((t) => t + 1) };
}

export function Loader({ state, children }) {
  if (state.loading && !state.data) return <div className="empty">Loading…</div>;
  if (state.error) return <div className="empty err">{state.error.message}</div>;
  return children(state.data);
}

// ---------------------------------------------------------------- building blocks
export const Card = ({ title, sub, actions, children, className = '' }) => (
  <section className={`card ${className}`}>
    {(title || actions) && (
      <div className="card-head">
        <div><h2>{title}</h2>{sub && <div className="sub">{sub}</div>}</div>
        {actions && <div className="row">{actions}</div>}
      </div>
    )}
    {children}
  </section>
);

export const Stat = ({ label, value, hint }) => (
  <div className="card stat"><div className="label">{label}</div><div className="value">{value}</div>{hint && <div className="hint">{hint}</div>}</div>
);

const TONE = {
  // severity / risk
  LOW: 'neutral', MEDIUM: 'warning', HIGH: 'serious', CRITICAL: 'critical', URGENT: 'critical',
  // finding status
  OPEN: 'critical', UNDER_INVESTIGATION: 'warning', ESCALATED: 'serious', RESOLVED: 'good', DISMISSED: 'neutral',
  // batch status
  CREATED: 'neutral', COLLECTED: 'info', IN_TRANSIT: 'info', RECEIVED: 'info', PROCESSING: 'info', PROCESSED: 'info',
  CERTIFIED: 'good', ON_HOLD: 'serious', SPLIT: 'neutral', MERGED: 'neutral', REJECTED: 'neutral', CLOSED: 'neutral',
  // evidence / claims / recommendations / investigations
  MATCH: 'good', MISMATCH: 'critical', NOT_CHECKED: 'neutral', REVIEWED: 'good', EXTRACTED: 'warning', PENDING: 'warning',
  FAILED: 'serious', NOT_APPLICABLE: 'neutral', ACCEPTED: 'good', FLAGGED: 'serious', IMPLEMENTED: 'good', EXPIRED: 'neutral',
  ACTIVE: 'good', REVOKED: 'critical', FULLY_CLAIMED: 'info', SUSPENDED: 'serious', INACTIVE: 'neutral',
  ASSIGNED: 'info', IN_PROGRESS: 'warning', AWAITING_EVIDENCE: 'warning', REASSIGNED: 'neutral',
};
export const Badge = ({ value, tone }) => (value ? <span className={`badge b-${tone || TONE[value] || 'neutral'}`}>{pretty(value)}</span> : <span className="muted">—</span>);

export function RiskBadge({ score }) {
  if (score === null || score === undefined) return <span className="muted">not scored</span>;
  const c = score >= 0.85 ? 'CRITICAL' : score >= 0.65 ? 'HIGH' : score >= 0.35 ? 'MEDIUM' : 'LOW';
  return <span className={`badge b-${TONE[c]}`}>{pretty(c)} · {(Math.floor(score * 100) / 100).toFixed(2)}</span>;
}

export function Table({ columns, rows, onRow, empty = 'Nothing to show', rowKey }) {
  if (!rows || rows.length === 0) return <div className="empty">{empty}</div>;
  return (
    <div className="table-wrap">
      <table>
        <thead><tr>{columns.map((c) => <th key={c.key || c.label} className={c.num ? 'num' : ''}>{c.label}</th>)}</tr></thead>
        <tbody>
          {rows.map((r, i) => (
            <tr key={rowKey ? rowKey(r) : i} className={onRow ? 'click' : ''} onClick={onRow ? () => onRow(r) : undefined}>
              {columns.map((c) => <td key={c.key || c.label} className={c.num ? 'num' : ''}>{c.render ? c.render(r) : r[c.key] ?? '—'}</td>)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function Pager({ page, size, total, onPage }) {
  const pages = Math.max(1, Math.ceil(total / size));
  return (
    <div className="pager">
      <span>{fmtNum(total, 0)} records · page {page} of {pages}</span>
      <button className="small" disabled={page <= 1} onClick={() => onPage(page - 1)}>Previous</button>
      <button className="small" disabled={page >= pages} onClick={() => onPage(page + 1)}>Next</button>
    </div>
  );
}

export function Modal({ title, onClose, children, footer, wide }) {
  useEffect(() => {
    const k = (e) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', k);
    return () => window.removeEventListener('keydown', k);
  }, [onClose]);
  return (
    <div className="overlay" onMouseDown={(e) => e.target === e.currentTarget && onClose()}>
      <div className={`modal ${wide ? 'wide' : ''}`} role="dialog" aria-modal="true" aria-label={title}>
        <div className="modal-head"><h2>{title}</h2><button className="small" onClick={onClose} aria-label="Close">✕</button></div>
        {children}
        {footer && <div className="modal-foot">{footer}</div>}
      </div>
    </div>
  );
}

export function Field({ label, error, children, full, hint }) {
  return (
    <label className={`field ${full ? 'full' : ''}`}>
      <span>{label}</span>
      {children}
      {hint && !error && <span className="sub">{hint}</span>}
      {error && <span className="err">{error}</span>}
    </label>
  );
}

export function Tabs({ tabs, value, onChange }) {
  return (
    <div className="tabs" role="tablist">
      {tabs.map((t) => (
        <button key={t.key} role="tab" aria-selected={value === t.key} className={value === t.key ? 'on' : ''} onClick={() => onChange(t.key)}>
          {t.label}{t.count !== undefined && <span className="sub"> ({t.count})</span>}
        </button>
      ))}
    </div>
  );
}

export function KV({ items }) {
  return <dl className="kv">{items.filter(Boolean).map(([k, v]) => <React.Fragment key={k}><dt>{k}</dt><dd>{v}</dd></React.Fragment>)}</dl>;
}

export function MiniBar({ value, max = 100, tone }) {
  const w = Math.max(0, Math.min(100, (value / max) * 100));
  return <div className="bar-mini"><span style={{ width: `${w}%`, background: tone }} /></div>;
}
