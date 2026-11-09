import type { Itinerary } from "@/api/types";

const est = { provenance: "ESTIMATED", source_url: "mock-fixture", fetched_at: null, tier: null } as const;
const live = { provenance: "LIVE_API", source_url: "https://www.openstreetmap.org/copyright", fetched_at: null, tier: "community" } as const;

const hotel = (id: string, name: string, price: number) => ({
  id,
  destination_id: "jaipur",
  name,
  price_per_night_inr: price,
  gst_pct: 5,
  lat: 26.9,
  lon: 75.8,
  amenities: ["wifi", "lift"],
  score: 1,
  prov: est,
});

export const itinerary = {
  trip_id: "abc12345",
  version: 1,
  constraints: { origin: "Delhi", duration_days: 2, start_date: "2026-12-10", travellers: { adults: 2, children: 0, seniors: 0 }, comfort: "auto" },
  partial: false,
  origin_id: "origin:delhi",
  city_ids: ["jaipur"],
  hotel_options: { jaipur: [hotel("jaipur-h1", "Jaipur Heritage Stay", 3500), hotel("jaipur-h2", "Jaipur Comfort Suites", 4200)] },
  excluded: [],
  meta: {},
  legs: [],
  ranked: [{ destination_id: "jaipur", name: "Jaipur", score: 0.8, breakdown: {}, explanation: "Jaipur scores 80/100: matches your interest.", citations: [] }],
  violations: [],
  warnings: [],
  citations: [{ claim: "Jaipur (Rajasthan): Pink City.", chunk_id: "jaipur#overview", source_url: "https://en.wikivoyage.org/wiki/Jaipur", tier: "community", fetched_at: null }],
  flags: [
    { kind: "permit", severity: "warn", message: "Tawang: Inner Line Permit may be required. Unverified, verify before travel.", source_tier: "community", verify_before_travel: true, prov: est },
    { kind: "closure", severity: "block", message: "Gir is closed in this period.", source_tier: "community", verify_before_travel: true, prov: { ...est, provenance: "VERIFIED_STATIC" } },
  ],
  hotels: { jaipur: hotel("jaipur-h1", "Jaipur Heritage Stay", 3500) },
  budget: {
    lines: [
      { category: "transport", amount_inr: 4000, prov: est, note: "" },
      { category: "stay", amount_inr: 3500, prov: { ...est, provenance: "LIVE_API" }, note: "" },
    ],
    total_inr: 7500,
    per_person_inr: 3750,
    cap_inr: 6000,
    overrun_inr: 1500,
    swap_suggestions: ["Switch Delhi→jaipur from flight to bus: saves about ₹2,000 (estimated)."],
  },
  days: [
    {
      index: 0,
      date: "2026-12-10",
      city_id: "jaipur",
      notes: ["Amer Fort: opening hours not verified.", "Stay: Jaipur Heritage Stay (₹3,500/night incl. GST, estimated)"],
      weather: { temp_max_c: 26, temp_min_c: 13, precip_mm: 0, basis: "typical", summary: "typically 13-26 C, dry", prov: est },
      activities: [
        {
          id: "jaipur-a1",
          name: "Amer Fort",
          kind: "attraction",
          start_min: 540,
          end_min: 690,
          cost_inr: 200,
          cost_prov: est,
          cost_note: "~₹100 per person (typical entry for a protected fort/palace/monument); verify at the gate",
          source_ids: ["jaipur#attraction1"],
          suggestions: [],
          locked: true,
          status: "completed",
          lat: 26.98,
          lon: 75.85,
        },
        {
          id: "d0-lunch",
          name: "Lunch near Amer Fort",
          kind: "meal",
          start_min: 720,
          end_min: 780,
          cost_inr: null,
          cost_prov: est,
          source_ids: [],
          locked: false,
          status: "planned",
          lat: 26.98,
          lon: 75.85,
          suggestions: [
            { name: "Neelam", cuisine: "indian, vegetarian", lat: 26.97, lon: 75.84, distance_m: 650, veg_friendly: true, price_per_person_inr: 500, price_note: "~₹500 per person (mid tier, estimated)", prov: live },
            { name: "Sunset Terrace", cuisine: null, lat: 26.96, lon: 75.83, distance_m: 1200, veg_friendly: null, price_per_person_inr: 500, price_note: "~₹500 per person (mid tier, estimated)", prov: live },
          ],
        },
        { id: "d0-leg0", name: "Mock Express 1234 (train) Delhi → Jaipur", kind: "travel", start_min: 420, end_min: 700, cost_inr: 1800, cost_prov: est, source_ids: [], suggestions: [], locked: false, status: "planned" },
      ],
    },
    { index: 1, date: "2026-12-11", city_id: "jaipur", notes: [], weather: null, activities: [] },
  ],
} as unknown as Itinerary;
