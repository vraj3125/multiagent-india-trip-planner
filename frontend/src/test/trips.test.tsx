import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { api } from "@/api/client";
import type { TripListItem, VersionInfo } from "@/api/types";
import { ApprovedTrip } from "@/components/ApprovedTrip";
import { TripsPage } from "@/components/TripsPage";
import { VersionHistory } from "@/components/VersionHistory";
import { useTripStore } from "@/store/trip";
import { itinerary } from "./fixtures";

const wrap = (ui: React.ReactNode) => render(<QueryClientProvider client={new QueryClient()}>{ui}</QueryClientProvider>);
const v = (version: number, extra: Partial<VersionInfo> = {}): VersionInfo => ({ version, reason: `reason ${version}`, created_at: null, has_diff: version > 1, archived: false, archived_at: null, approved: false, ...extra });

describe("VersionHistory delete and history", () => {
  const base = { tripId: "abc12345", current: null, onView: vi.fn(), busy: false };

  it("deletes after confirmation and moves nothing until confirmed", async () => {
    const onDelete = vi.fn();
    wrap(<VersionHistory {...base} versions={[v(1), v(2), v(3)]} onDelete={onDelete} onRestore={vi.fn()} onPurge={vi.fn()} />);
    await userEvent.click(screen.getByTestId("delete-2"));
    expect(onDelete).not.toHaveBeenCalled();
    await userEvent.click(screen.getByTestId("confirm-delete-2"));
    expect(onDelete).toHaveBeenCalledWith(2);
  });

  it("can cancel a delete", async () => {
    const onDelete = vi.fn();
    wrap(<VersionHistory {...base} versions={[v(1), v(2)]} onDelete={onDelete} onRestore={vi.fn()} onPurge={vi.fn()} />);
    await userEvent.click(screen.getByTestId("delete-1"));
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByTestId("confirm-delete-1")).toBeNull();
    expect(onDelete).not.toHaveBeenCalled();
  });

  it("disables delete for the only active version and for the approved version", () => {
    const { unmount } = wrap(<VersionHistory {...base} versions={[v(1)]} onDelete={vi.fn()} onRestore={vi.fn()} onPurge={vi.fn()} />);
    expect(screen.getByTestId("delete-1")).toBeDisabled();
    unmount();
    wrap(<VersionHistory {...base} versions={[v(1, { approved: true }), v(2)]} onDelete={vi.fn()} onRestore={vi.fn()} onPurge={vi.fn()} />);
    expect(screen.getByTestId("delete-1")).toBeDisabled();
    expect(screen.getByText("approved")).toBeInTheDocument();
    expect(screen.getByTestId("delete-2")).not.toBeDisabled();
  });

  it("keeps deleted versions in a collapsed History section that can be restored", async () => {
    const onRestore = vi.fn();
    wrap(<VersionHistory {...base} versions={[v(1), v(2, { archived: true, archived_at: "2026-11-09T10:00:00Z" }), v(3)]} onDelete={vi.fn()} onRestore={onRestore} onPurge={vi.fn()} />);
    expect(screen.queryByTestId("version-item-2")).toBeNull(); // not in the active list
    expect(screen.getByText(/History \(1 deleted\)/)).toBeInTheDocument();
    await userEvent.click(screen.getByText(/History \(1 deleted\)/));
    expect(screen.getByTestId("version-item-2")).toBeInTheDocument();
    await userEvent.click(screen.getByTestId("restore-2"));
    expect(onRestore).toHaveBeenCalledWith(2);
  });

  it("permanently deletes a history version only after a second confirmation", async () => {
    const onPurge = vi.fn();
    wrap(<VersionHistory {...base} versions={[v(1), v(2, { archived: true })]} onDelete={vi.fn()} onRestore={vi.fn()} onPurge={onPurge} />);
    await userEvent.click(screen.getByText(/History \(1 deleted\)/));
    await userEvent.click(screen.getByTestId("purge-2"));
    expect(onPurge).not.toHaveBeenCalled();
    await userEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.getByTestId("purge-2")).toBeInTheDocument(); // cancelled: back to normal buttons
    await userEvent.click(screen.getByTestId("purge-2"));
    await userEvent.click(screen.getByTestId("confirm-purge-2"));
    expect(onPurge).toHaveBeenCalledWith(2);
  });

  it("active versions have no delete-forever button", () => {
    wrap(<VersionHistory {...base} versions={[v(1), v(2)]} onDelete={vi.fn()} onRestore={vi.fn()} onPurge={vi.fn()} />);
    expect(screen.queryByTestId("purge-1")).toBeNull();
  });

  it("only the active versions count towards 'latest'", () => {
    wrap(<VersionHistory {...base} versions={[v(1), v(2), v(3, { archived: true })]} onDelete={vi.fn()} onRestore={vi.fn()} onPurge={vi.fn()} />);
    expect(screen.getByTestId("version-item-2")).toHaveTextContent("latest");
  });
});

