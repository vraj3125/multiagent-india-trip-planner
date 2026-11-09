import { create } from "zustand";
import type { AgentEvent, Itinerary } from "@/api/types";

export interface ChatMessage {
  id: number;
  role: "user" | "assistant";
  text: string;
  tone?: "info" | "warning" | "emergency";
  emergency?: { numbers: { label: string; number: string; verify_before_release: boolean }[]; note?: string };
}

interface TripStore {
  tripId: string | null;
  /** Set while the backend waits for the answer to a clarifying question; the next plan call completes that request. */
  pendingTripId: string | null;
  itinerary: Itinerary | null;
  status: string | null;
  viewVersion: number | null;
  view: "plan" | "trips";
  approvedVersion: number | null;
  approvedAt: string | null;
  booking: Record<string, unknown> | null;
  justApproved: boolean;
  selectedSource: string | null;
  messages: ChatMessage[];
  progress: AgentEvent[];
  setTrip: (id: string, itinerary: Itinerary | null, status: string, approval?: { version: number | null; at: string | null; booking: Record<string, unknown> | null }) => void;
  setView: (v: "plan" | "trips") => void;
  setJustApproved: (b: boolean) => void;
  setApproval: (version: number | null, at: string | null, booking: Record<string, unknown> | null) => void;
  setItinerary: (it: Itinerary, status?: string) => void;
  addMessage: (m: Omit<ChatMessage, "id">) => void;
  selectSource: (id: string | null) => void;
  setViewVersion: (v: number | null) => void;
  setProgress: (events: AgentEvent[]) => void;
  reset: () => void;
}

let counter = 0;

export const useTripStore = create<TripStore>((set) => ({
  tripId: null,
  pendingTripId: null,
  itinerary: null,
  status: null,
  viewVersion: null,
  view: "plan",
  approvedVersion: null,
  approvedAt: null,
  booking: null,
  justApproved: false,
  selectedSource: null,
  messages: [],
  progress: [],
  setTrip: (tripId, itinerary, status, approval) =>
    set((s) => ({
      tripId, itinerary, status, viewVersion: null,
      ...(approval ? { approvedVersion: approval.version, approvedAt: approval.at, booking: approval.booking } : s.tripId === tripId ? {} : { approvedVersion: null, approvedAt: null, booking: null }),
    })),
  setView: (view) => set({ view }),
  setJustApproved: (justApproved) => set({ justApproved }),
  setApproval: (approvedVersion, approvedAt, booking) => set({ approvedVersion, approvedAt, booking }),
  setItinerary: (itinerary, status) => set((s) => ({ itinerary, status: status ?? s.status, viewVersion: null })),
  addMessage: (m) => set((s) => ({ messages: [...s.messages, { ...m, id: ++counter }] })),
  selectSource: (selectedSource) => set({ selectedSource }),
  setViewVersion: (viewVersion) => set({ viewVersion }),
  setProgress: (progress) => set({ progress }),
  reset: () => set({ tripId: null, pendingTripId: null, itinerary: null, status: null, viewVersion: null, view: "plan", approvedVersion: null, approvedAt: null, booking: null, justApproved: false, selectedSource: null, messages: [], progress: [] }),
}));
