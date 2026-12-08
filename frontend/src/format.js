export const fmtNum = (v, d = 1) => (v === null || v === undefined || v === '' ? '—'
  : Number(v).toLocaleString('en-IN', { maximumFractionDigits: d }));
export const fmtKg = (v) => (v === null || v === undefined ? '—' : `${fmtNum(v, 1)} kg`);
export const fmtTonnes = (v) => (v === null || v === undefined ? '—' : `${fmtNum(Number(v) / 1000, 1)} t`);
export const fmtDate = (v) => (v ? new Date(v).toLocaleDateString('en-IN', { day: '2-digit', month: 'short', year: 'numeric' }) : '—');
export const fmtDateTime = (v) => (v ? new Date(v).toLocaleString('en-IN', { day: '2-digit', month: 'short', year: 'numeric', hour: '2-digit', minute: '2-digit' }) : '—');
export const pretty = (s) => (s ? String(s).replace(/_/g, ' ').toLowerCase().replace(/^\w/, (c) => c.toUpperCase()) : '—');
export const pct = (v, d = 1) => (v === null || v === undefined ? '—' : `${Number(v).toFixed(d)}%`);
export const riskCategory = (s) => (s === null || s === undefined ? null : s >= 0.85 ? 'CRITICAL' : s >= 0.65 ? 'HIGH' : s >= 0.35 ? 'MEDIUM' : 'LOW');
// local "now" for <input type="datetime-local">
export const nowLocal = () => {
  const d = new Date(); d.setSeconds(0, 0);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000).toISOString().slice(0, 16);
};
