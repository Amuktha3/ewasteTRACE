import React, { useState } from 'react';
import { api, ApiError } from '../api.js';
import { go } from '../context.js';
import { Badge, Card, KV, Loader, RiskBadge, Table, useLoad, useToast } from '../components/ui.jsx';
import { ChartView } from '../components/Chart.jsx';
import { fmtDateTime, fmtNum, pct } from '../format.js';

export default function Risk() {
  const toast = useToast();
  const model = useLoad(() => api('/ml/model').catch((e) => { if (e instanceof ApiError && e.status === 404) return null; throw e; }));
  const top = useLoad(() => api('/reports/latest_risk'));
  const [busy, setBusy] = useState('');
  const run = async (what) => {
    setBusy(what);
    try {
      if (what === 'train') { const r = await api('/ml/train', { method: 'POST' }); toast(`Model ${r.version} trained · risk AUC ${r.risk.roc_auc}`); model.reload(); }
      else { const r = await api('/ml/score', { method: 'POST', body: {} }); toast(`Scored ${r.scored} active batches`); top.reload(); }
    } catch (e) { toast(e.message, 'error'); } finally { setBusy(''); }
  };
  return (
    <>
      <div className="page-head">
        <div><h1>Risk & ML</h1><p>Two Random Forest models trained on the lifecycle history: discrepancy risk and processing delay.</p></div>
        <div className="row">
          <button disabled={!!busy} onClick={() => run('train')}>{busy === 'train' ? 'Training…' : 'Retrain models'}</button>
          <button className="primary" disabled={!!busy} onClick={() => run('score')}>{busy === 'score' ? 'Scoring…' : 'Score all active batches'}</button>
        </div>
      </div>
      <Loader state={model}>{(m) => (m ? (
        <div className="grid g2" style={{ marginBottom: 16 }}>
          <ModelCard title="Discrepancy risk model" sub="Will this batch end up with a quantity, mass-balance, evidence or lineage finding?" m={m.risk} />
          <ModelCard title="Processing delay model" sub="Will this batch exceed its expected processing duration?" m={m.delay} />
          <div className="sub span2">Model {m.version} · trained {fmtDateTime(m.trained_at)} · features use only what was known at receipt time (no look-ahead). Final risk = max(model probability, floor from open confirmed findings).</div>
        </div>
      ) : <Card><div className="empty">No model trained yet. Click “Retrain models”.</div></Card>)}</Loader>
      <Card title="Latest risk per active batch" sub="Click a row to open the batch">
        <Loader state={top}>{(r) => (
          <Table rows={r.rows.slice(0, 40)} rowKey={(x) => x.batch_id} onRow={(x) => go(`/batches/${x.batch_id}`)} empty="No batches scored yet" columns={[
            { label: 'Batch', render: (x) => <b>{x.batch_id}</b> }, { label: 'Status', render: (x) => <Badge value={x.status} /> },
            { label: 'Category', key: 'material_category' }, { label: 'Risk', render: (x) => <RiskBadge score={x.risk_score} /> },
            { label: 'Delay probability', num: true, render: (x) => pct(x.delay_probability * 100, 0) },
            { label: 'Predicted delay', num: true, render: (x) => (x.predicted_delay_days ? `${x.predicted_delay_days} d` : '—') },
            { label: 'Assessed', render: (x) => <span className="sub">{fmtDateTime(x.assessed_at)} · {x.model_version}</span> }]} />
        )}</Loader>
      </Card>
    </>
  );
}

function ModelCard({ title, sub, m }) {
  const [[tn, fp], [fn, tp]] = m.confusion_matrix;
  const imp = m.feature_importance.slice(0, 8);
  return (
    <Card title={title} sub={sub}>
      <div className="grid g2">
        <div>
          <KV items={[['Validation', m.validation], ['Rows', fmtNum(m.rows, 0)], ['Positive rate', pct(m.positive_rate * 100)], ['ROC-AUC', fmtNum(m.roc_auc, 3)],
            ['Accuracy', fmtNum(m.accuracy, 3)], ['Precision', fmtNum(m.precision, 3)], ['Recall', fmtNum(m.recall, 3)], ['F1', fmtNum(m.f1, 3)]]} />
          <h3 style={{ marginTop: 14 }}>Confusion matrix</h3>
          <div className="matrix">
            <div className="hd" /><div className="hd">Predicted no</div><div className="hd">Predicted yes</div>
            <div className="hd">Actual no</div><div>{tn}</div><div>{fp}</div>
            <div className="hd">Actual yes</div><div>{fn}</div><div style={{ background: '#e6effb' }}>{tp}</div>
          </div>
        </div>
        <div>
          <h3>Feature importance</h3>
          <ChartView horizontal labels={imp.map((f) => f.label)} height={260} ariaLabel={`${title} feature importance`}
            datasets={[{ label: 'Importance', data: imp.map((f) => +f.importance.toFixed(3)) }]} />
        </div>
      </div>
    </Card>
  );
}
