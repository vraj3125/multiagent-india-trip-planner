import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import type { Itinerary } from "@/api/types";
import { RequestMatch } from "@/components/RequestMatch";
import { itinerary } from "./fixtures";

const withChecks = (request_check: unknown[]) => ({ ...itinerary, request_check }) as unknown as Itinerary;
const row = (field: string, status: string, extra = {}) => ({ field, label: field, requested: "x", delivered: "y", status, note: "", ...extra });

describe("RequestMatch", () => {
  it("says everything matched and hides the rows until asked", () => {
    render(<RequestMatch itinerary={withChecks([row("duration", "met"), row("budget", "met"), row("start_date", "assumed")])} />);
    expect(screen.getByTestId("request-match-summary").textContent).toContain("matches all 2 things");
    expect(screen.queryByTestId("check-duration")).toBeNull();
    fireEvent.click(screen.getByText("See every check"));
    expect(screen.getByTestId("check-duration")).toBeTruthy();
  });

  it("surfaces unmet requests first, with the reason", () => {
    render(<RequestMatch itinerary={withChecks([row("duration", "met"), row("budget", "unmet", { note: "Over by ₹5,000." })])} />);
    expect(screen.getByTestId("request-match-summary").textContent).toContain("1 of 2 requests met");
    expect(screen.getByTestId("check-budget").textContent).toContain("Over by ₹5,000.");
    expect(screen.queryByTestId("check-duration")).toBeNull();
  });

  it("renders nothing for plans without a report", () => {
    const { container } = render(<RequestMatch itinerary={withChecks([])} />);
    expect(container.firstChild).toBeNull();
  });
});
