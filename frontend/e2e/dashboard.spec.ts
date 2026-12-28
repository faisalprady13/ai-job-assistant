import { expect, test } from "@playwright/test";

test.describe.configure({ mode: "serial" }); // later tests mutate the shared fixture

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(page.getByRole("img", { name: "Application outcome flow" })).toBeVisible();
});

test("renders the outcome flow with the right counts", async ({ page }) => {
  await expect(page.getByRole("button", { name: "Applied: 18 applications" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Round 1: 8 applications" })).toBeVisible();
  await expect(page.getByRole("button", { name: "Offer: 1 application" })).toBeVisible();
  await expect(page.getByText("72%")).toBeVisible(); // response rate tile
});

test("link tooltip leads with the count and lists companies", async ({ page }) => {
  await page.getByLabel("8 from Applied to Round 1").hover();
  const tip = page.getByRole("tooltip");
  await expect(tip).toContainText("8 applications");
  await expect(tip).toContainText("44% of “Applied”");
  await expect(tip).toContainText("Helio AI");
});

test("clicking a stage filters the applications table", async ({ page }) => {
  await page.getByRole("button", { name: "Rejected: 4 applications" }).click();
  await expect(page.getByRole("heading", { name: "Applications: Rejected (4)" })).toBeVisible();
  await page.getByRole("button", { name: "Show all" }).click();
  await expect(page.getByRole("heading", { name: "Applications (18)" })).toBeVisible();
});

test("table view mirrors the chart", async ({ page }) => {
  await page.getByText("Show as table").click();
  await expect(page.getByRole("row", { name: /Applied\s+Round 1\s+8\s+44%/ })).toBeVisible();
});

test("editing an application's path persists", async ({ page }) => {
  await page.getByRole("button", { name: "Ghosted: 2 applications" }).click();
  await page.getByRole("row").filter({ hasText: "Everloop" }).click();
  const sheet = page.getByRole("dialog");
  await expect(sheet).toContainText("Everloop");
  await sheet.getByRole("button", { name: "+ Add step" }).click();
  await sheet.getByLabel("Step 1 date").fill("2026-11-20");
  await sheet.getByLabel("Step 1 round").fill("1");
  await sheet.getByRole("button", { name: "Save path" }).click();
  await expect(page.getByText("Path saved")).toBeVisible();
  await expect(sheet).toContainText("edited by you");
});

test("apply a proposal, then undo it", async ({ page }) => {
  const card = page.locator("article").filter({ hasText: "Raise the match threshold to 75" });
  await card.getByRole("button", { name: "Apply" }).click();
  await expect(page.getByText("✓ Match threshold → 75")).toBeVisible();
  await page.getByRole("button", { name: "Undo" }).click();
  await expect(page.getByText("↩ Undone: Match threshold → 75")).toBeVisible();
  await expect(card.getByRole("button", { name: "Apply" })).toBeVisible(); // reopened
});

test("answer-type proposals need an answer before Apply", async ({ page }) => {
  const card = page.locator("article").filter({ hasText: "Do you have work references?" });
  await expect(card.getByRole("button", { name: "Apply" })).toBeDisabled();
  await card.getByLabel("Your answer").fill("Available on request");
  await expect(card.getByRole("button", { name: "Apply" })).toBeEnabled();
});

test("server rejects cross-site and token-less writes", async ({ request }) => {
  const { csrf } = await (await request.get("/api/session")).json();
  const evil = await request.post("/api/proposals/1/dismiss", {
    headers: { "Content-Type": "application/json", "X-CSRF-Token": csrf, Origin: "https://evil.example" }, data: {},
  });
  expect(evil.status()).toBe(403);
  const noToken = await request.post("/api/proposals/1/dismiss", { headers: { "Content-Type": "application/json" }, data: {} });
  expect(noToken.status()).toBe(403);
});
