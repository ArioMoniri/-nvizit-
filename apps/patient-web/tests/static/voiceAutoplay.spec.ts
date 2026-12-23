import { expect, test } from "@playwright/test";
import { join } from "node:path";
import { FixtureApi } from "../e2e/fixtureApi";
import { GesturelessBooth } from "./autoplay";
import { startStaticServer, type StaticServer } from "./staticServer";

/**
 * Owner report (kit 3c, #425): on the booth monitor the pre-visit voice "works sometimes, mostly not", and
 * "she acts as if speaking, but no sound". The pod build under the kiosk browser's autoplay policy: the
 * voice must be heard for every line after the patient's first touch, and her mouth moves only while it is.
 */
const POLICY = process.env.AUTOPLAY ?? "user-gesture-required";
test.use({ launchOptions: { args: [`--autoplay-policy=${POLICY}`] } });

let srv: StaticServer;
test.beforeAll(async () => {
  srv = await startStaticServer({ out: join(process.cwd(), "out") });
});
test.afterAll(() => srv.close());

test(`a full visit under the kiosk's autoplay policy (${POLICY}): every line is heard after the first touch`, async ({ page }) => {
  test.setTimeout(300_000);
  const api = new FixtureApi({ resumeAt: "consent", presentation: {}, collected: true, clips: true });
  await api.install(page);
  const booth = new GesturelessBooth(page);
  await booth.install();
  await page.goto(`${srv.origin}/`);
  // The first touches: the consent (on the pod, the T.C. keypad before it).
  await booth.tap(/^Sağlık bilgilerimin/);
  await booth.tap(/^Devam et/);
  await booth.line("Merhaba, hoş geldiniz");
  try {
  // The patient listens to the whole introduction without touching, then says she is ready.
  await booth.line("Bu da ekip arkadaşım Vida");
  await booth.wait(12_000);
  await booth.tap(/^Hazırım/);
  await booth.line("Randevunuz Kardiyoloji");
  await booth.wait(3000);
  await booth.tap(/^Evet, buraya geldim/);
  await booth.line("Bugün sizi buraya ne getirdi");
  await booth.wait(9000);
  await booth.tap("Yanıtınız");
  await booth.type("İki gündür göğsümde baskı var");
  await booth.tap(/^Gönder/);
  await booth.tap(/^Evet, hepsi doğru/);
  await booth.line("Ağrı kolunuza");
  await booth.wait(9000);
  await booth.tap(/^Hayır/);
  await booth.line("miligram");
  await booth.wait(9000);
  } finally {
    console.log(booth.lines().map((l) => `${l.heard ? "HEARD " : "SILENT"} blocked=${l.blocked} ${l.text.slice(0, 50)}`).join("\n"));
  }
  const lines = booth.lines();
  expect(lines.length).toBeGreaterThan(5);
  expect(lines.filter((l) => !l.heard).map((l) => l.text)).toEqual([]);
});
