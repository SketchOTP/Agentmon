"use client";

import { useCallback, useEffect, useState } from "react";

import ErrorState from "@/components/ErrorState";
import LoadingState from "@/components/LoadingState";
import { PixelButton, PixelPanel } from "@/components/pixel";
import {
  createBackup,
  fetchBackups,
  fetchProductionReleaseReadiness,
  restoreBackup,
  type ProductionReleaseReadiness,
} from "@/lib/api";

import "../operator-pages.css";

export default function BackupRestorePage() {
  const [readiness, setReadiness] = useState<ProductionReleaseReadiness | null>(null);
  const [backups, setBackups] = useState<Array<Record<string, unknown>>>([]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [restoreDir, setRestoreDir] = useState("");
  const [message, setMessage] = useState<string | null>(null);

  const reload = useCallback(async () => {
    setError(null);
    try {
      const [ready, list] = await Promise.all([
        fetchProductionReleaseReadiness(),
        fetchBackups(),
      ]);
      setReadiness(ready);
      setBackups(list.backups ?? []);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }, []);

  useEffect(() => {
    void reload();
  }, [reload]);

  async function onCreate() {
    setBusy(true);
    setMessage(null);
    try {
      const created = await createBackup("ui");
      setMessage(`Backup created: ${created.backup_id}`);
      await reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function onRestore(backupId: string) {
    if (!restoreDir.trim()) {
      setError("Enter an empty target data directory path before restore.");
      return;
    }
    setBusy(true);
    setMessage(null);
    try {
      const result = await restoreBackup(backupId, restoreDir.trim());
      setMessage(`Restored to ${result.target_data_dir} (agent ${result.identity?.agent_id ?? "none"})`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  if (error && !readiness) {
    return <ErrorState message={error} />;
  }
  if (!readiness) {
    return <LoadingState message="Loading backup controls…" />;
  }

  return (
    <section className="page-stack operator-page" data-testid="backup-restore-page">
      <h1>Backup / Restore</h1>
      <p className="muted page-lead">
        Secrets are excluded from exports. Restore requires an empty target data directory.
      </p>
      {error ? <ErrorState message={error} /> : null}
      {message ? <p data-testid="backup-message">{message}</p> : null}

      <PixelPanel title="Backup controls" testId="backup-controls-panel">
        <div className="action-row">
          <PixelButton disabled={busy} onClick={() => void onCreate()} testId="backup-create">
            Create backup
          </PixelButton>
          <label className="operator-input">
            Restore target directory
            <input
              value={restoreDir}
              onChange={(e) => setRestoreDir(e.target.value)}
              placeholder="/path/to/empty-data-dir"
              data-testid="backup-restore-dir"
            />
          </label>
        </div>
      </PixelPanel>

      <PixelPanel title="Backup archive" testId="backup-list-panel">
        <ul className="operator-backup-list" data-testid="backup-list">
          {backups.length === 0 ? <li>No backups yet.</li> : null}
          {backups.map((b) => {
            const id = String(b.id ?? "");
            return (
              <li key={id}>
                <code>{id}</code> — {String(b.status ?? "")} — {String(b.created_at ?? "")}
                <PixelButton
                  variant="ghost"
                  disabled={busy}
                  onClick={() => void onRestore(id)}
                  testId={`backup-restore-${id}`}
                >
                  Restore
                </PixelButton>
              </li>
            );
          })}
        </ul>
        <p className="muted" data-testid="backup-release-note">
          Release readiness decision: {readiness.decision?.decision ?? "unknown"}
        </p>
      </PixelPanel>
    </section>
  );
}
