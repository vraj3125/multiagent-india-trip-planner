import { BedDouble, Check, ExternalLink, Utensils } from "lucide-react";
import type { Itinerary } from "@/api/types";
import { ProvenanceBadge } from "@/components/ProvenanceBadge";
import { Badge } from "@/components/ui/badge";
import { Button } from "@/components/ui/button";
import { cityName, mapsLink } from "@/lib/travel";
import { inr } from "@/lib/utils";

interface Props {
  itinerary: Itinerary;
  onChoose: (message: string) => void;
  busy?: boolean;
}

/** Hotel options per city (priced by the chosen budget) and lunch picks per day, each with a Maps link. */
export function StayFoodPanel({ itinerary: it, onChoose, busy }: Props) {
  const meals = it.days.flatMap((d) =>
    d.activities.filter((a) => a.kind === "meal" && a.suggestions.length).map((a) => ({ day: d.index + 1, city: d.city_id, a })),
  );
  return (
    <div className="space-y-6" data-testid="stay-food">
      <section>
        <h3 className="font-display mb-2 flex items-center gap-2 text-lg font-semibold">
          <BedDouble className="h-5 w-5 text-primary" /> Where to stay
        </h3>
        {Object.entries(it.hotel_options).map(([city, opts]) => (
          <div key={city} className="mb-4">
            <p className="mb-2 text-sm font-medium text-muted-foreground">{cityName(it, city)}</p>
            <div className="grid gap-2 sm:grid-cols-2">
              {opts.map((h) => {
                const chosen = it.hotels[city]?.id === h.id;
                return (
                  <div key={h.id} className={`rounded-xl border p-3 text-sm ${chosen ? "border-primary bg-primary/5" : "border-border bg-card"}`} data-testid={`hotel-${h.id}`}>
                    <div className="flex items-start justify-between gap-2">
                      <p className="font-semibold leading-snug">{h.name}</p>
                      {chosen && (
                        <Badge variant="success">
                          <Check className="mr-0.5 h-3 w-3" /> Selected
                        </Badge>
                      )}
                    </div>
                    <p className="mt-1">
                      {inr(h.price_per_night_inr)} <span className="text-xs text-muted-foreground">+ {h.gst_pct}% GST per night</span>
                    </p>
                    <div className="mt-1.5 flex flex-wrap gap-1">
                      {h.amenities.slice(0, 5).map((a) => (
                        <Badge key={a} variant="outline">
                          {a.replace(/_/g, " ")}
                        </Badge>
                      ))}
                    </div>
                    <div className="mt-2 flex flex-wrap items-center gap-2">
                      <ProvenanceBadge prov={h.prov} />
                      <a className="inline-flex items-center gap-1 text-xs font-medium text-primary hover:underline" href={mapsLink(h.lat, h.lon, h.name)} target="_blank" rel="noreferrer">
                        <ExternalLink className="h-3 w-3" /> Maps
                      </a>
                      {!chosen && (
                        <Button size="sm" variant="outline" className="ml-auto" disabled={busy} onClick={() => onChoose(`choose hotel ${h.name}`)}>
                          Choose
                        </Button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          </div>
        ))}
      </section>

      <section>
        <h3 className="font-display mb-2 flex items-center gap-2 text-lg font-semibold">
          <Utensils className="h-5 w-5 text-accent" /> Lunch picks
        </h3>
        {meals.length === 0 && <p className="text-sm text-muted-foreground">Lunch picks appear on days with sightseeing.</p>}
        <div className="space-y-3">
          {meals.map(({ day, city, a }) => (
            <div key={a.id} className="rounded-xl border border-border bg-card p-3">
              <p className="mb-2 text-sm font-medium">
                Day {day} · {cityName(it, city)} <span className="text-muted-foreground">· {a.name}</span>
              </p>
              <ul className="grid gap-2 sm:grid-cols-3">
                {a.suggestions.map((s) => (
                  <li key={s.name} className="rounded-lg bg-muted/50 p-2 text-xs">
                    <p className="font-semibold">{s.name}</p>
                    <p className="text-muted-foreground">{[s.cuisine, s.distance_m != null ? `${s.distance_m} m away` : null].filter(Boolean).join(" · ")}</p>
                    <p className="mt-0.5">{s.price_note}</p>
                    <div className="mt-1 flex items-center gap-1.5">
                      <ProvenanceBadge prov={s.prov} />
                      <a className="inline-flex items-center gap-1 font-medium text-primary hover:underline" href={mapsLink(s.lat, s.lon, s.name)} target="_blank" rel="noreferrer">
                        <ExternalLink className="h-3 w-3" /> Maps
                      </a>
                    </div>
                  </li>
                ))}
              </ul>
            </div>
          ))}
        </div>
        <p className="mt-2 text-xs text-muted-foreground">
          Restaurant names come from OpenStreetMap when available; meal prices are estimates for your chosen budget level.
        </p>
      </section>
    </div>
  );
}
