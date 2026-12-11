import React from 'react';
import TopBar from '../../components/layout/TopBar';
import { useMotorContext } from '../../context/MotorContext';
import { formatMotorTimestamp } from '../../utils/motorTime';

export default function MotorAlertsPage({ onMenuClick }) {
  const { alerts } = useMotorContext();
  const error = null;

  return (
    <div className="space-y-5">
      <TopBar
        titleWhite="Motor"
        titleAccent="Alerts"
        subtitle="Active and cleared motor protection alerts"
        onMenuClick={onMenuClick}
        showSampleToggle={false}
      />
      {error && (
        <div role="alert" className="gg-card border-l-4 border-red-500 p-4 text-sm text-red-300">
          {error}
        </div>
      )}
      {alerts.length === 0 ? (
        <div className="gg-card p-6 text-sm text-[#8E8999]">NO ACTIVE ALERTS</div>
      ) : (
        <div className="space-y-3">
          {alerts.map((alert) => (
            <article key={alert.id} className="gg-card p-4 flex items-center justify-between">
              <div>
                <strong className="text-sm text-white">{alert.severity} — {alert.reason || alert.reason_code}</strong>
                <p className="mt-1 text-xs text-[#8E8999]">
                  {alert.rule_id || alert.alert_kind} · {alert.motor_id} · {alert.source} · {alert.status} · hits {alert.hit_count}
                </p>
                <p className="mt-1 text-[10px] text-[#777181]">Last seen: {formatMotorTimestamp(alert.last_seen_ts)}</p>
              </div>
              <span className="px-3 py-1 rounded-full text-[11px] gg-pill-outline text-[#D8D3E0]">
                {alert.status}
              </span>
            </article>
          ))}
        </div>
      )}
    </div>
  );
}
