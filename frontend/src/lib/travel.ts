import type { AgentEvent, Itinerary } from "@/api/types";

/** Google Maps universal link for a point, so places are easy to find. */
export function mapsLink(lat: number, lon: number, label?: string): string {
  const q = label ? `${encodeURIComponent(label)}%20${lat},${lon}` : `${lat},${lon}`;
  return `https://www.google.com/maps/search/?api=1&query=${q}`;
}

/** Friendly city name from the itinerary's ranked list, falling back to a prettified id. */
export function cityName(it: Itinerary, id: string): string {
  const hit = it.ranked.find((r) => r.destination_id === id);
  if (hit) return hit.name.split(" (")[0].split(" and ")[0];
  return id.replace("origin:", "").replace(/_/g, " ").replace(/\b\w/g, (c) => c.toUpperCase());
}

/** Customer-facing planning stages. Internal guard/agent names are never shown. */
export const STAGES = [
  { label: "Understanding your request", agents: ["preference"] },
  { label: "Researching destinations", agents: ["research"] },
  { label: "Checking permits, weather and safety", agents: ["select", "safety"] },
  { label: "Finding transport and stays", agents: ["logistics", "stay"] },
  { label: "Scheduling your days", agents: ["optimize", "budget"] },
  { label: "Double-checking everything", agents: ["critic", "output_guard"] },
] as const;

/** Index of the stage currently running (0-based), or -1 before anything meaningful has started. */
export function currentStage(events: AgentEvent[]): number {
  let idx = -1;
  for (const e of events) {
    const s = STAGES.findIndex((st) => (st.agents as readonly string[]).includes(e.agent));
    if (s > idx) idx = s;
  }
  return idx;
}

export const MODE_LABEL: Record<string, string> = { train: "Train", bus: "Bus", flight: "Flight", road: "Taxi" };

export function modeOf(name: string): string {
  const m = /\((train|bus|flight|road)\)/.exec(name);
  return m ? m[1] : "road";
}

export const EXAMPLES = [
  { emoji: "🏰", title: "Rajasthan forts and palaces", text: "5 day trip to Jaipur and Udaipur from Delhi starting 10 December 2026, 2 adults, budget 60000, forts and food" },
  { emoji: "🏔️", title: "Ladakh lakes and monasteries", text: "6 days Leh Ladakh from Delhi starting 10 June 2027, 2 adults, budget 100000, relaxed pace, lakes and monasteries" },
  { emoji: "🦁", title: "Gujarat lions and Rann", text: "5 day Gujarat trip Ahmedabad, Gir and Bhuj from Mumbai starting 10 December 2026, 2 adults, vegetarian" },
  { emoji: "🍃", title: "Sikkim and Darjeeling", text: "6 din Sikkim trip Kolkata se, 1 March 2027, budget 70000, 2 adults" },
  { emoji: "🙏", title: "हिंदी में योजना", text: "मुझे 4 दिन जयपुर घूमना है दिल्ली से, 5 दिसंबर 2026" },
];

export const REGIONS = [
  { name: "Gujarat", blurb: "Lions, salt desert, stepwells", emoji: "🦁", from: "#f59f00", to: "#e8590c" },
  { name: "Rajasthan", blurb: "Forts, palaces, dunes", emoji: "🏰", from: "#e8590c", to: "#c2255c" },
  { name: "Himachal and Ladakh", blurb: "Passes, monasteries, lakes", emoji: "🏔️", from: "#1c7ed6", to: "#0b3c49" },
  { name: "Northeast and Sikkim", blurb: "Tea hills, rhinos, root bridges", emoji: "🍃", from: "#2f9e44", to: "#0f5257" },
];
