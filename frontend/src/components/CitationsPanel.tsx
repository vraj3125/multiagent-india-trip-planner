import type { Itinerary } from "@/api/types";
import { Badge } from "@/components/ui/badge";
import { useSource } from "@/hooks/useTrip";

const TIER = { official: "success", community: "info", blog: "warning" } as const;

export function CitationsPanel({ itinerary, selected, onSelect }: { itinerary: Itinerary; selected: string | null; onSelect: (id: string) => void }) {
  const { data, isLoading, error } = useSource(selected);
  return (
    <div className="space-y-3 text-sm" data-testid="citations">
      {selected && (
        <div className="rounded-md border border-border bg-muted/50 p-3" data-testid="source-detail">
          {isLoading && <p>Loading source…</p>}
          {error && <p className="text-destructive">Could not load this source.</p>}
          {data && (
            <>
              <div className="mb-1 flex flex-wrap items-center gap-2">
                <Badge variant={TIER[data.tier as keyof typeof TIER] ?? "outline"}>{data.tier}</Badge>
                <span className="text-xs text-muted-foreground">fetched {data.fetched_at?.slice(0, 10) ?? "unknown"}</span>
                {data.ttl_days != null && <span className="text-xs text-muted-foreground">TTL {data.ttl_days} d</span>}
              </div>
              <p>{data.text}</p>
              {data.parent_text && <p className="mt-2 text-xs text-muted-foreground">Context: {data.parent_text}</p>}
              <a className="mt-1 block truncate text-xs text-primary underline" href={data.source_url} target="_blank" rel="noreferrer">
                {data.source_url}
              </a>
            </>
          )}
        </div>
      )}
      <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Destination evidence</p>
      <ul className="space-y-1">
        {itinerary.citations.slice(0, 12).map((c, i) => (
          <li key={`${c.chunk_id}-${i}`}>
            <button type="button" className="w-full rounded-md p-2 text-left hover:bg-muted" onClick={() => onSelect(c.chunk_id)}>
              <span className="line-clamp-2">{c.claim}</span>
              <span className="text-xs text-muted-foreground">{c.chunk_id}</span>
            </button>
          </li>
        ))}
      </ul>
      {itinerary.ranked.length > 0 && (
        <>
          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Why these places</p>
          <ul className="space-y-1 text-xs">
            {itinerary.ranked.slice(0, 5).map((r) => (
              <li key={r.destination_id}>{r.explanation}</li>
            ))}
          </ul>
        </>
      )}
    </div>
  );
}
