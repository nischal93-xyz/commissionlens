import { expect, test, type Page } from "@playwright/test";

const API = process.env.NEXT_PUBLIC_API_URL ?? "http://localhost:8000";

async function resetToClean(page: Page) {
  await page.request.post(`${API}/scenarios/clean`);
  await expect(page.getByTestId("node-AHU-1")).toHaveAttribute("data-status", "ok", { timeout: 5_000 });
  await expect(page.getByTestId("node-EF-2")).toHaveAttribute("data-status", "ok", { timeout: 5_000 });
}

test.beforeEach(async ({ page }) => {
  await page.goto("/");
  await expect(page.getByTestId("conn")).toHaveAttribute("data-state", "live", { timeout: 10_000 });
  await resetToClean(page);
});

test("Link Down preset shows the fault within 2 s and clears after Clean", async ({ page }) => {
  const node = page.getByTestId("node-AHU-1");

  const t0 = Date.now();
  await page.getByTestId("preset-link_down").click();
  await expect(node).toHaveAttribute("data-status", "fail", { timeout: 2_000 });
  const detectMs = Date.now() - t0;
  console.log(`fault visible after ${detectMs} ms`);
  await expect(page.getByTestId("fault-badge-AHU-1")).toHaveText("LINK DOWN");
  await expect(page.getByTestId("check-AHU-1-Reachable")).toHaveAttribute("data-status", "fail");

  await page.getByTestId("filter-fail").click();
  await expect(page.getByTestId("diff-row")).toHaveCount(1);
  await expect(page.getByTestId("diff-row").first()).toContainText("AHU-1");

  await page.getByTestId("preset-clean").click();
  await expect(node).toHaveAttribute("data-status", "ok", { timeout: 2_000 });
  await expect(page.getByTestId("fault-badge-AHU-1")).toHaveCount(0);
  await expect(page.getByTestId("diff-row")).toHaveCount(0); // fail filter still on, nothing failing
});

test("Break Fix button breaks on first click and fixes on second", async ({ page }) => {
  const btn = page.getByTestId("break-fix");
  const node = page.getByTestId("node-EF-2");
  await expect(btn).toHaveText("Break it");

  await btn.click();
  await expect(node).toHaveAttribute("data-status", "fail", { timeout: 2_000 });
  await expect(btn).toHaveText("Fix it");

  await btn.click();
  await expect(node).toHaveAttribute("data-status", "ok", { timeout: 2_000 });
  await expect(btn).toHaveText("Break it");
});

test("export links download reports", async ({ page }) => {
  for (const f of ["json", "csv", "md", "pdf"]) {
    const href = await page.getByTestId(`export-${f}`).getAttribute("href");
    const r = await page.request.get(href!);
    expect(r.ok()).toBeTruthy();
  }
});
