import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { api, newTripId } from "@/api/client";
import type { TripResponse } from "@/api/types";
import { useTripStore } from "@/store/trip";

/** Turn a backend response into chat messages and store updates. */
function applyResponse(res: TripResponse, label: string) {
  const s = useTripStore.getState();
  if (res.emergency) {
    s.addMessage({ role: "assistant", text: res.response ?? "", tone: "emergency", emergency: res.emergency as never });
    return;
  }
  if (res.itinerary) {
    s.setTrip(res.trip_id, res.itinerary, res.status);
    const lines = res.diff ? (res.diff as { summary?: string[] }).summary?.slice(0, 4).join("; ") : "";
    const bits = [label, res.agents_rerun?.length ? `Re-ran: ${res.agents_rerun.join(", ")}.` : "", lines].filter(Boolean);
    s.addMessage({ role: "assistant", text: bits.join(" "), tone: res.itinerary.partial ? "warning" : "info" });
  } else {
    s.addMessage({ role: "assistant", text: res.response ?? `Status: ${res.status}`, tone: "warning" });
  }
}

/** The request the planner last asked a clarifying question about; the user's answer is merged into it. */
let pendingClarify: string | null = null;

export function usePlan() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: async (message: string) => {
      const id = newTripId();
      useTripStore.setState({ tripId: id, progress: [] });
      const prior = pendingClarify;
      const full = prior && !message.toLowerCase().includes(prior.toLowerCase()) ? `${prior}. ${message}` : message;
      const res = await api.plan(full, id);
      pendingClarify = res.status === "clarify" && !res.itinerary ? full : null;
      return res;
    },
    onSuccess: (res) => {
      applyResponse(res, `Plan ready (version ${res.version}).`);
      qc.invalidateQueries({ queryKey: ["versions"] });
    },
    onError: (e: Error) => useTripStore.getState().addMessage({ role: "assistant", text: `Error: ${e.message}`, tone: "warning" }),
  });
}

export function useEdit() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ tripId, message }: { tripId: string; message: string }) => api.edit(tripId, message),
    onSuccess: (res) => {
      applyResponse(res, res.version ? `Saved version ${res.version}.` : "");
      qc.invalidateQueries({ queryKey: ["versions"] });
    },
    onError: (e: Error) => useTripStore.getState().addMessage({ role: "assistant", text: `Error: ${e.message}`, tone: "warning" }),
  });
}

export function useApprove() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (tripId: string) => api.approve(tripId, true),
    onSuccess: (res) => {
      const s = useTripStore.getState();
      useTripStore.setState({ status: res.status });
      s.setApproval(res.version ?? null, new Date().toISOString(), (res.booking as Record<string, unknown> | null) ?? null);
      const n = (res.booking as { items?: unknown[] } | null)?.items?.length ?? 0;
      s.addMessage({ role: "assistant", text: `Approved. Booking is SIMULATED only (${n} items); no payment was taken.`, tone: "info" });
      qc.invalidateQueries({ queryKey: ["trips"] });
      s.setJustApproved(true);
      s.setView("trips");
    },
  });
}

export const useTrips = () => useQuery({ queryKey: ["trips"], queryFn: api.trips });

/** Delete (archive) or restore a version, then refresh the lists. */
export function useVersionActions(tripId: string | null) {
  const qc = useQueryClient();
  const refresh = () => {
    qc.invalidateQueries({ queryKey: ["versions"] });
    qc.invalidateQueries({ queryKey: ["trips"] });
  };
  const archive = useMutation({
    mutationFn: (v: number) => api.archiveVersion(tripId as string, v),
    onSuccess: async () => {
      refresh();
      const res = await api.trip(tripId as string); // the latest active version may have changed
      if (res.itinerary) useTripStore.getState().setItinerary(res.itinerary, res.status);
    },
  });
  const restore = useMutation({ mutationFn: (v: number) => api.restoreVersion(tripId as string, v), onSuccess: refresh });
  const purge = useMutation({
    mutationFn: (v: number) => api.purgeVersion(tripId as string, v),
    onSuccess: (_res, v) => {
      refresh();
      qc.removeQueries({ queryKey: ["version", tripId, v] });
      qc.removeQueries({ queryKey: ["diff", tripId, v] });
      if (useTripStore.getState().viewVersion === v) useTripStore.getState().setViewVersion(null); // don't keep showing a deleted version
    },
  });
  return { archive, restore, purge };
}

/** Plan on the first message, edit afterwards. Shared by the hero search box and the chat sidebar. */
export function useSend() {
  const plan = usePlan();
  const edit = useEdit();
  const send = (text: string, shown?: string) => {
    const s = useTripStore.getState();
    s.addMessage({ role: "user", text: shown ?? text });
    if (s.tripId && s.itinerary) edit.mutate({ tripId: s.tripId, message: text });
    else plan.mutate(text);
  };
  return { send, planning: plan.isPending, updating: edit.isPending, busy: plan.isPending || edit.isPending };
}

export function useDisruption() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ tripId, kind, startDay }: { tripId: string; kind: Parameters<typeof api.event>[1]; startDay?: number }) =>
      api.event(tripId, kind, startDay),
    onSuccess: (res) => {
      const reasons = (res.diff as { reasons?: string[] } | null)?.reasons?.join(" ") ?? "";
      applyResponse(res, `Disruption handled (version ${res.version}). ${reasons}`);
      qc.invalidateQueries({ queryKey: ["versions"] });
    },
  });
}

export const useVersions = (tripId: string | null, nonce: unknown) =>
  useQuery({ queryKey: ["versions", tripId, nonce], queryFn: () => api.versions(tripId as string), enabled: !!tripId });

export const useVersion = (tripId: string | null, v: number | null) =>
  useQuery({ queryKey: ["version", tripId, v], queryFn: () => api.version(tripId as string, v as number), enabled: !!tripId && v !== null });

export const useDiff = (tripId: string | null, v: number | null) =>
  useQuery({ queryKey: ["diff", tripId, v], queryFn: () => api.diff(tripId as string, v as number), enabled: !!tripId && !!v && v > 1 });

export const useSource = (id: string | null) => useQuery({ queryKey: ["source", id], queryFn: () => api.source(id as string), enabled: !!id });
