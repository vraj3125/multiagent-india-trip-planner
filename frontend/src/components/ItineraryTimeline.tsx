import { BedDouble, BookOpen, Bus, CheckCircle2, Cloud, CloudDrizzle, CloudRain, Car, ExternalLink, Landmark, Lock, Plane, Snowflake, Sun, TrainFront, Utensils } from "lucide-react";
import type { Activity, Day, DayWeatherSummary, Itinerary } from "@/api/types";
import { ProvenanceBadge } from "@/components/ProvenanceBadge";
import { Badge } from "@/components/ui/badge";
import { cityName, mapsLink, modeOf } from "@/lib/travel";
import { cn, fmtDate, fmtMin, inr } from "@/lib/utils";

const DAY_COLORS = ["#0f5257", "#e8590c", "#5f3dc4", "#2b8a3e", "#c2255c", "#1864ab", "#e67700"];

function WeatherChip({ w }: { w: DayWeatherSummary }) {
  const Icon = w.temp_max_c < 8 ? Snowflake : w.precip_mm >= 10 ? CloudRain : w.precip_mm >= 1 ? CloudDrizzle : w.temp_max_c >= 30 ? Sun : Cloud;
  return (
    <span
      className="inline-flex items-center gap-1.5 rounded-full bg-sky px-2.5 py-1 text-xs font-medium"
      title={w.basis === "typical" ? "Typical conditions from last year's observations (no live forecast this far ahead)" : "Live forecast"}
      data-testid="weather-chip"
    >
      <Icon className="h-3.5 w-3.5" />
      {Math.round(w.temp_min_c)}–{Math.round(w.temp_max_c)}°C · {w.precip_mm < 1 ? "dry" : `${Math.round(w.precip_mm)} mm`}
      <Badge variant="outline" className="ml-0.5 px-1.5 py-0 text-[10px]">
        {w.basis === "typical" ? "typical" : "forecast"}
      </Badge>
    </span>
  );
}

function MapsLink({ lat, lon, label }: { lat: number; lon: number; label: string }) {
  return (
    <a
      className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline"
      href={mapsLink(lat, lon, label)}
      target="_blank"
      rel="noreferrer"
      aria-label={`Open ${label} in Maps`}
    >
      <ExternalLink className="h-3 w-3" /> Maps
    </a>
  );
}

function LegRow({ a }: { a: Activity }) {
  const mode = modeOf(a.name);
  const Icon = mode === "train" ? TrainFront : mode === "flight" ? Plane : mode === "bus" ? Bus : Car;
  return (
    <li className="flex items-center gap-3 rounded-lg bg-muted/60 px-3 py-2 text-sm" data-testid={`activity-${a.id}`}>
      <Icon className="h-4 w-4 text-primary" />
      <span className="font-mono text-xs text-muted-foreground">{fmtMin(a.start_min)}</span>
      <span className="min-w-0 flex-1 truncate">{a.name}</span>
      {a.cost_inr ? (
        <span className="flex items-center gap-1.5 text-xs">
          {inr(a.cost_inr)} <ProvenanceBadge prov={a.cost_prov} />
        </span>
      ) : null}
    </li>
  );
}

function MealRow({ a, onSource }: { a: Activity; onSource: (id: string) => void }) {
  return (
    <li className="rounded-xl border border-amber-500/30 bg-amber-500/5 p-3" data-testid={`activity-${a.id}`}>
      <div className="flex items-center gap-2 text-sm font-medium">
        <Utensils className="h-4 w-4 text-accent" />
        <span className="font-mono text-xs text-muted-foreground">{fmtMin(a.start_min)}</span>
        {a.name}
      </div>
      {a.suggestions.length === 0 ? (
        <p className="mt-1 text-xs text-muted-foreground">Pick a spot near your last stop.</p>
      ) : (
        <ul className="mt-2 grid gap-2 sm:grid-cols-3" data-testid="lunch-picks">
          {a.suggestions.map((s) => (
            <li key={s.name} className="rounded-lg border border-border bg-card p-2.5 text-xs shadow-sm">
              <p className="font-semibold leading-snug">{s.name}</p>
              <p className="mt-0.5 text-muted-foreground">
                {[s.cuisine, s.distance_m != null ? `${s.distance_m >= 1000 ? (s.distance_m / 1000).toFixed(1) + " km" : s.distance_m + " m"} away` : null]
                  .filter(Boolean)
                  .join(" · ")}
              </p>
              <p className="mt-1">{s.price_note}</p>
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
                {s.veg_friendly && <Badge variant="success">veg-friendly</Badge>}
                <ProvenanceBadge prov={s.prov} />
                <MapsLink lat={s.lat} lon={s.lon} label={s.name} />
              </div>
            </li>
          ))}
        </ul>
      )}
      {a.source_ids?.[0] && (
        <button type="button" className="sr-only" onClick={() => onSource(a.source_ids[0])}>
          source
        </button>
      )}
    </li>
  );
}

