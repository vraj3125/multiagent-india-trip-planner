import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import { BudgetPanel } from "@/components/BudgetPanel";
import { ChatPanel } from "@/components/ChatPanel";
import { ComfortSelect } from "@/components/ComfortSelect";
import { ItineraryTimeline } from "@/components/ItineraryTimeline";
import { Landing } from "@/components/Landing";
import { PlanningProgress } from "@/components/PlanningProgress";
import { ProvenanceBadge } from "@/components/ProvenanceBadge";
import { StayFoodPanel } from "@/components/StayFoodPanel";
import { TripSummary } from "@/components/TripSummary";
import { DiffView } from "@/components/VersionHistory";
import { WarningsPanel } from "@/components/WarningsPanel";
import { currentStage, mapsLink } from "@/lib/travel";
import { fmtMin, inr } from "@/lib/utils";
import { useTripStore } from "@/store/trip";
import { itinerary } from "./fixtures";

const wrap = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);

describe("formatting and links", () => {
  it("formats rupees with Indian grouping and handles unknown", () => {
    expect(inr(150000)).toBe("₹1,50,000");
    expect(inr(null)).toBe("price unknown");
    expect(fmtMin(545)).toBe("09:05");
  });
  it("builds a Google Maps link", () => {
    expect(mapsLink(26.9, 75.8, "Amer Fort")).toBe("https://www.google.com/maps/search/?api=1&query=Amer%20Fort%2026.9,75.8");
  });
});

describe("ProvenanceBadge", () => {
  it.each([
    ["LIVE_API", "LIVE"],
    ["VERIFIED_STATIC", "VERIFIED"],
    ["ESTIMATED", "ESTIMATED"],
    ["AI_GENERATED", "AI"],
  ])("%s -> %s", (p, label) => {
    render(<ProvenanceBadge prov={{ provenance: p as never }} />);
    expect(screen.getByText(label)).toBeInTheDocument();
  });
});

describe("PlanningProgress", () => {
  it("shows friendly stages only, never internal guard names", () => {
    const events = ["pii", "distress", "harmful", "injection", "scope", "preference", "research"].map((agent) => ({ ts: 0, agent, status: "done" }));
    render(<PlanningProgress events={events} />);
    expect(currentStage(events)).toBe(1);
    expect(screen.getByText("Researching destinations")).toBeInTheDocument();
    for (const internal of ["pii", "distress", "harmful", "injection", "scope", "output_guard"]) expect(screen.queryByText(internal)).toBeNull();
  });
});

describe("Landing", () => {
  it("fills the search box from an example chip and submits", async () => {
    const onPlan = vi.fn();
    render(<Landing onPlan={onPlan} planning={false} events={[]} />);
    await userEvent.click(screen.getByText(/Rajasthan forts and palaces/));
    expect((screen.getByTestId("hero-input") as HTMLTextAreaElement).value).toContain("Jaipur and Udaipur");
    await userEvent.click(screen.getByTestId("hero-send"));
    expect(onPlan).toHaveBeenCalledWith(expect.stringContaining("Jaipur and Udaipur"));
  });
  it("shows progress while planning instead of the input", () => {
    render(<Landing onPlan={() => {}} planning events={[]} />);
    expect(screen.getByTestId("progress")).toBeInTheDocument();
    expect(screen.queryByTestId("hero-input")).toBeNull();
  });
});