describe("ApprovedTrip", () => {
  const booking = {
    simulated: true,
    items: [
      { type: "transport", mode: "train", label: "Mock Express 1234", reference: "SIM-AB12CD34", status: "SIMULATED" },
      { type: "stay", name: "Jaipur Heritage Stay", reference: "SIM-EF56GH78", status: "SIMULATED" },
    ],
  };

  it("shows the confirmation, simulated notice, booking references and a to-verify checklist", async () => {
    const onEdit = vi.fn();
    render(<ApprovedTrip tripId="abc12345" itinerary={itinerary} version={2} approvedAt="2026-11-09T10:00:00Z" booking={booking} hasNewerDraft={false} onEdit={onEdit} onBack={() => {}} />);
    expect(screen.getByText(/Trip confirmed · version 2/)).toBeInTheDocument();
    expect(screen.getByRole("note")).toHaveTextContent("simulated");
    expect(screen.getByTestId("booking-items")).toHaveTextContent("SIM-AB12CD34");
    expect(screen.getByTestId("booking-items")).toHaveTextContent("Jaipur Heritage Stay");
    expect(screen.getByTestId("checklist")).toHaveTextContent("Inner Line Permit");
    expect(screen.getByTestId("timeline")).toBeInTheDocument();
    await userEvent.click(screen.getByTestId("edit-approved"));
    expect(onEdit).toHaveBeenCalled();
  });

  it("warns when newer unapproved changes exist", () => {
    render(<ApprovedTrip tripId="abc12345" itinerary={itinerary} version={1} approvedAt={null} booking={null} hasNewerDraft onEdit={() => {}} onBack={() => {}} />);
    expect(screen.getByText(/newer unapproved changes/)).toBeInTheDocument();
  });
});

describe("TripsPage", () => {
  const item = (over: Partial<TripListItem>): TripListItem => ({
    trip_id: "t1", status: "awaiting_approval", origin: "Delhi", cities: ["Jaipur", "Udaipur"], start_date: "2026-12-10", duration_days: 5, travellers: 2,
    total_inr: 34000, version: 1, current_version: 1, approved_version: null, approved_at: null, created_at: null, day_count: 5, ...over,
  });

  beforeEach(() => useTripStore.getState().reset());

  it("separates approved trips from drafts", async () => {
    vi.spyOn(api, "trips").mockResolvedValue([item({ trip_id: "a1", status: "booked_simulated", approved_version: 2, version: 2, current_version: 3, approved_at: "2026-11-09T10:00:00Z" }), item({ trip_id: "d1" })]);
    wrap(<TripsPage />);
    expect(await screen.findByTestId("trip-card-a1")).toHaveTextContent("Approved v2");
    expect(screen.getByTestId("trip-card-a1")).toHaveTextContent("Newer unapproved changes exist (v3)");
    expect(screen.getByTestId("trip-card-d1")).toHaveTextContent("Draft v1");
  });

  it("shows an empty state when nothing is approved", async () => {
    vi.spyOn(api, "trips").mockResolvedValue([]);
    wrap(<TripsPage />);
    expect(await screen.findByText(/No approved trips yet/)).toBeInTheDocument();
  });

  it("opens the approved version's confirmation when an approved trip is clicked", async () => {
    vi.spyOn(api, "trips").mockResolvedValue([item({ trip_id: "a1", status: "booked_simulated", approved_version: 1, approved_at: "2026-11-09T10:00:00Z" })]);
    vi.spyOn(api, "trip").mockResolvedValue({ trip_id: "a1", status: "booked_simulated", itinerary, version: 1, approved_version: 1, approved_at: "2026-11-09T10:00:00Z", booking: { items: [] } } as never);
    const version = vi.spyOn(api, "version").mockResolvedValue(itinerary);
    wrap(<TripsPage />);
    await userEvent.click(await screen.findByTestId("trip-card-a1"));
    expect(await screen.findByTestId("approved-trip")).toBeInTheDocument();
    expect(version).toHaveBeenCalledWith("a1", 1);
    await userEvent.click(screen.getByRole("button", { name: /All trips/ }));
    expect(await screen.findByTestId("trips-page")).toBeInTheDocument();
  });

  it("opens a draft in the planner", async () => {
    vi.spyOn(api, "trips").mockResolvedValue([item({ trip_id: "d1" })]);
    vi.spyOn(api, "trip").mockResolvedValue({ trip_id: "d1", status: "awaiting_approval", itinerary, version: 1 } as never);
    wrap(<TripsPage />);
    await userEvent.click(await screen.findByTestId("trip-card-d1"));
    await waitFor(() => expect(useTripStore.getState().view).toBe("plan"));
    expect(useTripStore.getState().tripId).toBe("d1");
  });

  it("opens the fresh confirmation right after approving, only once", async () => {
    vi.spyOn(api, "trips").mockResolvedValue([]);
    useTripStore.setState({ tripId: "abc12345", itinerary, status: "booked_simulated", approvedVersion: 1, approvedAt: "2026-11-09T10:00:00Z", booking: { items: [] }, justApproved: true, view: "trips" });
    wrap(<TripsPage />);
    expect(screen.getByTestId("approved-trip")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /All trips/ }));
    expect(useTripStore.getState().justApproved).toBe(false);
    expect(await screen.findByTestId("trips-page")).toBeInTheDocument();
  });
});
