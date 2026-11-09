// End-to-end test of the whole user journey in a real browser (Chromium via Playwright), against
// the running compose stack in replay mode. Every step goes through the portal as a person would.
//
//   NAWAT_DEMO_PASSWORD=... node journey.mjs [https://localhost:8443]
//   SHOTS=dir  also save a screenshot of each step (testing evidence)
//
// 1  wrong password is refused with a message
// 2  analyst loads example brief B13, has Nawat read the needs, sees the proposed systems
// 3  the check runs to a draft with an answer per need
// 4  analyst changes one answer with a reason; the change is shown
// 5  analyst sends it for review; reviewer approves it
// 5b the reviewer replays it (FR7) and sees how many labels match
// 6  administrator rolls back to v1 and promotes v2 again; the live release changes each time
import { chromium } from "playwright";
import { mkdirSync } from "node:fs";

const BASE = process.argv[2] || "https://localhost:8443";
const PW = process.env.NAWAT_DEMO_PASSWORD;
const SHOTS = process.env.SHOTS;
if (!PW) throw new Error("set NAWAT_DEMO_PASSWORD");
if (SHOTS) mkdirSync(SHOTS, { recursive: true });

const browser = await chromium.launch();
const ctx = await browser.newContext({ ignoreHTTPSErrors: true, viewport: { width: 1280, height: 900 } }); // Caddy's local CA
const page = await ctx.newPage();
page.on("dialog", (d) => d.accept()); // the rollback confirmation
let step = 0;
const shot = async (name) => SHOTS && page.screenshot({ path: `${SHOTS}/${String(++step).padStart(2, "0")}-${name}.png`, fullPage: true });
const ok = (msg) => console.log(`ok  ${msg}`);

async function signIn(email, password = PW) {
  await page.goto(BASE + "/");
  await page.fill("#email", email);
  await page.fill("#pw", password);
  await page.getByRole("button", { name: "Sign in" }).click();
}
async function signOut() {
  await page.getByRole("button", { name: "Sign out" }).click();
  await page.locator("#email").waitFor();
}

// 1
await signIn("analyst@nawat.test", "not-the-password");
await page.getByText("Wrong email or password").waitFor();
await shot("wrong-password");
ok("wrong password refused");

// 2
await signIn("analyst@nawat.test");
await page.getByRole("heading", { name: "Check a new AI initiative" }).waitFor();
await page.getByRole("button", { name: "New assessment" }).click();
await page.getByLabel("Load an example brief").selectOption("B13");
await page.getByRole("heading", { name: "What Nawat read from the brief" }).waitFor();
await page.getByRole("button", { name: "Read the brief again" }).click(); // the model reads the needs itself
await page.getByText("Reading the brief").waitFor({ state: "detached" });
await page.getByRole("heading", { name: "What Nawat read from the brief" }).waitFor();
const needs = await page.locator(".req").count();
if (needs < 1) throw new Error("no needs read from the brief");
await shot("needs-and-systems");
ok(`brief read: ${needs} needs`);

// 3
await page.getByRole("button", { name: "Looks right, check" }).click();
await page.getByRole("heading", { name: /What Nawat found/ }).waitFor({ timeout: 180_000 });
const assessmentUrl = page.url();
const answers = await page.locator(".ans-head").count();
if (answers !== needs) throw new Error(`${answers} answers for ${needs} needs`);
await shot("draft");
ok(`draft ready with ${answers} answers (${assessmentUrl.split("#")[1]})`);

// 4
await page.locator(".ans-head").first().click(); // open the first answer
await page.getByRole("button", { name: "Change the answer" }).first().click();
const editor = page.locator(".editor");
const choices = editor.locator(".choices button");
const current = await editor.locator('.choices button[aria-pressed="true"]').textContent();
for (let i = 0; i < (await choices.count()); i++) {
  if ((await choices.nth(i).textContent()) !== current) { await choices.nth(i).click(); break; }
}
await editor.locator("input[type=text]").fill("End-to-end test: the reviewer should see this reason");
await editor.getByRole("button", { name: "Save" }).click();
await page.getByText("End-to-end test: the reviewer should see this reason").waitFor();
await shot("answer-changed");
ok(`answer changed from ${current}`);

// 5
await page.getByRole("button", { name: "Send for review" }).click();
await page.locator(".status.big", { hasText: "With reviewer" }).waitFor();
await signOut();
await signIn("reviewer@nawat.test");
await page.goto(assessmentUrl);
await page.getByRole("heading", { name: "Your decision" }).waitFor();
await page.getByText("End-to-end test: the reviewer should see this reason").waitFor();
await page.getByRole("button", { name: "Approve" }).click();
await page.locator(".status.big", { hasText: "Approved" }).waitFor();
await shot("approved");
ok("sent for review and approved");

// 5b FR7: the reviewer replays the approved assessment with its recorded release
await page.getByText(/^Replays \(/).click();
await page.getByRole("button", { name: "Replay this assessment" }).click();
const same = page.getByRole("cell", { name: /^\d+ of \d+$/ });
await same.waitFor({ timeout: 180_000 });
await shot("replayed");
ok(`replayed: ${await same.textContent()} rows gave the same label`);

// 6
await signOut();
await signIn("admin@nawat.test");
await page.goto(BASE + "/#/admin");
await page.getByRole("heading", { name: "Releases and health" }).waitFor();
const row = (rid) => page.locator("tbody tr", { has: page.locator("strong", { hasText: new RegExp(`^${rid}$`) }) });
await page.getByRole("button", { name: /Roll back/ }).click();
await row("v1").locator(".tag.live").waitFor();
await shot("rolled-back-to-v1");
ok("rolled back to v1");
await row("v2").getByRole("button", { name: "Promote" }).click();
await row("v2").locator(".tag.live").waitFor();
await shot("v2-promoted");
ok("v2 promoted again");

await browser.close();
console.log("E2E JOURNEY PASSED");
