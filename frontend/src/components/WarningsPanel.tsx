import { AlertTriangle, Info, OctagonAlert } from "lucide-react";
import type { Itinerary } from "@/api/types";
import { ProvenanceBadge } from "@/components/ProvenanceBadge";
import { Badge } from "@/components/ui/badge";

const ORDER = { block: 0, warn: 1, info: 2 } as const;
const ICON = { block: OctagonAlert, warn: AlertTriangle, info: Info } as const;
const VARIANT = { block: "danger", warn: "warning", info: "info" } as const;

export function WarningsPanel({ itinerary }: { itinerary: Itinerary }) {
  const flags = [...itinerary.flags].sort((a, b) => ORDER[a.severity] - ORDER[b.severity]);
  const blockers = itinerary.violations.filter((v) => v.severity !== "info");
  return (
    <div className="space-y-2 text-sm" data-testid="warnings">
      {itinerary.warnings.map((w) => (
        <p key={w} className="rounded-md border border-amber-500/40 bg-amber-500/10 p-2">
          {w}
        </p>
      ))}
      {flags.length === 0 && <p className="text-muted-foreground">No permit, closure or altitude flags for this plan.</p>}
      {flags.map((f, i) => {
        const Icon = ICON[f.severity];
        return (
          <div key={`${f.message}-${i}`} className="rounded-md border border-border p-2">
            <div className="mb-1 flex flex-wrap items-center gap-1.5">
              <Icon className="h-4 w-4" />
              <Badge variant={VARIANT[f.severity]}>{f.kind}</Badge>
              <Badge variant="outline">{f.source_tier}</Badge>
              <ProvenanceBadge prov={f.prov} />
              {f.verify_before_travel && <Badge variant="warning">verify before travel</Badge>}
            </div>
            <p>{f.message}</p>
          </div>
        );
      })}
      {blockers.length > 0 && (
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Verification findings</p>
          <ul className="list-disc pl-4 text-xs">
            {blockers.map((v, i) => (
              <li key={i}>
                [{v.responsible_agent}] {v.detail}
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