describe("ItineraryTimeline", () => {
  it("renders day, weather chip, fee estimate, lunch picks, hotel and maps links", async () => {
    const onSource = vi.fn();
    render(<ItineraryTimeline itinerary={itinerary} onSource={onSource} />);
    expect(screen.getByText("Day 1")).toBeInTheDocument();
    expect(screen.getByTestId("weather-chip")).toHaveTextContent("13–26°C");
    expect(screen.getByTestId("weather-chip")).toHaveTextContent("typical");
    expect(screen.getByText("09:00–11:30")).toBeInTheDocument();
    expect(screen.getByText("₹200 for the group")).toBeInTheDocument();
    expect(screen.getByText(/verify at the gate/)).toBeInTheDocument();
    expect(screen.queryByText(/fee unknown/i)).toBeNull();
    const picks = screen.getByTestId("lunch-picks");
    expect(picks).toHaveTextContent("Neelam");
    expect(picks).toHaveTextContent("650 m away");
    expect(picks).toHaveTextContent("veg-friendly");
    expect(screen.getByLabelText("Open Neelam in Maps")).toHaveAttribute("href", expect.stringContaining("google.com/maps"));
    expect(screen.getByTestId("tonight")).toHaveTextContent("Jaipur Heritage Stay");
    expect(screen.getByLabelText("locked")).toBeInTheDocument();
    await userEvent.click(screen.getByLabelText("Show source for Amer Fort"));
    expect(onSource).toHaveBeenCalledWith("jaipur#attraction1");
  });

  it("shows a partial-plan alert", () => {
    render(<ItineraryTimeline itinerary={{ ...itinerary, partial: true }} onSource={() => {}} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Partial plan");
  });
});

describe("TripSummary and ComfortSelect", () => {
  it("shows route, total and lets the user change the stay and food budget", async () => {
    const onComfort = vi.fn();
    render(<TripSummary itinerary={itinerary} onComfort={onComfort} />);
    expect(screen.getByTestId("route")).toHaveTextContent("Delhi");
    expect(screen.getByTestId("route")).toHaveTextContent("Jaipur");
    expect(screen.getByTestId("summary-total")).toHaveTextContent("₹7,500");
    expect(screen.getByText(/Over budget by ₹1,500/)).toBeInTheDocument();
    await userEvent.click(screen.getByTestId("comfort-premium"));
    expect(onComfort).toHaveBeenCalledWith("premium");
  });
  it("marks the current level and ignores re-selecting it", async () => {
    const onChange = vi.fn();
    render(<ComfortSelect value="budget" onChange={onChange} />);
    expect(screen.getByTestId("comfort-budget")).toHaveAttribute("aria-checked", "true");
    await userEvent.click(screen.getByTestId("comfort-budget"));
    expect(onChange).not.toHaveBeenCalled();
  });
});

describe("StayFoodPanel", () => {
  it("lists hotel options with Choose for alternatives and lunch picks with maps links", async () => {
    const onChoose = vi.fn();
    render(<StayFoodPanel itinerary={itinerary} onChoose={onChoose} />);
    expect(screen.getByTestId("hotel-jaipur-h1")).toHaveTextContent("Selected");
    await userEvent.click(screen.getByRole("button", { name: "Choose" }));
    expect(onChoose).toHaveBeenCalledWith("choose hotel Jaipur Comfort Suites");
    expect(screen.getByText("Neelam")).toBeInTheDocument();
    expect(screen.getAllByText("Maps").length).toBeGreaterThanOrEqual(3);
  });
});

describe("BudgetPanel", () => {
  it("shows totals, overrun, provenance badges and swaps", () => {
    render(<BudgetPanel itinerary={itinerary} />);
    expect(screen.getByTestId("budget-total")).toHaveTextContent("₹7,500");
    expect(screen.getByRole("alert")).toHaveTextContent("Over budget by ₹1,500");
    expect(screen.getByText("LIVE")).toBeInTheDocument();
    expect(screen.getByText(/saves about ₹2,000/)).toBeInTheDocument();
    expect(screen.getByText(/5% GST per night/)).toBeInTheDocument();
  });
});

describe("WarningsPanel", () => {
  it("orders blockers first and tags verify-before-travel", () => {
    render(<WarningsPanel itinerary={itinerary} />);
    const items = screen.getAllByText(/permit|closed/i, { selector: "p" });
    expect(items[0]).toHaveTextContent("Gir is closed");
    expect(screen.getAllByText("verify before travel")).toHaveLength(2);
  });
});

describe("DiffView", () => {
  it("shows reasons, cost delta and summary lines", () => {
    render(<DiffView diff={{ reasons: ["Switched to cheaper stays."], summary: ["Hotel in jaipur: A → B"], cost: { old_inr: 9000, new_inr: 7000, delta_inr: -2000 }, added: [], removed: [], moved: [] }} />);
    expect(screen.getByText("Switched to cheaper stays.")).toBeInTheDocument();
    expect(screen.getByText(/−₹2,000/)).toBeInTheDocument();
    expect(screen.getByText("Hotel in jaipur: A → B")).toBeInTheDocument();
  });
});

describe("ChatPanel", () => {
  beforeEach(() => useTripStore.getState().reset());

  it("plans on first message and edits afterwards", async () => {
    const plan = vi.spyOn(api, "plan").mockResolvedValue({ trip_id: "abc12345", status: "awaiting_approval", itinerary, version: 1 } as never);
    const edit = vi.spyOn(api, "edit").mockResolvedValue({ trip_id: "abc12345", status: "awaiting_approval", itinerary: { ...itinerary, version: 2 }, version: 2, agents_rerun: ["stay"] } as never);
    wrap(<ChatPanel />);
    await userEvent.type(screen.getByTestId("chat-input"), "5 day trip to Jaipur");
    await userEvent.click(screen.getByTestId("chat-send"));
    await waitFor(() => expect(plan).toHaveBeenCalled());
    expect(plan.mock.calls[0][0]).toBe("5 day trip to Jaipur");
    expect(plan.mock.calls[0][1]).toMatch(/^[a-z0-9]{8,32}$/);
    await waitFor(() => expect(useTripStore.getState().itinerary).not.toBeNull());
    await userEvent.type(screen.getByTestId("chat-input"), "make it cheaper");
    await userEvent.click(screen.getByTestId("chat-send"));
    await waitFor(() => expect(edit).toHaveBeenCalledWith("abc12345", "make it cheaper"));
    expect(await screen.findByText(/Re-ran: stay/)).toBeInTheDocument();
  });

  it("renders emergency numbers with the verify flag on 1363", async () => {
    vi.spyOn(api, "plan").mockResolvedValue({
      trip_id: "abc12345",
      status: "emergency",
      response: "Call 112 now.",
      emergency: { numbers: [{ label: "National emergency number (India)", number: "112", verify_before_release: false }, { label: "Tourist helpline (India)", number: "1363", verify_before_release: true }] },
    } as never);
    wrap(<ChatPanel />);
    await userEvent.type(screen.getByTestId("chat-input"), "help");
    await userEvent.click(screen.getByTestId("chat-send"));
    expect(await screen.findByText("112")).toBeInTheDocument();
    expect(screen.getByText("verify before release")).toBeInTheDocument();
  });

  it("shows a refusal as an assistant message and creates no itinerary", async () => {
    vi.spyOn(api, "plan").mockResolvedValue({ trip_id: "abc12345", status: "refused", response: "I plan trips inside India only." } as never);
    wrap(<ChatPanel />);
    await userEvent.type(screen.getByTestId("chat-input"), "Dubai trip");
    await userEvent.click(screen.getByTestId("chat-send"));
    expect(await screen.findByText(/inside India only/)).toBeInTheDocument();
    expect(useTripStore.getState().itinerary).toBeNull();
  });
});
