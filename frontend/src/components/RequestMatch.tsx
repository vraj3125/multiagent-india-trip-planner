import { CheckCircle2, CircleDashed, Info, TriangleAlert } from "lucide-react";
import { useState } from "react";
import type { Itinerary } from "@/api/types";

const STYLE = {
  met: { icon: CheckCircle2, cls: "text-emerald-600", word: "Matches" },
  adjusted: { icon: TriangleAlert, cls: "text-amber-600", word: "Adjusted" },
  unmet: { icon: TriangleAlert, cls: "text-red-600", word: "Not met" },
  assumed: { icon: Info, cls: "text-sky-600", word: "Assumed" },
} as const;

/** "Does the plan match what you asked for?" Every stated requirement is compared with what was delivered. */
export function RequestMatch({ itinerary }: { itinerary: Itinerary }) {
  const checks = itinerary.request_check ?? [];
  const [open, setOpen] = useState(false);
  if (!checks.length) return null;
  const stated = checks.filter((c) => c.status !== "assumed");
  const met = stated.filter((c) => c.status === "met").length;
  const problems = stated.length - met;
  const rows = open ? checks : checks.filter((c) => c.status !== "met");

  return (
    <section className="rounded-xl border border-border bg-card p-3 shadow-soft" aria-label="Request match" data-testid="request-match">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="flex items-center gap-2 text-sm font-semibold">
          {problems === 0 ? <CheckCircle2 className="h-4 w-4 text-emerald-600" /> : <TriangleAlert className="h-4 w-4 text-amber-600" />}
          <span data-testid="request-match-summary">
            {problems === 0 ? `Your plan matches all ${met} things you asked for` : `${met} of ${stated.length} requests met, ${problems} need your attention`}
          </span>
        </p>
        <button type="button" onClick={() => setOpen((o) => !o)} className="text-xs font-medium text-primary underline-offset-2 hover:underline" aria-expanded={open}>
          {open ? "Show only exceptions" : "See every check"}
        </button>
      </div>
      {rows.length > 0 && (
        <ul className="mt-2 grid gap-1.5 sm:grid-cols-2">
          {rows.map((c) => {
            const { icon: Icon, cls, word } = STYLE[c.status];
            return (
              <li key={c.field} className="flex gap-2 rounded-lg bg-muted/50 p-2 text-sm" data-testid={`check-${c.field}`}>
                <Icon className={`mt-0.5 h-4 w-4 shrink-0 ${cls}`} aria-hidden="true" />
                <div className="min-w-0">
                  <p className="font-medium">
                    {c.label} <span className={`text-xs font-semibold ${cls}`}>{word}</span>
                  </p>
                  <p className="text-xs text-muted-foreground">
                    {c.status === "assumed" ? "Not specified" : `You asked: ${c.requested}`} · Plan: {c.delivered}
                  </p>
                  {c.note && <p className="mt-0.5 text-xs">{c.note}</p>}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      {rows.length === 0 && (
        <p className="mt-2 flex items-center gap-1.5 text-xs text-muted-foreground">
          <CircleDashed className="h-3.5 w-3.5" /> Nothing to flag. Open "See every check" for the full list.
        </p>
      )}
    </section>
  );
}
