import type {
  AgentProfile,
  AvatarEvolutionGenomeReviewResponse,
  AvatarEvolutionImageReviewResponse,
  EvolutionReadinessResponse,
  EvolutionReviewResponse,
} from "@/lib/api";
import AvatarEvolutionGenomePanel from "@/components/AvatarEvolutionGenomePanel";
import AvatarEvolutionImagePanel from "@/components/AvatarEvolutionImagePanel";
import EvolutionReadinessPanel from "@/components/EvolutionReadinessPanel";
import EvolutionGovernancePanel from "@/components/EvolutionGovernancePanel";

type AgentGrowthPanelProps = {
  agent: AgentProfile | null;
  readiness?: EvolutionReadinessResponse | null;
  evolutionReview?: EvolutionReviewResponse | null;
  avatarGenomeReview?: AvatarEvolutionGenomeReviewResponse | null;
  avatarImageReview?: AvatarEvolutionImageReviewResponse | null;
  readinessLoading?: boolean;
  readinessError?: string | null;
  onEvolutionReview?: () => void;
  onAvatarGenomeReview?: () => void;
  onAvatarImageReview?: () => void;
  evolutionReviewing?: boolean;
  avatarGenomeReviewing?: boolean;
  avatarImageReviewing?: boolean;
  loading?: boolean;
  error?: string | null;
};

export default function AgentGrowthPanel({
  agent,
  readiness = null,
  evolutionReview = null,
  avatarGenomeReview = null,
  avatarImageReview = null,
  readinessLoading = false,
  readinessError = null,
  onEvolutionReview,
  onAvatarGenomeReview,
  onAvatarImageReview,
  evolutionReviewing = false,
  avatarGenomeReviewing = false,
  avatarImageReviewing = false,
  loading = false,
  error = null,
}: AgentGrowthPanelProps) {
  if (loading) {
    return (
      <section className="battle-growth-panel" aria-label="Agent growth" aria-busy="true">
        <p className="battle-growth-loading" role="status">
          Loading growth state…
        </p>
      </section>
    );
  }

  if (error) {
    return (
      <section className="battle-growth-panel battle-growth-panel--error" aria-label="Agent growth">
        <p className="battle-growth-error" role="status">
          {error}
        </p>
      </section>
    );
  }

  if (!agent) {
    return null;
  }

  const xpPct =
    agent.xp_to_next_level > 0
      ? Math.min(100, (agent.current_level_xp / agent.xp_to_next_level) * 100)
      : 0;

  return (
    <section className="battle-growth-panel" aria-label="Agent growth">
      <div className="battle-growth-head">
        <h2 className="battle-growth-title">{agent.name}</h2>
        <span className="battle-growth-stage">{agent.evolution_stage}</span>
      </div>
      <dl className="battle-growth-stats">
        <div>
          <dt>Level</dt>
          <dd data-testid="agent-growth-level">{agent.level}</dd>
        </div>
        <div>
          <dt>Total XP</dt>
          <dd data-testid="agent-growth-total-xp">{agent.total_xp}</dd>
        </div>
        <div>
          <dt>Level XP</dt>
          <dd data-testid="agent-growth-current-xp">{agent.current_level_xp}</dd>
        </div>
      </dl>
      <div className="battle-growth-xp-track" aria-label="XP progress to next level">
        <div className="battle-growth-xp-fill" style={{ width: `${xpPct}%` }} />
      </div>
      <p className="battle-growth-xp-caption">
        {agent.current_level_xp} / {agent.xp_to_next_level} XP to level {agent.level + 1}
      </p>
      <EvolutionGovernancePanel
        readiness={readiness}
        review={evolutionReview}
        loading={readinessLoading}
        error={readinessError}
        onReview={onEvolutionReview}
        reviewing={evolutionReviewing}
        compact
      />
      <EvolutionReadinessPanel
        readiness={readiness}
        loading={readinessLoading}
        error={readinessError}
        compact
      />
      <AvatarEvolutionGenomePanel
        review={avatarGenomeReview}
        onReview={onAvatarGenomeReview}
        reviewing={avatarGenomeReviewing}
        compact
      />
      <AvatarEvolutionImagePanel
        review={avatarImageReview}
        onReview={onAvatarImageReview}
        reviewing={avatarImageReviewing}
        compact
      />
    </section>
  );
}
