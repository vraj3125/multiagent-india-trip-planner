import { ArchiveRestore, ChevronDown, ChevronRight, Trash2 } from "lucide-react";
import { useState } from "react";
import type { DiffPayload, VersionInfo } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useDiff } from "@/hooks/useTrip";
import { inr } from "@/lib/utils";

export function DiffView({ diff }: { diff: DiffPayload }) {
  const delta = diff.cost.delta_inr;
  return (
    <div className="space-y-2 rounded-md border border-border bg-muted/40 p-3 text-sm" data-testid="diff-view">
      {diff.reasons.length > 0 && <p className="font-medium">{diff.reasons.join(" ")}</p>}
      <Badge variant={delta > 0 ? "danger" : "success"}>
        {delta >= 0 ? "+" : "−"}
        {inr(Math.abs(delta))} ({inr(diff.cost.old_inr)} → {inr(diff.cost.new_inr)})
      </Badge>
      <ul className="list-disc pl-4 text-xs">
        {diff.summary.map((s) => (
          <li key={s}>{s}</li>
        ))}
      </ul>
    </div>
  );
}

interface Props {
  tripId: string;
  versions: VersionInfo[];
  current: number | null;
  onView: (v: number | null) => void;
  onDelete: (v: number) => void;
  onRestore: (v: number) => void;
  onPurge: (v: number) => void;
  busy?: boolean;
}

export function VersionHistory({ tripId, versions, current, onView, onDelete, onRestore, onPurge, busy }: Props) {
  const [diffFor, setDiffFor] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<number | null>(null);
  const [confirmPurge, setConfirmPurge] = useState<number | null>(null);
  const [showHistory, setShowHistory] = useState(false);
  const { data: diff, isLoading } = useDiff(tripId, diffFor);
  const active = versions.filter((v) => !v.archived);
  const history = versions.filter((v) => v.archived);
  const latest = active.length ? active[active.length - 1].version : null;

  const row = (v: VersionInfo) => (
    <div key={v.version} className={`rounded-md border border-border p-2 text-sm ${v.archived ? "bg-muted/40" : ""}`} data-testid={`version-item-${v.version}`}>
      <div className="flex items-center justify-between gap-2">
        <div className="min-w-0">
          <span className="font-semibold">v{v.version}</span>{" "}
          {v.approved && <Badge variant="success">approved</Badge>} {!v.archived && v.version === latest && <Badge variant="info">latest</Badge>}
          <p className="truncate text-xs text-muted-foreground">{v.reason}</p>
        </div>
        <div className="flex shrink-0 flex-wrap justify-end gap-1">
          <Button size="sm" variant={current === v.version ? "default" : "outline"} onClick={() => onView(!v.archived && v.version === latest ? null : v.version)}>
            View
          </Button>
          {v.version > 1 && (
            <Button size="sm" variant="outline" onClick={() => setDiffFor(diffFor === v.version ? null : v.version)}>
              Diff
            </Button>
          )}
          {v.archived ? (
            confirmPurge === v.version ? (
              <>
                <Button size="sm" variant="destructive" disabled={busy} data-testid={`confirm-purge-${v.version}`} onClick={() => { setConfirmPurge(null); onPurge(v.version); }}>
                  Yes, delete forever
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setConfirmPurge(null)}>
                  Cancel
                </Button>
              </>
            ) : (
              <>
                <Button size="sm" variant="outline" disabled={busy} onClick={() => onRestore(v.version)} data-testid={`restore-${v.version}`}>
                  <ArchiveRestore className="h-3.5 w-3.5" /> Restore
                </Button>
                <Button size="sm" variant="ghost" className="text-destructive" disabled={busy} data-testid={`purge-${v.version}`} aria-label={`Delete version ${v.version} forever`} onClick={() => setConfirmPurge(v.version)}>
                  <Trash2 className="h-3.5 w-3.5" /> Delete forever
                </Button>
              </>
            )
          ) : confirm === v.version ? (
            <>
              <Button size="sm" variant="destructive" disabled={busy} data-testid={`confirm-delete-${v.version}`} onClick={() => { setConfirm(null); onDelete(v.version); }}>
                Move to history
              </Button>
              <Button size="sm" variant="ghost" onClick={() => setConfirm(null)}>
                Cancel
              </Button>
            </>
          ) : (
            <Button
              size="sm"
              variant="ghost"
              aria-label={`Delete version ${v.version}`}
              data-testid={`delete-${v.version}`}
              disabled={busy || v.approved || active.length <= 1}
              title={v.approved ? "The approved version can't be deleted" : active.length <= 1 ? "Keep at least one version" : "Delete (kept in history)"}
              onClick={() => setConfirm(v.version)}
            >
              <Trash2 className="h-3.5 w-3.5" />
            </Button>
          )}
        </div>
      </div>
      {diffFor === v.version && (isLoading ? <p className="mt-2 text-xs">Loading diff…</p> : diff && <div className="mt-2"><DiffView diff={diff} /></div>)}
    </div>
  );

  return (
    <div className="space-y-3" data-testid="version-list">
      <div className="space-y-2">{active.map(row)}</div>
      {active.length === 0 && <p className="text-sm text-muted-foreground">No versions yet.</p>}
      {history.length > 0 && (
        <div data-testid="history">
          <button type="button" className="flex items-center gap-1 text-sm font-medium text-muted-foreground hover:text-foreground" onClick={() => setShowHistory(!showHistory)} aria-expanded={showHistory}>
            {showHistory ? <ChevronDown className="h-4 w-4" /> : <ChevronRight className="h-4 w-4" />} History ({history.length} deleted)
          </button>
          {showHistory && (
            <div className="mt-2 space-y-2">
              <p className="text-xs text-muted-foreground">Deleted versions are kept here. They no longer count as versions; you can view or restore them, or delete them forever.</p>
              {history.map(row)}
            </div>
          )}
        </div>
      )}
    </div>
  );
}
