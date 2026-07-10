import type { TaskHistoryItem } from "@/lib/api";

type ResultCardProps = {
  task: TaskHistoryItem;
  evaluationFailed?: boolean;
};

export function verdictBadgeClass(verdict: string | null | undefined): string {
  if (!verdict || verdict === "unscorable") {
    return "verdict-badge verdict-neutral";
  }
  const v = verdict.toLowerCase();
  if (v === "excellent" || v === "pass") {
    return "verdict-badge verdict-good";
  }
  if (v === "weak_pass" || v === "weak pass") {
    return "verdict-badge verdict-warn";
  }
  return "verdict-badge verdict-bad";
}

function formatXp(delta: number | null | undefined): string {
  if (delta == null) return "—";
  if (delta > 0) return `+${delta} XP`;
  if (delta < 0) return `${delta} XP`;
  return "0 XP";
}

export default function ResultCard({ task, evaluationFailed }: ResultCardProps) {
  const output = task.attempt?.output ?? "";
  const showEvalFailed =
    evaluationFailed ||
    task.status === "unscorable" ||
    !task.evaluation;

  return (
    <article className="result-card">
      <div className="result-card-head">
        <h3>Agent response</h3>
        {task.evaluation ? (
          <span className={verdictBadgeClass(task.evaluation.verdict)}>
            {task.evaluation.verdict.replace(/_/g, " ")}
          </span>
        ) : (
          <span className="verdict-badge verdict-neutral">unscored</span>
        )}
      </div>

      {showEvalFailed && (
        <div className="alert alert-warn" role="status">
          Evaluation failed or was unscorable. Showing the agent response only.
        </div>
      )}

      <pre className="result-output">{output || "(no output recorded)"}</pre>

      {task.evaluation && (
        <section className="score-grid" aria-label="Score breakdown">
          <div>
            <span className="score-label">Completion</span>
            <span className="score-value">{task.evaluation.completion_score}</span>
          </div>
          <div>
            <span className="score-label">Factuality</span>
            <span className="score-value">{task.evaluation.factuality_score}</span>
          </div>
          <div>
            <span className="score-label">Instruction</span>
            <span className="score-value">{task.evaluation.instruction_score}</span>
          </div>
          <div>
            <span className="score-label">Usefulness</span>
            <span className="score-value">{task.evaluation.usefulness_score}</span>
          </div>
          <div>
            <span className="score-label">Conciseness</span>
            <span className="score-value">{task.evaluation.conciseness_score}</span>
          </div>
        </section>
      )}

      <p className={`xp-delta ${task.xp_delta != null && task.xp_delta < 0 ? "xp-loss" : "xp-gain"}`}>
        {formatXp(task.xp_delta)}
      </p>

      {task.truth_audit &&
        (task.truth_audit.hallucination_detected ||
          task.truth_audit.fake_source_detected ||
          task.truth_audit.unsupported_claims_json.length > 0) && (
          <div className="truth-flags">
            {task.truth_audit.hallucination_detected && (
              <span className="flag-badge flag-warn">Hallucination detected</span>
            )}
            {task.truth_audit.fake_source_detected && (
              <span className="flag-badge flag-warn">Fake source detected</span>
            )}
            {task.truth_audit.unsupported_claims_json.length > 0 && (
              <span className="flag-badge flag-warn">
                {task.truth_audit.unsupported_claims_json.length} unsupported claim(s)
              </span>
            )}
          </div>
        )}

      {task.unknowns.length > 0 && (
        <details className="unknowns-panel">
          <summary>Extracted unknowns ({task.unknowns.length})</summary>
          <ul>
            {task.unknowns.map((unknown, index) => (
              <li key={`${unknown.description}-${index}`}>
                <strong>{unknown.unknown_type}</strong> — {unknown.description}
                <span className="muted"> ({unknown.priority}, {unknown.status})</span>
              </li>
            ))}
          </ul>
        </details>
      )}
    </article>
  );
}
