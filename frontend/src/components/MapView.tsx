import "leaflet/dist/leaflet.css";
import { useEffect } from "react";
import { CircleMarker, MapContainer, Polyline, Popup, TileLayer, useMap } from "react-leaflet";
import type { LatLngBoundsExpression, LatLngTuple } from "leaflet";
import type { Itinerary } from "@/api/types";
import { mapsLink } from "@/lib/travel";

const COLORS = ["#0f5257", "#e8590c", "#5f3dc4", "#2b8a3e", "#c2255c", "#1864ab", "#e67700"];

function Fit({ bounds }: { bounds: LatLngBoundsExpression | null }) {
  const map = useMap();
  useEffect(() => {
    if (bounds) map.fitBounds(bounds, { padding: [24, 24], maxZoom: 12 });
  }, [bounds, map]);
  return null;
}

function Pop({ title, sub, lat, lon }: { title: string; sub?: string; lat: number; lon: number }) {
  return (
    <Popup>
      <strong>{title}</strong>
      {sub && <div>{sub}</div>}
      <a href={mapsLink(lat, lon, title)} target="_blank" rel="noreferrer">
        Open in Google Maps
      </a>
    </Popup>
  );
}

export function MapView({ itinerary, height = 460 }: { itinerary: Itinerary; height?: number }) {
  const days = itinerary.days.map((d) => ({ index: d.index, points: d.activities.filter((a) => a.kind === "attraction" && a.lat != null && a.lon != null) }));
  const hotels = Object.values(itinerary.hotels);
  const lunches = itinerary.days.flatMap((d) => d.activities.filter((a) => a.kind === "meal").flatMap((a) => a.suggestions.map((s) => ({ ...s, day: d.index }))));
  const cityRoute: LatLngTuple[] = itinerary.city_ids
    .map((c) => itinerary.hotels[c])
    .filter(Boolean)
    .map((h) => [h.lat, h.lon] as LatLngTuple);
  const all: LatLngTuple[] = [...days.flatMap((d) => d.points.map((p) => [p.lat!, p.lon!] as LatLngTuple)), ...cityRoute];
  const bounds: LatLngBoundsExpression | null = all.length ? (all as LatLngBoundsExpression) : null;

  return (
    <div>
      <div style={{ height }} data-testid="map" className="overflow-hidden rounded-2xl border border-border">
        <MapContainer center={[23.5, 79]} zoom={5} scrollWheelZoom={false}>
          <TileLayer attribution="&copy; OpenStreetMap contributors" url="https://tile.openstreetmap.org/{z}/{x}/{y}.png" />
          <Fit bounds={bounds} />
          {cityRoute.length > 1 && <Polyline positions={cityRoute} pathOptions={{ color: "#868e96", dashArray: "6 6", weight: 2 }} />}
          {days.map((d) => {
            const color = COLORS[d.index % COLORS.length];
            return (
              <span key={d.index}>
                {d.points.length > 1 && <Polyline positions={d.points.map((p) => [p.lat!, p.lon!] as LatLngTuple)} pathOptions={{ color, weight: 3 }} />}
                {d.points.map((p) => (
                  <CircleMarker key={p.id} center={[p.lat!, p.lon!]} radius={8} pathOptions={{ color, fillColor: color, fillOpacity: 0.9 }}>
                    <Pop title={p.name} sub={`Day ${d.index + 1}`} lat={p.lat!} lon={p.lon!} />
                  </CircleMarker>
                ))}
              </span>
            );
          })}
          {lunches.map((s, i) => (
            <CircleMarker key={`${s.name}-${i}`} center={[s.lat, s.lon]} radius={5} pathOptions={{ color: "#e8590c", fillColor: "#ffd8a8", fillOpacity: 1 }}>
              <Pop title={s.name} sub={`Lunch pick · day ${s.day + 1} · ${s.price_note}`} lat={s.lat} lon={s.lon} />
            </CircleMarker>
          ))}
          {hotels.map((h) => (
            <CircleMarker key={h.id} center={[h.lat, h.lon]} radius={7} pathOptions={{ color: "#212529", fillColor: "#fff", fillOpacity: 1, weight: 3 }}>
              <Pop title={h.name} sub="Your stay" lat={h.lat} lon={h.lon} />
            </CircleMarker>
          ))}
        </MapContainer>
      </div>
      <ul className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-muted-foreground" aria-label="Map legend">
        <li>● Sights (coloured by day)</li>
        <li className="text-accent">● Lunch picks</li>
        <li>○ Hotels</li>
        <li>┄ Route between cities</li>
      </ul>
    </div>
  );
}
