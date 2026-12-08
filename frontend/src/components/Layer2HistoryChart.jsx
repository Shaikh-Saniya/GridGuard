import React from 'react';
import {
  CartesianGrid,
  ReferenceLine,
  ResponsiveContainer,
  Scatter,
  ScatterChart,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

function ReconstructionDot({ cx, cy, payload }) {
  const anomaly = payload?.anomaly;
  const color = anomaly ? '#F39AA5' : '#AFC4FF';
  return (
    <g>
      <line x1={cx} x2={cx} y1={cy + 7} y2={cy - 9} stroke={color} strokeWidth={2.5} strokeLinecap="round" />
      <circle cx={cx} cy={cy - 9} r={2.4} fill={color} />
    </g>
  );
}

function getScore(event) {
  const rawScore = event.payload?.overall_score;
  if (rawScore === null || rawScore === undefined || rawScore === '') return null;
  const score = Number(rawScore);
  return Number.isFinite(score) ? score : null;
}

export default function Layer2HistoryChart({ events = [], threshold }) {
  const numericThreshold = Number(threshold);
  const hasThreshold = Number.isFinite(numericThreshold);
  const normal = [];
  const anomalous = [];

  events.forEach((event, index) => {
    const score = getScore(event);
    if (score == null) return;
    const anomaly = hasThreshold
      ? score > numericThreshold
      : ['ACTIVE', 'CONFIRMED', 'ANOMALY', 'RECOVERING'].includes(String(event.source_status).toUpperCase());
    const point = {
      time: event.timestamp
        ? new Date(event.timestamp).toLocaleTimeString([], { hour: '2-digit', minute: '2-digit', second: '2-digit' })
        : `#${index + 1}`,
      index: index + 1,
      score,
      anomaly,
      timestamp: event.timestamp,
    };
    if (anomaly) anomalous.push(point);
    else normal.push(point);
  });

  return (
    <div className="h-72 w-full">
      {normal.length || anomalous.length ? (
        <>
        <ResponsiveContainer width="100%" height="100%">
          <ScatterChart margin={{ top: 18, right: 18, left: 0, bottom: 4 }}>
            <CartesianGrid stroke="rgba(255,255,255,0.07)" vertical={false} />
            <XAxis
              type="category"
              dataKey="time"
              allowDuplicatedCategory={false}
              stroke="#847d91"
              fontSize={10}
              tickLine={false}
              minTickGap={24}
            />
            <YAxis stroke="#847d91" fontSize={10} tickLine={false} axisLine={false} domain={[0, 'auto']} />
            <Tooltip
              contentStyle={{
                backgroundColor: '#110d17',
                borderColor: 'rgba(167,139,250,0.3)',
                borderRadius: '10px',
                color: '#f1ecf8',
                fontSize: '11px',
              }}
              labelFormatter={(label, payload) => payload?.[0]?.payload?.timestamp || label}
              formatter={(value, name) => (
                [value == null ? 'No inference' : Number(value).toFixed(6), name]
              )}
            />
            {hasThreshold && (
              <ReferenceLine
                y={numericThreshold}
                stroke="#f59e0b"
                strokeDasharray="5 4"
              />
            )}
            <Scatter
              name="Normal"
              dataKey="score"
              data={normal}
              fill="#AFC4FF"
              shape={<ReconstructionDot />}
            />
            <Scatter
              name="Anomaly"
              dataKey="score"
              data={anomalous}
              fill="#F39AA5"
              shape={<ReconstructionDot />}
            />
          </ScatterChart>
        </ResponsiveContainer>
          <div className="flex items-center gap-5 px-1 text-[11px] text-[#B7B1C2]">
            <span className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full bg-[#AFC4FF]" />Normal</span>
            <span className="flex items-center gap-2"><span className="h-2.5 w-2.5 rounded-full bg-[#F39AA5]" />Anomaly</span>
          </div>
          </>
      ) : (
        <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-slate-700 text-sm text-slate-500">
          No persisted Layer 2 scores are available yet.
        </div>
      )}
    </div>
  );
}
