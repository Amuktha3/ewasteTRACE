import React, { useEffect, useRef } from 'react';
import Chart from 'chart.js/auto';

// Validated categorical palette (fixed order, never cycled) and chart chrome.
export const SERIES = ['#2a78d6', '#eb6834', '#1baf7a', '#eda100', '#e87ba4', '#008300', '#6250d6', '#e34948'];
export const STATUS = { good: '#0ca30c', warning: '#fab219', serious: '#ec835a', critical: '#d03b3b' };
const INK2 = '#52514e';
const MUTED = '#898781';
const GRID = '#e1e0d9';
const BASE = '#c3c2b7';

Chart.defaults.font.family = 'system-ui, -apple-system, "Segoe UI", sans-serif';
Chart.defaults.font.size = 12;
Chart.defaults.color = INK2;

function baseOptions({ horizontal, stacked, yTitle, xTitle, legend, percent }) {
  const valueAxis = {
    beginAtZero: true, stacked, border: { color: BASE }, grid: { color: GRID, drawTicks: false },
    ticks: { color: MUTED, padding: 6, callback: percent ? (v) => `${v}%` : undefined },
    title: yTitle ? { display: true, text: yTitle, color: MUTED } : undefined,
  };
  const catAxis = { stacked, grid: { display: false }, border: { color: BASE }, ticks: { color: INK2, autoSkip: true, maxRotation: 0 },
    title: xTitle ? { display: true, text: xTitle, color: MUTED } : undefined };
  return {
    responsive: true, maintainAspectRatio: false, indexAxis: horizontal ? 'y' : 'x', animation: { duration: 250 },
    interaction: { mode: 'index', intersect: false },
    plugins: {
      legend: { display: !!legend, position: 'top', align: 'start', labels: { boxWidth: 10, boxHeight: 10, useBorderRadius: true, borderRadius: 3 } },
      tooltip: { backgroundColor: '#10233f', padding: 10, cornerRadius: 8, titleColor: '#fff', bodyColor: '#e8eef7' },
    },
    scales: horizontal ? { x: valueAxis, y: catAxis } : { x: catAxis, y: valueAxis },
  };
}

export function ChartView({ type = 'bar', labels, datasets, height = 260, horizontal, stacked, yTitle, xTitle, percent, ariaLabel }) {
  const ref = useRef(null);
  useEffect(() => {
    const ds = datasets.map((d, i) => ({
      borderRadius: type === 'bar' ? 4 : 0, borderSkipped: 'start', maxBarThickness: 28, borderWidth: type === 'line' ? 2 : 0,
      pointRadius: type === 'line' ? 3 : 0, pointHoverRadius: 5, tension: 0.25,
      backgroundColor: d.colors || d.color || SERIES[i], borderColor: d.color || SERIES[i], ...d,
    }));
    const chart = new Chart(ref.current, {
      type, data: { labels, datasets: ds },
      options: baseOptions({ horizontal, stacked, yTitle, xTitle, percent, legend: datasets.length > 1 }),
    });
    return () => chart.destroy();
  }, [type, JSON.stringify(labels), JSON.stringify(datasets), horizontal, stacked, yTitle, xTitle, percent]);
  return <div className="chart-box" style={{ height }}><canvas ref={ref} role="img" aria-label={ariaLabel || 'chart'} /></div>;
}
