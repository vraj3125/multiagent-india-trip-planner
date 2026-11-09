import { expect, test } from "@playwright/test";

// One end-to-end flow against the real backend (fake LLM + mock integrations):
// plan -> weather/fees/lunch visible -> comfort change -> edit -> diff -> delete a version (history) -> restore
// -> disruption -> approve -> confirmation in My trips -> reopen -> make changes.
test("plan, review, edit, manage versions, simulate disruption, approve and find it in My trips", async ({ page }) => {
  await page.goto("/");
  await page.getByTestId("hero-input").fill("5 day trip to Jaipur and Udaipur from Delhi starting 10 December 2026, 2 adults, budget 80000");
  await page.getByTestId("hero-send").click();

  await expect(page.getByTestId("timeline")).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("route")).toContainText("Jaipur");
  await expect(page.getByTestId("trip-status")).toHaveText(/awaiting approval/);

  // weather, fee estimates and lunch picks are shown; internal guard names never are
  await expect(page.getByTestId("weather-chip").first()).toBeVisible();
  await expect(page.getByText(/fee unknown/i)).toHaveCount(0);
  await expect(page.getByTestId("lunch-picks").first()).toBeVisible();
  for (const internal of ["distress", "injection", "harmful"]) await expect(page.getByText(internal, { exact: true })).toHaveCount(0);

  // stay and food budget selector (creates version 2), then a free-text edit (version 3)
  await page.getByTestId("comfort-budget").click();
  await expect(page.getByText(/Saved version 2/)).toBeVisible({ timeout: 60_000 });
  await expect(page.getByTestId("comfort-budget")).toHaveAttribute("aria-checked", "true");
  await page.getByTestId("chat-input").fill("make it relaxed");
  await page.getByTestId("chat-send").click();
  await expect(page.getByText(/Saved version 3/)).toBeVisible({ timeout: 60_000 });

  await page.getByRole("tab", { name: /Stay/ }).click();
  await expect(page.getByTestId("stay-food")).toBeVisible();

  // versions: diff, delete (moves to History), restore
  await page.getByRole("tab", { name: "Versions" }).click();
  await page.getByTestId("version-item-2").getByRole("button", { name: "Diff" }).click();
  await expect(page.getByTestId("diff-view")).toContainText("Cost change");
  await page.getByTestId("delete-2").click();
  await page.getByTestId("confirm-delete-2").click();
  await expect(page.getByTestId("version-item-2")).toHaveCount(0);
  await expect(page.getByText(/History \(1 deleted\)/)).toBeVisible();
  await page.getByText(/History \(1 deleted\)/).click();
  await expect(page.getByTestId("version-item-2")).toBeVisible();
  await page.getByTestId("restore-2").click();
  await expect(page.getByText(/History \(/)).toHaveCount(0);
  await expect(page.getByTestId("version-item-2")).toBeVisible();

  // delete version 1 and then delete it forever from History
  await page.getByTestId("delete-1").click();
  await page.getByTestId("confirm-delete-1").click();
  await page.getByText(/History \(1 deleted\)/).click();
  await page.getByTestId("purge-1").click();
  await page.getByTestId("confirm-purge-1").click();
  await expect(page.getByText(/History \(/)).toHaveCount(0);
  await expect(page.getByTestId("version-item-1")).toHaveCount(0);

  await page.getByTestId("disrupt-trigger").click();
  await page.getByTestId("disrupt-weather_alert").click();
  await expect(page.getByText(/Disruption handled \(version 4\)/)).toBeVisible({ timeout: 60_000 });

  // approve -> separate confirmation section
  await page.getByTestId("approve-button").click();
  await expect(page.getByTestId("approved-trip")).toBeVisible({ timeout: 30_000 });
  await expect(page.getByText(/Trip confirmed · version 4/)).toBeVisible();
  await expect(page.getByRole("note")).toContainText("simulated");
  await expect(page.getByTestId("booking-items")).toContainText("SIM-");
  await expect(page.getByTestId("nav-trips")).toContainText("1");

  // approved version can't be deleted
  await page.getByTestId("edit-approved").click();
  await expect(page.getByTestId("approved-banner")).toContainText("Version 4 is approved");
  await expect(page.getByTestId("approve-button")).toContainText("Approved v4");
  await page.getByRole("tab", { name: "Versions" }).click();
  await expect(page.getByTestId("delete-4")).toBeDisabled();

  // My trips lists it under Approved
  await page.getByTestId("nav-trips").click();
  await expect(page.getByTestId("trips-page")).toBeVisible();
  await expect(page.getByText("Approved v4")).toBeVisible();
});
