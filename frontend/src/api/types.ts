import type { components } from "./schema";

type S = components["schemas"];
export type Itinerary = S["Itinerary"];
export type Day = S["Day"];
export type Activity = S["Activity"];
export type Flag = S["Flag"];
export type Hotel = S["Hotel"];
export type Leg = S["Leg"];
export type BudgetBreakdown = S["BudgetBreakdown"];
export type BudgetLine = S["BudgetLine"];
export type Citation = S["Citation"];
export type Violation = S["Violation"];
export type Prov = S["Prov"];
export type TripResponse = S["TripResponse"];
export type SourceChunk = S["SourceChunk"];
export type Suggestion = S["Suggestion"];
export type DayWeatherSummary = S["DayWeatherSummary"];
export type Comfort = "auto" | "budget" | "mid" | "premium";

export type TripListItem = S["TripListItem"];

export interface VersionInfo {
  version: number;
  reason: string;
  created_at: string | null;
  has_diff: boolean;
  archived: boolean;
  archived_at: string | null;
  approved: boolean;
}

export interface DiffPayload {
  reasons: string[];
  summary: string[];
  cost: { old_inr: number; new_inr: number; delta_inr: number };
  added: { name: string; day: number }[];
  removed: { name: string; day: number }[];
  moved: { name: string; from_day: number; to_day: number }[];
  window?: { start_day: number; end_day: number };
}

export interface AgentEvent {
  ts: number;
  agent: string;
  status: string;
  ms?: number;
  final_status?: string;
}

export type DisruptionKind = "train_delay" | "road_closure" | "weather_alert";
