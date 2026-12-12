import { expect, test } from "@playwright/test";

/**
 * Hits a real web origin (local or DEMO_BASE_URL). Requires API behind the same
 * origin or NEXT_PUBLIC_API_URL pointing at a live API with mock LLM.
 */
test.describe("demo loop against real site", () => {
  test("health, register, disclaimer on review path", async ({ page, request }) => {
    const apiBase = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";
    const health = await request.get(`${apiBase}/health`);
    expect(health.ok()).toBeTruthy();
    expect(await health.json()).toMatchObject({ status: "ok" });

    const email = `e2e_${Date.now()}@complibot.local`;
    const password = "password-long-enough";

    await page.goto("/login?mode=register");
    await page.getByLabel("Name").fill("E2E Reviewer");
    await page.getByLabel("Email").fill(email);
    await page.getByLabel("Password").fill(password);
    await page.getByRole("button", { name: /create|sign/i }).click();
    await expect(page).toHaveURL(/\/projects/, { timeout: 30_000 });

    await page.getByRole("button", { name: /new project|create/i }).first().click().catch(() => {});
    // Projects page may use a form — create via API if UI differs.
    const token = await page.evaluate(() => localStorage.getItem("cc_token"));
    expect(token).toBeTruthy();

    const proj = await request.post(`${apiBase}/v1/projects`, {
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      data: { name: "E2E Project", frameworkCodes: ["GDPR"] },
    });
    expect(proj.ok()).toBeTruthy();
    const projectId = (await proj.json()).id as string;

    await page.goto(`/projects/${projectId}`);
    await expect(page.getByText(/Demo only/i)).toBeVisible();

    const paste = await request.post(`${apiBase}/v1/projects/${projectId}/documents/paste`, {
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      data: {
        title: "synthetic-dpa",
        text: "Data Processing Agreement (DPA). The Processor shall process Personal Data only on documented instructions and implement encryption at rest and in transit.",
      },
    });
    expect(paste.ok()).toBeTruthy();
    const docId = (await paste.json()).id as string;

    const review = await request.post(`${apiBase}/v1/projects/${projectId}/reviews`, {
      headers: { Authorization: `Bearer ${token}`, "Content-Type": "application/json" },
      data: { documentIds: [docId] },
    });
    expect(review.ok()).toBeTruthy();
    const reviewId = (await review.json()).id as string;

    await page.goto(`/reviews/${reviewId}`);
    await expect(page.getByText(/Not legal advice/i)).toBeVisible({ timeout: 60_000 });

    // Wait for mock findings (inline worker).
    await expect
      .poll(
        async () => {
          const snap = await request.get(`${apiBase}/v1/reviews/${reviewId}/snapshot`, {
            headers: { Authorization: `Bearer ${token}` },
          });
          const body = await snap.json();
          return (body.findings ?? []).length;
        },
        { timeout: 90_000 },
      )
      .toBeGreaterThan(0);

    const report = await request.post(`${apiBase}/v1/projects/${projectId}/reports`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    expect(report.ok()).toBeTruthy();
    const reportBody = await report.json();
    expect(reportBody.payload.disclaimer).toMatch(/not legal advice/i);

    await page.goto(`/projects/${projectId}/report`);
    await expect(page.getByText(/not legal advice/i)).toBeVisible({ timeout: 30_000 });
  });
});
