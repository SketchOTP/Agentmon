"use client";

import { useCallback, useEffect, useState } from "react";

import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import { PixelButton, PixelPanel } from "@/components/pixel";
import {
  type OriginSessionResponse,
  type OriginStepPayload,
  fetchOriginStatus,
  startOriginSession,
  submitOriginStep,
} from "@/lib/api";

import "../operator-pages.css";

const ORIGIN_SESSION_KEY = "agentmon_origin_session";

function persistSessionId(sessionId: string) {
  try {
    localStorage.setItem(ORIGIN_SESSION_KEY, sessionId);
  } catch {
    // ponytail: localStorage may be unavailable; resume still works in-session
  }
}

function readSessionId(): string | null {
  try {
    return localStorage.getItem(ORIGIN_SESSION_KEY);
  } catch {
    return null;
  }
}

export default function OnboardingPage() {
  const [session, setSession] = useState<OriginSessionResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [blockedMessage, setBlockedMessage] = useState<string | null>(null);
  const [textValue, setTextValue] = useState("");
  const [submitting, setSubmitting] = useState(false);

  const applySession = useCallback((data: OriginSessionResponse) => {
    setSession(data);
    persistSessionId(data.session_id);
    setTextValue("");
  }, []);

  const bootstrap = useCallback(async () => {
    setLoading(true);
    setError(null);
    setBlockedMessage(null);
    const existing = readSessionId();
    try {
      if (existing) {
        try {
          applySession(await fetchOriginStatus(existing));
          return;
        } catch {
          // stale session — start fresh below
        }
      }
      applySession(await startOriginSession());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to start Origin Sequence");
      setSession(null);
    } finally {
      setLoading(false);
    }
  }, [applySession]);

  useEffect(() => {
    void bootstrap();
  }, [bootstrap]);

  async function onSubmitStep(step: OriginStepPayload, value: string) {
    if (!session || submitting) return;
    setSubmitting(true);
    setError(null);
    setBlockedMessage(null);
    try {
      applySession(await submitOriginStep(step.step_id, session.session_id, value));
    } catch (err) {
      const message = err instanceof Error ? err.message : String(err);
      setBlockedMessage(
        `Step blocked: ${message}. Your progress (${session.completed_steps}/${session.total_steps}) is saved — fix the answer and retry, or refresh this page to resume.`,
      );
    } finally {
      setSubmitting(false);
    }
  }

  if (loading && !session) {
    return <LoadingState message="Loading Origin Sequence…" />;
  }
  if (error && !session) {
    return (
      <ErrorState
        message={`${error} Start onboarding from this page (/onboarding). Progress is only saved after a session starts.`}
        onRetry={() => void bootstrap()}
      />
    );
  }
  if (!session) {
    return (
      <EmptyState
        title="Origin unavailable"
        message="Could not create or resume an Origin session. Retry from /onboarding."
      />
    );
  }

  const step = session.current_step;
  const progressLabel = `${session.completed_steps} / ${session.total_steps}`;

  return (
    <section className="page-stack operator-page" data-testid="onboarding-page">
      <h1>Origin Sequence</h1>
      <p className="muted page-lead">
        Answer the Origin questionnaire to birth your AgentMon. Progress is stored locally and on
        the server for this session.
      </p>

      <p data-testid="onboarding-progress">
        Progress: <strong>{progressLabel}</strong>
      </p>

      {blockedMessage ? (
        <div data-testid="onboarding-blocked">
          <ErrorState message={blockedMessage} />
        </div>
      ) : null}
      {error ? <ErrorState message={error} /> : null}

      {session.status === "completed" ? (
        <PixelPanel title="Origin complete" testId="onboarding-complete">
          {session.result ? (
            <>
              <p>
                Welcome, <strong>{session.result.name}</strong>.
              </p>
              <p>Agent ID: {session.result.agent_id}</p>
              <p>Birth certificate: {session.result.birth_certificate_id}</p>
            </>
          ) : (
            <p>Origin completed. Visit Home or Battle Console to continue.</p>
          )}
          <p className="muted">
            Session progress is safe at {progressLabel}. You can review selections below or start
            battles from <a href="/battle-console">Battle Console</a>.
          </p>
          {Object.keys(session.selections).length > 0 ? (
            <dl className="summary-trait-grid">
              {Object.entries(session.selections).map(([field, value]) => (
                <div key={field}>
                  <dt>{field.replace(/_/g, " ")}</dt>
                  <dd>{value}</dd>
                </div>
              ))}
            </dl>
          ) : null}
        </PixelPanel>
      ) : step ? (
        <PixelPanel title={step.question} testId="onboarding-step">
          {step.step_type === "text" ? (
            <form
              onSubmit={(event) => {
                event.preventDefault();
                void onSubmitStep(step, textValue.trim());
              }}
            >
              <label className="operator-input">
                Your answer
                <input
                  value={textValue}
                  onChange={(e) => setTextValue(e.target.value)}
                  disabled={submitting}
                  data-testid="onboarding-text-input"
                />
              </label>
              <PixelButton
                disabled={submitting || !textValue.trim()}
                testId="onboarding-submit"
                onClick={() => void onSubmitStep(step, textValue.trim())}
              >
                {submitting ? "Saving…" : "Continue"}
              </PixelButton>
            </form>
          ) : (
            <ul className="action-row">
              {step.options.map((option) => (
                <li key={option}>
                  <PixelButton
                    variant="ghost"
                    disabled={submitting}
                    testId={`onboarding-option-${option}`}
                    onClick={() => void onSubmitStep(step, option)}
                  >
                    {option}
                  </PixelButton>
                </li>
              ))}
            </ul>
          )}
        </PixelPanel>
      ) : (
        <EmptyState
          title="Waiting for next step"
          message="Origin is in progress but no current step was returned. Refresh to resume safely — progress is stored for this session."
        />
      )}
    </section>
  );
}
