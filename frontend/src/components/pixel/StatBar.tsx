type Props = { label: string; value: number; max: number; testId?: string };

export default function StatBar({ label, value, max, testId }: Props) {
  const pct = max <= 0 ? 0 : Math.max(0, Math.min(100, (value / max) * 100));
  return (
    <div className="stat-bar" data-testid={testId}>
      <div className="stat-bar-label">
        <span>{label}</span>
        <span>
          {value}/{max}
        </span>
      </div>
      <div className="stat-bar-track" aria-hidden="true">
        <div className="stat-bar-fill" style={{ width: `${pct}%` }} />
      </div>
    </div>
  );
}
