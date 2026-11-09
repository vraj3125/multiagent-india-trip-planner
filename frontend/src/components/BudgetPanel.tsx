import { Cell, Pie, PieChart, ResponsiveContainer, Tooltip } from "recharts";
import type { Itinerary } from "@/api/types";
import { ProvenanceBadge } from "@/components/ProvenanceBadge";
import { inr } from "@/lib/utils";

const COLORS = ["#d9480f", "#0b7285", "#5f3dc4", "#2b8a3e", "#c2255c", "#e67700"];

export function BudgetPanel({ itinerary }: { itinerary: Itinerary }) {
  const b = itinerary.budget;
  const data = b.lines.filter((l) => l.amount_inr > 0).map((l) => ({ name: l.category.replace("_", " "), value: l.amount_inr }));
  return (
    <div className="space-y-3 text-sm" data-testid="budget">
      <div className="flex flex-wrap items-baseline gap-x-4 gap-y-1">
        <span className="text-2xl font-semibold" data-testid="budget-total">
          {inr(b.total_inr)}
        </span>
        <span className="text-muted-foreground">{inr(b.per_person_inr)} per person</span>
        {b.cap_inr != null && <span className="text-muted-foreground">cap {inr(b.cap_inr)}</span>}
      </div>
      {b.overrun_inr > 0 && (
        <div role="alert" className="rounded-md border border-destructive/50 bg-destructive/10 p-2">
          Over budget by {inr(b.overrun_inr)}.
        </div>
      )}
      <div className="h-44">
        <ResponsiveContainer width="100%" height="100%">
          <PieChart>
            <Pie data={data} dataKey="value" nameKey="name" innerRadius={40} outerRadius={70} isAnimationActive={false}>
              {data.map((_, i) => (
                <Cell key={i} fill={COLORS[i % COLORS.length]} />
              ))}
            </Pie>
            <Tooltip formatter={(v: number) => inr(v)} />
          </PieChart>
        </ResponsiveContainer>
      </div>
      <ul className="divide-y divide-border">
        {b.lines.map((l) => (
          <li key={l.category} className="flex items-center justify-between gap-2 py-1.5">
            <span className="capitalize">{l.category.replace("_", " ")}</span>
            <span className="flex items-center gap-2">
              {inr(l.amount_inr)} <ProvenanceBadge prov={l.prov} />
            </span>
          </li>
        ))}
      </ul>
      {Object.values(itinerary.hotels).map((h) => (
        <p key={h.id} className="flex flex-wrap items-center gap-2 text-xs text-muted-foreground">
          {h.name}: {inr(h.price_per_night_inr)} + {h.gst_pct}% GST per night <ProvenanceBadge prov={h.prov} />
        </p>
      ))}
      {b.swap_suggestions.length > 0 && (
        <div>
          <p className="text-xs font-semibold uppercase tracking-wide text-muted-foreground">Cheaper alternatives</p>
          <ul className="list-disc pl-4 text-xs">
            {b.swap_suggestions.map((s) => (
              <li key={s}>{s}</li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}
