import React from 'react';
import { api } from '../api.js';
import { go } from '../context.js';
import { Card, Loader, RiskBadge, Stat, Table, useLoad, Badge, MiniBar } from '../components/ui.jsx';
import { ChartView, SERIES, STATUS } from '../components/Chart.jsx';
import { fmtNum, fmtTonnes, pretty, pct } from '../format.js';

const SEV = ['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'];

export default function Dashboard() {
  const st = useLoad(() => api('/dashboard'));
  return (
    <>
      <div className="page-head">
        <div><h1>Dashboard</h1><p>Material flow, discrepancies and risk across all stakeholders.</p></div>
      </div>
      <Loader state={st}>{(d) => <Body d={d} />}</Loader>
    </>
  );
}

function Body({ d }) {
  const k = d.kpis;
  const sev = Object.fromEntries(d.open_by_severity.map((s) => [s.severity, s.n]));
  const util = d.facility_utilisation.facilities;
  const lossBase = d.stage_flow[0].kg || 1;
  return (
    <div className="grid">
      <div className="grid g4">
        <Stat label="Batches tracked" value={fmtNum(k.batches, 0)} hint={`${fmtNum(k.active_batches, 0)} active · ${fmtNum(k.held_batches, 0)} held`} />
        <Stat label="E-waste collected" value={fmtTonnes(k.collected_kg)} hint={`${fmtTonnes(k.recovered_kg)} recovered`} />
        <Stat label="Open findings" value={fmtNum(k.open_findings, 0)} hint={`${fmtNum(k.open_high, 0)} high or critical · ${fmtNum(k.open_investigations, 0)} investigations`} />
        <Stat label="Evidence documents" value={fmtNum(k.evidence, 0)} hint={`${fmtNum(k.integrity_failures, 0)} integrity failures · ${fmtNum(k.awaiting_review, 0)} awaiting review`} />
      </div>

      <div className="grid g3">
        <Card title="Material flow by stage" sub="Total kg recorded at each lifecycle stage" className="span2">
          <ChartView labels={d.stage_flow.map((s) => pretty(s.stage))} datasets={[{ label: 'Tonnes', data: d.stage_flow.map((s) => +(s.kg / 1000).toFixed(1)) }]}
            yTitle="tonnes" height={240} ariaLabel="Material flow by stage" />
          <div className="sub" style={{ marginTop: 6 }}>
            Collection to receiving: {pct((1 - d.stage_flow[2].kg / lossBase) * 100, 2)} lower · processing to recovery: {pct((1 - d.stage_flow[4].kg / (d.stage_flow[3].kg || 1)) * 100, 2)} lower.
          </div>
        </Card>
        <Card title="Open findings by severity">
          <div className="grid" style={{ gap: 10 }}>
            {SEV.map((s) => (
              <div key={s} className="row" style={{ justifyContent: 'space-between' }}>
                <Badge value={s} />
                <div className="row" style={{ gap: 10 }}>
                  <MiniBar value={sev[s] || 0} max={Math.max(1, ...Object.values(sev))} tone={{ CRITICAL: STATUS.critical, HIGH: STATUS.serious, MEDIUM: STATUS.warning, LOW: '#898781' }[s]} />
                  <b style={{ minWidth: 28, textAlign: 'right' }}>{sev[s] || 0}</b>
                </div>
              </div>
            ))}
            <a href="#/findings" className="sub">Open the findings queue →</a>
          </div>
        </Card>
      </div>

      <div className="grid g2">
        <Card title="Monthly collection vs processing" sub="kg per month">
          <ChartView type="line" labels={d.monthly.map((m) => m.month)} height={250} ariaLabel="Monthly collection and processing"
            datasets={[{ label: 'Collected', data: d.monthly.map((m) => m.collected_kg), color: SERIES[0] },
              { label: 'Processed', data: d.monthly.map((m) => m.processed_kg), color: SERIES[1] }]} />
        </Card>
        <Card title="Findings by type" sub="Open vs closed">
          <ChartView horizontal stacked labels={d.findings_by_type.map((f) => pretty(f.finding_type))} height={Math.max(250, d.findings_by_type.length * 24)} ariaLabel="Findings by type"
            datasets={[{ label: 'Open', data: d.findings_by_type.map((f) => f.open_count), color: SERIES[0] },
              { label: 'Closed', data: d.findings_by_type.map((f) => f.closed_count), color: SERIES[2] }]} />
        </Card>
      </div>

      <div className="grid g2">
        <Card title="Facility capacity utilisation" sub={`Receipts in ${d.facility_utilisation.month} vs registered monthly capacity`}>
          <ChartView horizontal percent labels={util.map((u) => u.facility_name.replace(/ (Recycling|Dismantling) (Plant|Unit|Facility)$/, ''))}
            height={240} ariaLabel="Facility capacity utilisation"
            datasets={[{ label: 'Utilisation %', data: util.map((u) => u.utilisation_pct),
              colors: util.map((u) => (u.utilisation_pct > 100 ? STATUS.critical : SERIES[0])) }]} />
          {util.some((u) => u.utilisation_pct > 100) && (
            <div className="callout warn"><b>Over capacity:</b> {util.filter((u) => u.utilisation_pct > 100).map((u) => `${u.facility_name} (${pct(u.utilisation_pct)})`).join(', ')}</div>
          )}
        </Card>
        <Card title="Transporter performance" sub="Share of trips with a transit loss above 1%">
          <Table rowKey={(r) => r.organization_id} rows={d.transporters} columns={[
            { label: 'Transporter', key: 'org_name' },
            { label: 'Trips', key: 'batches', num: true },
            { label: 'Trips with loss', num: true, render: (r) => `${r.with_loss} (${pct(r.loss_rate_pct)})` },
            { label: '', render: (r) => <MiniBar value={r.loss_rate_pct} max={Math.max(...d.transporters.map((t) => t.loss_rate_pct), 1)} /> },
            { label: 'Lost in transit', num: true, render: (r) => `${fmtNum(r.lost_kg)} kg` },
          ]} />
        </Card>
      </div>

      <div className="grid g3">
        <Card title="Highest-risk active batches" sub="Latest Random Forest assessment" className="span2"
          actions={<a href="#/risk" className="sub">Risk & ML →</a>}>
          <Table rowKey={(r) => r.batch_id} rows={d.top_risk} onRow={(r) => go(`/batches/${r.batch_id}`)} empty="No assessments yet" columns={[
            { label: 'Batch', render: (r) => <b>{r.batch_id}</b> },
            { label: 'Status', render: (r) => <Badge value={r.status} /> },
            { label: 'Category', key: 'material_category' },
            { label: 'Risk', render: (r) => <RiskBadge score={r.risk_score} /> },
            { label: 'Delay probability', num: true, render: (r) => pct(r.delay_probability * 100, 0) },
            { label: 'Model', render: (r) => <span className="sub">{r.model_version}</span> },
          ]} />
        </Card>
        <Card title="Recovered material" sub="kg by output fraction">
          <ChartView horizontal labels={d.recovered_fractions.map((f) => pretty(f.output_fraction))} height={300} ariaLabel="Recovered material by fraction"
            datasets={[{ label: 'kg', data: d.recovered_fractions.map((f) => Math.round(f.kg)) }]} />
        </Card>
      </div>
    </div>
  );
}
