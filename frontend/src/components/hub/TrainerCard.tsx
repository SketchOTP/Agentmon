import { PixelPanel, StatBar } from "@/components/pixel";

type Props = {
  name: string;
  level: number;
  totalXp: number;
  stage: string;
  xpToNext?: number;
};

export default function TrainerCard({ name, level, totalXp, stage, xpToNext }: Props) {
  const xpBarMax =
    xpToNext !== undefined && xpToNext > 0 ? Math.max(totalXp + xpToNext, 1) : Math.max(totalXp, 1);

  return (
    <PixelPanel title={name} testId="trainer-card">
      <dl className="summary-trait-grid">
        <div>
          <dt>Level</dt>
          <dd data-testid="home-agent-level">{level}</dd>
        </div>
        <div>
          <dt>Stage</dt>
          <dd data-testid="home-agent-stage">{stage}</dd>
        </div>
        <div>
          <dt>Total XP</dt>
          <dd data-testid="home-agent-xp">{totalXp}</dd>
        </div>
      </dl>
      <StatBar label="XP" value={totalXp} max={xpBarMax} testId="trainer-card-xp-bar" />
    </PixelPanel>
  );
}
