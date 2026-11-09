import type { DiffPayload, DisruptionKind, Itinerary, SourceChunk, TripListItem, TripResponse, VersionInfo } from "./types";

const BASE = (import.meta.env.VITE_API_BASE as string | undefined)?.replace(/\/$/, "") || "/api";

async function call<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${BASE}${path}`, {
    headers: { "Content-Type": "application/json" },
    ...init,
  });
  if (!res.ok) {
    let detail = res.statusText;
    try {
      detail = (await res.json()).detail ?? detail;
    } catch {
      /* non-JSON error body */
    }
    throw new Error(typeof detail === "string" ? detail : JSON.stringify(detail));
  }
  return res.json() as Promise<T>;
}

const post = <T,>(path: string, body: unknown) => call<T>(path, { method: "POST", body: JSON.stringify(body) });

export const api = {
  plan: (message: string, tripId: string) => post<TripResponse>("/trips/plan", { message, trip_id: tripId }),
  edit: (tripId: string, message: string) => post<TripResponse>(`/trips/${tripId}/edit`, { message }),
  approve: (tripId: string, approved = true) => post<TripResponse>(`/trips/${tripId}/approve`, { approved }),
  event: (tripId: string, type: DisruptionKind, startDay = 1) =>
    post<TripResponse>(`/trips/${tripId}/events`, { type, severity: type === "road_closure" ? "high" : "medium", start_day: startDay }),
  trip: (tripId: string) => call<TripResponse>(`/trips/${tripId}`),
  trips: () => call<TripListItem[]>("/trips"),
  archiveVersion: (tripId: string, v: number) => call<VersionInfo[]>(`/trips/${tripId}/versions/${v}`, { method: "DELETE" }),
  purgeVersion: (tripId: string, v: number) => call<VersionInfo[]>(`/trips/${tripId}/versions/${v}/permanent`, { method: "DELETE" }),
  restoreVersion: (tripId: string, v: number) => post<VersionInfo[]>(`/trips/${tripId}/versions/${v}/restore`, {}),
  versions: (tripId: string) => call<VersionInfo[]>(`/trips/${tripId}/versions`),
  version: (tripId: string, v: number) => call<Itinerary>(`/trips/${tripId}/versions/${v}`),
  diff: (tripId: string, v: number) => call<DiffPayload>(`/trips/${tripId}/versions/${v}/diff`),
  source: (chunkId: string) => call<SourceChunk>(`/sources/${encodeURIComponent(chunkId)}`),
  streamUrl: (tripId: string) => `${BASE}/trips/${tripId}/stream`,
};

/** Client-generated id so the SSE stream can be opened before planning starts. */
export function newTripId(): string {
  const raw = (globalThis.crypto?.randomUUID?.() ?? Math.random().toString(36).slice(2) + Date.now().toString(36)).replace(/-/g, "");
  return raw.toLowerCase().replace(/[^a-z0-9]/g, "").slice(0, 12).padEnd(8, "0");
}
