"use client";

import {
  type FailureLessonListResponse,
  fetchFailureLessons,
} from "@/lib/api";

type Props = {
  data: FailureLessonListResponse | null;
  loading: boolean;
  error: string | null;
  onRefresh: () => void;
};

function formatLabel(value: string | null | undefined): string {
  if (!value) return "—";
  return value.replaceAll("_", " ");
}

export default function LearnedConstraintsPanel({ data, loading, error, onRefresh }: Props) {
  const lessons = data?.lessons ?? [];
  const activeCount = lessons.filter((lesson) => lesson.status === "active").length;

  return (
    <article className="summary-panel" data-testid="learned-constraints-panel">
      <h3>Learned Constraints</h3>
      <p className="panel-subtitle">
        Bounded failure-derived guidance persisted, retrieved, and compiled into Main Agent
        context. Retrieval does not prove behavior improved.
      </p>
      {loading ? <p>Loading learned constraints…</p> : null}
      {error ? <p className="error-text">{error}</p> : null}
      {!loading && !error ? (
        <>
          <p data-testid="learned-constraints-active-count">
            Active lessons: <strong>{activeCount}</strong>
          </p>
          {lessons.length === 0 ? (
            <p>No canonical failure lessons yet.</p>
          ) : (
            <ul className="learned-constraints-list">
              {lessons.map((lesson) => (
                <li key={lesson.lesson_id} data-testid={`learned-constraint-${lesson.lesson_id}`}>
                  <div>
                    <strong>{formatLabel(lesson.capability_category)}</strong>{" "}
                    <span className="status-pill">{formatLabel(lesson.status)}</span>
                  </div>
                  <p>{lesson.generalized_instruction}</p>
                  <dl className="constraint-meta">
                    <div>
                      <dt>Trusted evidence</dt>
                      <dd data-testid="learned-constraint-evidence-count">
                        {lesson.trusted_evidence_count}
                      </dd>
                    </div>
                    <div>
                      <dt>Source</dt>
                      <dd>{formatLabel(lesson.source_mode)}</dd>
                    </div>
                    <div>
                      <dt>Retrievals</dt>
                      <dd data-testid="learned-constraint-retrieval-count">
                        {lesson.retrieval_count}
                      </dd>
                    </div>
                    <div>
                      <dt>Latest consumed battle</dt>
                      <dd data-testid="learned-constraint-latest-battle">
                        {lesson.latest_consumed_battle_id ?? "—"}
                      </dd>
                    </div>
                  </dl>
                  {lesson.status === "quarantined" ? (
                    <p className="warning-text" data-testid="learned-constraint-quarantined">
                      Quarantined: {lesson.rejection_reason ?? "conflict or safety rejection"}
                    </p>
                  ) : null}
                </li>
              ))}
            </ul>
          )}
          <button type="button" className="secondary-button" onClick={onRefresh}>
            Refresh
          </button>
        </>
      ) : null}
    </article>
  );
}
