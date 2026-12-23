import assert from "node:assert/strict";
import { chromium } from "playwright-core";

const base = "http://127.0.0.1:3114";
const browser = await chromium.launch({
  executablePath:
    process.env.CHROME_PATH ||
    "C:/Program Files/Google/Chrome/Application/chrome.exe",
  headless: true,
});
try {
  const pages = [];
  for (const viewport of [
    { width: 1440, height: 900 },
    { width: 390, height: 844 },
  ]) {
    const response = await fetch("http://127.0.0.1:8014/api/eval/token", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        city: "Mumbai",
        diet: "veg",
        allergens: ["peanut"],
        budget: 4000,
      }),
    });
    assert.equal(response.status, 200);
    const context = await browser.newContext({ viewport });
    await context.addCookies([
      { name: "tg-access", url: base, value: (await response.json()).token },
    ]);
    const page = await context.newPage();
    pages.push(page);
  }
  const [desktop, mobile] = pages;
  await desktop.goto(base);
  await desktop
    .getByRole("button", { name: "Group order", exact: true })
    .click();
  await desktop.getByRole("button", { name: "Start a group" }).click();
  await desktop.getByRole("button", { name: "Generate invitation" }).click();
  const invite = await desktop
    .getByRole("textbox", { name: "Invitation link" })
    .inputValue();
  await mobile.goto(invite);
  await mobile.getByRole("button", { name: "Join invited group" }).click();
  await mobile.getByText("Your items", { exact: true }).waitFor();
  await desktop.getByText("Guest", { exact: true }).waitFor();
  assert.equal(
    await mobile.getByRole("button", { name: "Generate invitation" }).count(),
    0,
  );
  for (const page of pages) {
    assert(
      await page.evaluate(
        () => document.documentElement.scrollWidth <= innerWidth,
      ),
    );
  }
  await mobile.getByRole("button", { name: "Toggle navigation" }).click();
  await mobile.getByRole("button", { name: "Genie", exact: true }).click();
  await mobile.getByRole("textbox", { name: "Message Genie" }).waitFor();
  await mobile.locator(".cartToggle").click();
  await mobile.getByRole("heading", { name: "Your cart is empty" }).waitFor();
  await mobile.getByRole("button", { name: "Close cart" }).click();
  console.log(
    "Desktop and 390px mobile group, composer and drawer checks passed",
  );
} finally {
  await browser.close();
}
