"use client";

import { useCallback, useEffect, useState } from "react";

import EmptyState from "@/components/EmptyState";
import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import { PixelButton, PixelPanel } from "@/components/pixel";
import {
  type PermissionStateItem,
  type PermissionsStateResponse,
  fetchPermissionsState,
  postPermissionChange,
} from "@/lib/api";

import "../operator-pages.css";

const FORBIDDEN_MAIN_AGENT_GRANTS = new Set([
  "run_shell_command",
  "modify_permissions",
  "restore_backup",
  "modify_provider_settings",
]);

function canToggle(item: PermissionStateItem): boolean {
  if (item.actor !== "main_agent") {
    return true;
  }
  if (item.granted) {
    return true;
  }
  return !FORBIDDEN_MAIN_AGENT_GRANTS.has(item.scope);
}

export default function PermissionsPage() {
  const [state, setState] = useState<PermissionsStateResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [busyKey, setBusyKey] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      setState(await fetchPermissionsState());
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to load permissions");
      setState(null);
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  async function onToggle(item: PermissionStateItem) {
    if (!canToggle(item)) {
      return;
    }
    const key = `${item.actor}:${item.scope}`;
    setBusyKey(key);
    setError(null);
    try {
      setState(
        await postPermissionChange({
          actor: item.actor,
          scope: item.scope,
          granted: !item.granted,
          reason: "operator dashboard toggle",
        }),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : "Failed to update permission");
    } finally {
      setBusyKey(null);
    }
  }

  if (loading && !state) {
    return <LoadingState message="Loading permissions…" />;
  }
  if (error && !state) {
    return <ErrorState message={error} onRetry={() => void reload()} />;
  }
  if (!state) {
    return <EmptyState title="No permissions data" message="Permissions state could not be loaded." />;
  }

  return (
    <section className="page-stack operator-page" data-testid="permissions-page">
      <h1>Permissions</h1>
      <p className="muted page-lead">
        Effective grants for operator and main agent. Overrides are audited; high-privilege main
        agent grants are forbidden.
      </p>

      {error ? <ErrorState message={error} /> : null}

      <PixelPanel title="Effective grants" testId="permissions-effective-panel">
        <div className="operator-table-wrap">
          <table data-testid="permissions-effective-table">
            <thead>
              <tr>
                <th>Actor</th>
                <th>Scope</th>
                <th>Granted</th>
                <th>Source</th>
                <th>Action</th>
              </tr>
            </thead>
            <tbody>
              {state.effective.map((item) => {
                const rowKey = `${item.actor}:${item.scope}`;
                const toggleAllowed = canToggle(item);
                return (
                  <tr key={rowKey} data-testid={`permission-row-${rowKey}`}>
                    <td>{item.actor}</td>
                    <td>{item.scope}</td>
                    <td>{item.granted ? "yes" : "no"}</td>
                    <td data-testid={`permission-source-${rowKey}`}>{item.source}</td>
                    <td>
                      {toggleAllowed ? (
                        <PixelButton
                          variant="ghost"
                          disabled={busyKey === rowKey}
                          testId={`permission-toggle-${rowKey}`}
                          onClick={() => void onToggle(item)}
                        >
                          {item.granted ? "Revoke" : "Grant"}
                        </PixelButton>
                      ) : (
                        <span className="muted" data-testid={`permission-forbidden-${rowKey}`}>
                          Forbidden
                        </span>
                      )}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
      </PixelPanel>

      <PixelPanel title="Audit trail" testId="permissions-audit">
        {state.audit.length === 0 ? (
          <EmptyState title="No audit entries" message="Permission changes will appear here." />
        ) : (
          <ul className="action-row">
            {state.audit.map((entry) => (
              <li key={entry.audit_id} data-testid={`permission-audit-${entry.audit_id}`}>
                {entry.created_at} — {entry.changed_by} {entry.action} {entry.scope} for{" "}
                {entry.actor} ({entry.granted ? "granted" : "revoked"})
                {entry.reason ? ` — ${entry.reason}` : ""}
              </li>
            ))}
          </ul>
        )}
      </PixelPanel>
    </section>
  );
}
