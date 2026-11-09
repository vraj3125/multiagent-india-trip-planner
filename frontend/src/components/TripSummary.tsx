import { ArrowRight, CalendarDays, Users } from "lucide-react";
import type { Comfort, Itinerary } from "@/api/types";
import { ComfortSelect } from "@/components/ComfortSelect";
import { cityName } from "@/lib/travel";
import { fmtDate, inr } from "@/lib/utils";

interface Props {
  itinerary: Itinerary;
  onComfort: (c: Comfort) => void;
  busy?: boolean;
}

export function TripSummary({ itinerary: it, onComfort, busy }: Props) {
  const c = it.constraints;
  const t = c.travellers;
  const origin = c.origin ?? "Start";
  const route = [origin, ...it.city_ids.map((id) => cityName(it, id)), origin];
  const people = [t?.adults && `${t.adults} adult${t.adults > 1 ? "s" : ""}`, t?.seniors && `${t.seniors} senior${t.seniors > 1 ? "s" : ""}`, t?.children && `${t.children} child${t.children > 1 ? "ren" : ""}`]
    .filter(Boolean)
    .join(", ");
  const last = it.days[it.days.length - 1]?.date;
  const over = it.budget.overrun_inr > 0;

  return (
    <section className="sunset relative overflow-hidden rounded-2xl p-5 text-white shadow-soft" aria-label="Trip summary" data-testid="summary">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <p className="text-xs uppercase tracking-widest text-white/70">Your trip</p>
          <h2 className="font-display mt-1 flex flex-wrap items-center gap-x-2 text-2xl font-semibold" data-testid="route">
            {route.map((r, i) => (
              <span key={i} className="flex items-center gap-2">
                {r}
                {i < route.length - 1 && <ArrowRight className="h-4 w-4 text-white/60" />}
              </span>
            ))}
          </h2>
          <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-white/85">
            <span className="inline-flex items-center gap-1.5">
              <CalendarDays className="h-4 w-4" />
              {c.start_date ? `${fmtDate(c.start_date)} – ${fmtDate(last)}` : `${c.duration_days} days`}
            </span>
            <span className="inline-flex items-center gap-1.5">
              <Users className="h-4 w-4" />
              {people}
            </span>
          </p>
        </div>
        <div className="text-right">
          <p className="text-xs uppercase tracking-widest text-white/70">Estimated total</p>
          <p className="font-display text-3xl font-semibold" data-testid="summary-total">
            {inr(it.budget.total_inr)}
          </p>
          <p className="text-sm text-white/85">
            {inr(it.budget.per_person_inr)} per person{it.budget.cap_inr ? ` · budget ${inr(it.budget.cap_inr)}` : ""}
          </p>
          {over && <p className="mt-1 rounded bg-red-500/30 px-2 py-0.5 text-xs">Over budget by {inr(it.budget.overrun_inr)}</p>}
        </div>
      </div>
      <div className="mt-4 flex flex-wrap items-center gap-3 border-t border-white/20 pt-3">
        <span className="text-sm text-white/85">Stay and food budget</span>
        <div className="rounded-lg bg-card text-foreground">
          <ComfortSelect value={(c.comfort ?? "auto") as Comfort} onChange={onComfort} disabled={busy} />
        </div>
      </div>
    </section>
  );
}