function SightRow({ a, onSource }: { a: Activity; onSource: (id: string) => void }) {
  const free = (a.cost_inr ?? 0) === 0;
  return (
    <li className="rounded-xl border border-border bg-card p-3 shadow-sm" data-testid={`activity-${a.id}`}>
      <div className="flex items-start gap-3">
        <span className="mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-full bg-primary/10 text-primary">
          <Landmark className="h-4.5 w-4.5" />
        </span>
        <div className="min-w-0 flex-1">
          <div className="flex flex-wrap items-center gap-2">
            <span className="font-semibold">{a.name}</span>
            {a.locked && <Lock className="h-3.5 w-3.5 text-muted-foreground" aria-label="locked" />}
            {a.status === "completed" && <CheckCircle2 className="h-3.5 w-3.5 text-emerald-600" aria-label="completed" />}
          </div>
          <p className="font-mono text-xs text-muted-foreground">
            {fmtMin(a.start_min)}–{fmtMin(a.end_min)}
          </p>
          <div className="mt-1.5 flex flex-wrap items-center gap-2 text-xs">
            {free ? (
              <Badge variant="success">Usually free</Badge>
            ) : (
              <span className="font-medium">{inr(a.cost_inr)} for the group</span>
            )}
            <ProvenanceBadge prov={a.cost_prov} />
            {a.cost_note && <span className="text-muted-foreground">{a.cost_note}</span>}
          </div>
        </div>
        <div className="flex shrink-0 flex-col items-end gap-1.5">
          {a.lat != null && a.lon != null && <MapsLink lat={a.lat} lon={a.lon} label={a.name} />}
          {a.source_ids?.[0] && (
            <button
              type="button"
              className="text-muted-foreground hover:text-primary"
              title="Show source"
              aria-label={`Show source for ${a.name}`}
              onClick={() => onSource(a.source_ids[0])}
            >
              <BookOpen className="h-4 w-4" />
            </button>
          )}
        </div>
      </div>
    </li>
  );
}

function DayCard({ d, it, onSource, last }: { d: Day; it: Itinerary; onSource: (id: string) => void; last: boolean }) {
  const hotel = it.hotels[d.city_id];
  const color = DAY_COLORS[d.index % DAY_COLORS.length];
  const notes = d.notes.filter((n) => !n.startsWith("Stay:"));
  return (
    <article className="rise overflow-hidden rounded-2xl border border-border bg-card shadow-soft" data-testid={`day-${d.index + 1}`}>
      <header className="flex flex-wrap items-center justify-between gap-2 border-b border-border px-4 py-3" style={{ background: `linear-gradient(90deg, ${color}14, transparent)` }}>
        <div className="flex items-center gap-3">
          <span className="rounded-lg px-3 py-1 text-sm font-semibold text-white" style={{ background: color }}>
            Day {d.index + 1}
          </span>
          <div>
            <p className="font-display text-lg font-semibold leading-tight">{cityName(it, d.city_id)}</p>
            <p className="text-xs text-muted-foreground">{fmtDate(d.date)}</p>
          </div>
        </div>
        {d.weather && <WeatherChip w={d.weather} />}
      </header>
      <div className="space-y-2 p-4">
        <ul className="space-y-2">
          {d.activities.map((a) =>
            a.kind === "meal" ? (
              <MealRow key={a.id} a={a} onSource={onSource} />
            ) : a.kind === "attraction" ? (
              <SightRow key={a.id} a={a} onSource={onSource} />
            ) : a.id.includes("-leg") ? (
              <LegRow key={a.id} a={a} />
            ) : (
              <li key={a.id} className="pl-4 text-xs text-muted-foreground" data-testid={`activity-${a.id}`}>
                {fmtMin(a.start_min)} · {a.name} ({a.travel_min ?? Math.max(0, a.end_min - a.start_min)} min)
              </li>
            ),
          )}
        </ul>
        {notes.map((n) => (
          <p key={n} className="text-xs text-muted-foreground">
            {n}
          </p>
        ))}
        {hotel && !last && (
          <div className="mt-1 flex flex-wrap items-center gap-3 rounded-xl bg-sky p-3 text-sm" data-testid="tonight">
            <BedDouble className="h-5 w-5 text-primary" />
            <div className="min-w-0 flex-1">
              <p className="font-medium">Tonight: {hotel.name}</p>
              <p className="text-xs text-muted-foreground">
                {inr(hotel.price_per_night_inr)} + {hotel.gst_pct}% GST per night
              </p>
            </div>
            <ProvenanceBadge prov={hotel.prov} />
            <MapsLink lat={hotel.lat} lon={hotel.lon} label={hotel.name} />
          </div>
        )}
      </div>
    </article>
  );
}

export function ItineraryTimeline({ itinerary, onSource }: { itinerary: Itinerary; onSource: (id: string) => void }) {
  return (
    <div className={cn("space-y-4")} data-testid="timeline">
      {itinerary.partial && (
        <div role="alert" className="rounded-xl border border-amber-500/50 bg-amber-500/10 p-3 text-sm">
          Partial plan: some checks could not be fully satisfied. Review the warnings before approving.
        </div>
      )}
      {itinerary.days.map((d, i) => (
        <DayCard key={d.index} d={d} it={itinerary} onSource={onSource} last={i === itinerary.days.length - 1} />
      ))}
    </div>
  );
}
