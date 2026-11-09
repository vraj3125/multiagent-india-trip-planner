import { CalendarDays, CheckCircle2, FileEdit, Users } from "lucide-react";
import { useState } from "react";
import { api } from "@/api/client";
import type { Itinerary, TripListItem, TripResponse } from "@/api/types";
import { ApprovedTrip } from "@/components/ApprovedTrip";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { useTrips } from "@/hooks/useTrip";
import { fmtDate, inr } from "@/lib/utils";
import { useTripStore } from "@/store/trip";

function TripCard({ t, onOpen, approved }: { t: TripListItem; onOpen: () => void; approved: boolean }) {
  const route = [t.origin, ...t.cities].filter(Boolean).join(" → ");
  return (
    <button
      type="button"
      onClick={onOpen}
      data-testid={`trip-card-${t.trip_id}`}
      className="rise w-full rounded-2xl border border-border bg-card p-4 text-left shadow-soft transition hover:-translate-y-0.5 hover:shadow-md"
    >
      <div className="flex items-start justify-between gap-2">
        <h3 className="font-display text-lg font-semibold leading-snug">{route || "Trip"}</h3>
        {approved ? (
          <Badge variant="success">
            <CheckCircle2 className="mr-1 h-3 w-3" /> Approved v{t.approved_version}
          </Badge>
        ) : (
          <Badge variant="outline">
            <FileEdit className="mr-1 h-3 w-3" /> Draft v{t.current_version}
          </Badge>
        )}
      </div>
      <p className="mt-2 flex flex-wrap items-center gap-x-4 gap-y-1 text-sm text-muted-foreground">
        <span className="inline-flex items-center gap-1">
          <CalendarDays className="h-4 w-4" /> {t.start_date ? fmtDate(t.start_date) : "Dates open"} · {t.duration_days} days
        </span>
        <span className="inline-flex items-center gap-1">
          <Users className="h-4 w-4" /> {t.travellers}
        </span>
      </p>
      <p className="mt-2 font-semibold">{inr(t.total_inr)}</p>
      {approved && t.approved_at && <p className="text-xs text-muted-foreground">Approved {new Date(t.approved_at).toLocaleDateString("en-IN", { dateStyle: "medium" })}</p>}
      {approved && t.current_version !== t.approved_version && <p className="mt-1 text-xs text-amber-700 dark:text-amber-300">Newer unapproved changes exist (v{t.current_version})</p>}
    </button>
  );
}

interface Detail {
  trip: TripResponse;
  approved: Itinerary;
}

export function TripsPage() {
  const { data: trips = [], isLoading } = useTrips();
  const [detail, setDetail] = useState<Detail | null>(null);
  const store = useTripStore;

  const approved = trips.filter((t) => t.status === "booked_simulated");
  const drafts = trips.filter((t) => t.status !== "booked_simulated");

  async function openTrip(t: TripListItem) {
    const trip = await api.trip(t.trip_id);
    if (t.status === "booked_simulated" && trip.approved_version) {
      setDetail({ trip, approved: await api.version(t.trip_id, trip.approved_version) });
      return;
    }
    if (trip.itinerary) {
      store.getState().setTrip(t.trip_id, trip.itinerary, trip.status, { version: trip.approved_version ?? null, at: trip.approved_at ?? null, booking: (trip.booking as Record<string, unknown> | null) ?? null });
      store.getState().setView("plan");
    }
  }

  function editFromApproved(d: Detail) {
    const s = store.getState();
    if (d.trip.itinerary) s.setTrip(d.trip.trip_id, d.trip.itinerary, d.trip.status, { version: d.trip.approved_version ?? null, at: d.trip.approved_at ?? null, booking: (d.trip.booking as Record<string, unknown> | null) ?? null });
    s.setView("plan");
  }

  // Right after approving, open that trip's confirmation automatically (once)
  const fresh = store((s) => s.justApproved);
  const current = {
    id: store((s) => s.tripId),
    v: store((s) => s.approvedVersion),
    at: store((s) => s.approvedAt),
    booking: store((s) => s.booking),
    it: store((s) => s.itinerary),
  };
  const justApproved = !detail && fresh && !!current.id && !!current.v && !!current.it;

  if (detail || justApproved) {
    const d = detail;
    const it = d ? d.approved : (current.it as Itinerary);
    const version = d ? (d.trip.approved_version as number) : (current.v as number);
    return (
      <ApprovedTrip
        tripId={d ? d.trip.trip_id : (current.id as string)}
        itinerary={it}
        version={version}
        approvedAt={d ? (d.trip.approved_at ?? null) : current.at}
        booking={d ? ((d.trip.booking as Record<string, unknown> | null) ?? null) : current.booking}
        hasNewerDraft={d ? (d.trip.version ?? 0) > version : false}
        onEdit={() => {
          store.getState().setJustApproved(false);
          if (d) editFromApproved(d);
          else store.getState().setView("plan");
        }}
        onBack={() => {
          setDetail(null);
          store.getState().setJustApproved(false);
        }}
      />
    );
  }

  return (
    <div className="space-y-8" data-testid="trips-page">
      <section>
        <h2 className="font-display mb-3 flex items-center gap-2 text-2xl font-semibold">
          <CheckCircle2 className="h-6 w-6 text-emerald-600" /> Approved trips
        </h2>
        {isLoading && <p className="text-sm text-muted-foreground">Loading…</p>}
        {!isLoading && approved.length === 0 && <p className="rounded-xl border border-dashed border-border p-6 text-sm text-muted-foreground">No approved trips yet. Approve a plan and it shows up here with its booking confirmation.</p>}
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {approved.map((t) => (
            <TripCard key={t.trip_id} t={t} approved onOpen={() => openTrip(t)} />
          ))}
        </div>
      </section>
      <section>
        <h2 className="font-display mb-3 flex items-center gap-2 text-2xl font-semibold">
          <FileEdit className="h-6 w-6 text-primary" /> Drafts
        </h2>
        {!isLoading && drafts.length === 0 && <p className="text-sm text-muted-foreground">No drafts.</p>}
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {drafts.map((t) => (
            <TripCard key={t.trip_id} t={t} approved={false} onOpen={() => openTrip(t)} />
          ))}
        </div>
      </section>
      <Button variant="outline" onClick={() => store.getState().setView("plan")}>
        Back to planning
      </Button>
    </div>
  );
}
