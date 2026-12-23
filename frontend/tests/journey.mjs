import assert from "node:assert/strict";
import { mkdir } from "node:fs/promises";
import { chromium } from "playwright-core";
const base = process.env.TEST_FRONTEND_URL || "http://127.0.0.1:3109",
  screens = process.env.SCREENSHOT_DIR;
const browser = await chromium.launch({
  executablePath:
    process.env.CHROME_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
try {
  const context = await browser.newContext({
    viewport: { width: 1440, height: 900 },
  });
  const page = await context.newPage();
  const errors = [];
  page.on("pageerror", (e) => errors.push(e.message));
  await page.goto(base);
  await page.getByRole("heading", { name: "Welcome back" }).waitFor();
  if (screens) {
    await mkdir(screens, { recursive: true });
    await page.screenshot({ path: screens + "/signin.png" });
  }
  const r = await fetch("http://127.0.0.1:8000/api/eval/token", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      city: "Mumbai",
      diet: "veg",
      allergens: ["peanuts"],
      budget: 900,
    }),
  });
  assert.equal(r.status, 200);
  await context.addCookies([
    {
      name: "tg-access",
      value: (await r.json()).token,
      url: base,
      httpOnly: true,
      sameSite: "Strict",
    },
  ]);
  await page.reload();
  await page
    .getByRole("heading", { name: "What are you craving today?" })
    .waitFor();
  for (const width of [1440, 1024, 768, 390, 360]) {
    await page.setViewportSize({ width, height: 850 });
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
    if (screens)
      await page.screenshot({ path: screens + "/workspace-" + width + ".png" });
  }
  const start = Date.now();
  await page.getByLabel("Message Genie").fill("Find vegetarian rice under 900");
  await page.getByLabel("Send message").click();
  await page
    .getByText("Understanding your request…", { exact: true })
    .first()
    .waitFor();
  const progress = Date.now() - start;
  await page.getByRole("button", { name: "Add", exact: true }).first().click();
  console.log(
    "Discovery progress and recommendation latency (ms)",
    progress,
    Date.now() - start,
  );
  await page.locator(".cartToggle").click();
  await page.getByLabel("Increase quantity").click();
  await page.locator(".line").getByText("× 2", { exact: false }).waitFor();
  await page.getByRole("button", { name: "Review order" }).click();
  await page.getByRole("button", { name: "Confirm simulated order" }).waitFor();
  assert.equal(
    await page.getByRole("button", { name: "Track order" }).count(),
    0,
  );
  if (screens) await page.screenshot({ path: screens + "/checkout.png" });
  await page.getByRole("button", { name: "Confirm simulated order" }).click();
  await page
    .getByText("Your order has been delivered.", { exact: true })
    .waitFor({ timeout: 150000 });
  await page.getByRole("button", { name: "Track order" }).click();
  await page.getByRole("heading", { name: "My orders" }).waitFor();
  await page
    .getByText(/DELIVERED/)
    .first()
    .waitFor();
  assert.deepEqual(errors, []);
  console.log(
    "Authenticated catalogue, cart, preview, confirmation and order history passed across five viewport checks.",
  );
} finally {
  await browser.close();
}
