import { ArrowLeft, BedDouble, CheckCircle2, ClipboardCheck, Pencil, TrainFront } from "lucide-react";
import type { Itinerary } from "@/api/types";
import { ItineraryTimeline } from "@/components/ItineraryTimeline";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cityName } from "@/lib/travel";
import { fmtDate, inr } from "@/lib/utils";

interface BookingItem {
  type: string;
  mode?: string;
  label?: string;
  name?: string;
  reference: string;
  status: string;
}

interface Props {
  tripId: string;
  itinerary: Itinerary;
  version: number;
  approvedAt: string | null;
  booking: Record<string, unknown> | null;
  hasNewerDraft: boolean;
  onEdit: () => void;
  onBack: () => void;
}

/** Confirmation view for an approved trip: booking references (simulated), what to verify, and the final day-by-day plan. */
export function ApprovedTrip({ itinerary: it, version, approvedAt, booking, hasNewerDraft, onEdit, onBack }: Props) {
  const items = ((booking as { items?: BookingItem[] } | null)?.items ?? []) as BookingItem[];
  const checklist = it.flags.filter((f) => f.severity !== "info" && f.verify_before_travel);
  const c = it.constraints;
  const route = [c.origin ?? "Start", ...it.city_ids.map((id) => cityName(it, id)), c.origin ?? "Start"].join("  →  ");

  return (
    <div className="space-y-4" data-testid="approved-trip">
      <Button variant="ghost" size="sm" onClick={onBack}>
        <ArrowLeft className="h-4 w-4" /> All trips
      </Button>

      <section className="relative overflow-hidden rounded-2xl bg-gradient-to-br from-emerald-700 to-teal-900 p-5 text-white shadow-soft">
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="inline-flex items-center gap-1.5 rounded-full bg-white/15 px-3 py-1 text-xs font-medium">
              <CheckCircle2 className="h-4 w-4" /> Trip confirmed · version {version}
            </p>
            <h2 className="font-display mt-3 text-2xl font-semibold">{route}</h2>
            <p className="mt-1 text-sm text-white/85">
              {c.start_date ? `${fmtDate(c.start_date)} · ` : ""}
              {c.duration_days} days · approved {approvedAt ? new Date(approvedAt).toLocaleString("en-IN", { dateStyle: "medium", timeStyle: "short" }) : ""}
            </p>
          </div>
          <div className="text-right">
            <p className="text-xs uppercase tracking-widest text-white/70">Total</p>
            <p className="font-display text-3xl font-semibold">{inr(it.budget.total_inr)}</p>
            <p className="text-sm text-white/85">{inr(it.budget.per_person_inr)} per person</p>
          </div>
        </div>
        <p className="mt-3 rounded-lg bg-black/20 p-2 text-xs" role="note">
          Demo mode: these confirmations are <strong>simulated</strong>. Nothing was booked and no payment was taken.
        </p>
      </section>

      {hasNewerDraft && (
        <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-amber-500/50 bg-amber-500/10 p-3 text-sm">
          You have newer unapproved changes after this confirmed version.
          <Button size="sm" variant="outline" onClick={onEdit}>
            Open latest draft
          </Button>
        </div>
      )}

      <div className="grid gap-4 md:grid-cols-2">
        <section className="rounded-2xl border border-border bg-card p-4 shadow-soft">
          <h3 className="font-display mb-2 flex items-center gap-2 text-lg font-semibold">
            <TrainFront className="h-5 w-5 text-primary" /> Booking references
          </h3>
          {items.length === 0 ? (
            <p className="text-sm text-muted-foreground">No booking items recorded.</p>
          ) : (
            <ul className="divide-y divide-border text-sm" data-testid="booking-items">
              {items.map((b) => (
                <li key={b.reference} className="flex items-center justify-between gap-2 py-2">
                  <span className="flex min-w-0 items-center gap-2">
                    {b.type === "stay" ? <BedDouble className="h-4 w-4 text-primary" /> : <TrainFront className="h-4 w-4 text-primary" />}
                    <span className="truncate">{b.type === "stay" ? b.name : `${b.mode}: ${b.label}`}</span>
                  </span>
                  <span className="flex shrink-0 items-center gap-2">
                    <code className="rounded bg-muted px-1.5 py-0.5 text-xs">{b.reference}</code>
                    <Badge variant="warning">{b.status}</Badge>
                  </span>
                </li>
              ))}
            </ul>
          )}
        </section>

        <section className="rounded-2xl border border-border bg-card p-4 shadow-soft">
          <h3 className="font-display mb-2 flex items-center gap-2 text-lg font-semibold">
            <ClipboardCheck className="h-5 w-5 text-accent" /> Before you travel
          </h3>
          {checklist.length === 0 ? (
            <p className="text-sm text-muted-foreground">No permit, closure or altitude items to verify.</p>
          ) : (
            <ul className="space-y-2 text-sm" data-testid="checklist">
              {checklist.map((f, i) => (
                <li key={i} className="flex gap-2">
                  <input type="checkbox" className="mt-1" aria-label={f.message} />
                  <span>{f.message}</span>
                </li>
              ))}
            </ul>
          )}
        </section>
      </div>

      <section>
        <h3 className="font-display mb-2 text-lg font-semibold">Your itinerary</h3>
        <ItineraryTimeline itinerary={it} onSource={() => {}} />
      </section>

      <div className="flex flex-wrap gap-2">
        <Button variant="outline" onClick={onEdit} data-testid="edit-approved">
          <Pencil className="h-4 w-4" /> Make changes (creates a new version)
        </Button>
      </div>
    </div>
  );
}
