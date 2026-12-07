import React from 'react';
import {
  CartesianGrid,
  ComposedChart,
  Line,
  ReferenceLine,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';

function getScore(event) {
  const rawScore = event.payload?.overall_score;
  if (rawScore === null || rawScore === undefined || rawScore === '') return null;
  const score = Number(rawScore);
  return Number.isFinite(score) ? score : null;
}

export default function Layer2HistoryChart({ events = [], threshold }) {
  const data = events.map((event) => ({
    time: event.timestamp ? new Date(event.timestamp).toLocaleTimeString([], {
      hour: '2-digit',
      minute: '2-digit',
      second: '2-digit',
    }) : `#${event.source_event_id || ''}`,
    score: getScore(event),
    status: event.payload?.detail?.event_state || event.source_status,
    timestamp: event.timestamp,
  }));
  const numericThreshold = Number(threshold);
  const hasThreshold = Number.isFinite(numericThreshold);

  return (
    <div className="h-64 w-full">
      {data.some((point) => point.score !== null) ? (
        <ResponsiveContainer width="100%" height="100%">
          <ComposedChart data={data} margin={{ top: 12, right: 16, left: 0, bottom: 4 }}>
            <CartesianGrid stroke="rgba(255,255,255,0.07)" vertical={false} />
            <XAxis dataKey="time" stroke="#847d91" fontSize={10} tickLine={false} minTickGap={24} />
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
                label={{ value: 'Configured threshold', fill: '#fbbf24', fontSize: 10 }}
              />
            )}
            <Line
              type="monotone"
              dataKey="score"
              name="Reconstruction score"
              stroke="#a78bfa"
              strokeWidth={2}
              connectNulls={false}
              dot={{ r: 3, fill: '#c4b5fd', stroke: '#120d19' }}
              activeDot={{ r: 5 }}
            />
          </ComposedChart>
        </ResponsiveContainer>
      ) : (
        <div className="flex h-full items-center justify-center rounded-xl border border-dashed border-slate-700 text-sm text-slate-500">
          No persisted Layer 2 scores are available yet.
        </div>
      )}
    </div>
  );
}
