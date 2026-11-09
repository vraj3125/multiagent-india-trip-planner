import type { Prov } from "@/api/types";
import { Badge } from "@/components/ui/badge";

const MAP = {
  LIVE_API: { label: "LIVE", variant: "success" },
  VERIFIED_STATIC: { label: "VERIFIED", variant: "info" },
  ESTIMATED: { label: "ESTIMATED", variant: "warning" },
  AI_GENERATED: { label: "AI", variant: "purple" },
} as const;

export function ProvenanceBadge({ prov }: { prov?: Prov | null }) {
  const key = (prov?.provenance ?? "ESTIMATED") as keyof typeof MAP;
  const m = MAP[key] ?? MAP.ESTIMATED;
  const title = [prov?.source_url && `source: ${prov.source_url}`, prov?.fetched_at && `fetched: ${prov.fetched_at}`].filter(Boolean).join(" | ");
  return (
    <Badge variant={m.variant} title={title || "no source recorded"} data-testid="prov-badge">
      {m.label}
    </Badge>
  );
}
