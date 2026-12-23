import { expect, test, type Page } from "@playwright/test";
import { createHash } from "node:crypto";
import type { IncomingMessage } from "node:http";
import type { Socket } from "node:net";
import { join } from "node:path";
import { FixtureApi } from "../e2e/fixtureApi";
import { startStaticServer, type StaticServer } from "./staticServer";

/**
 * The kiosk's way in with no certificate (docs/handoff/kiosk-access.md): an SSH tunnel brings the pod's
 * plain-HTTP booth listener to this computer, and the kiosk browser opens http://localhost:<port>.
 * `localhost` is a secure context, so the microphone opens with the kiosk scripts' flags alone (no
 * permission granted by the test); a non-loopback http address is not. The booth's cookies there carry no
 * `Secure` flag (the API's tunnel cookie), and the speech socket is ws://localhost.
 */

const OUT = join(process.cwd(), "out");

// The flags of scripts/kiosk (the microphone prompt is answered by the browser), a fake microphone for
// CI, and a name that is not loopback for the contrast.
test.use({
  launchOptions: {
    args: ["--use-fake-ui-for-media-stream", "--use-fake-device-for-media-stream", "--host-resolver-rules=MAP kiosk.test 127.0.0.1"],
  },
});

type Seen = { path: string; origin: string | null; cookie: string | null; frames: number };

/** A minimal WebSocket end for the speech socket: the handshake, masked client frames in, text frames out. */
function speechSocket(seen: Seen[]) {
  return (req: IncomingMessage, socket: Socket) => {
    const key = String(req.headers["sec-websocket-key"] ?? "");
    const accept = createHash("sha1").update(`${key}258EAFA5-E914-47DA-95CA-C5AB0DC85B11`).digest("base64");
    socket.write(`HTTP/1.1 101 Switching Protocols\r\nUpgrade: websocket\r\nConnection: Upgrade\r\nSec-WebSocket-Accept: ${accept}\r\n\r\n`);
    const entry: Seen = { path: req.url ?? "", origin: req.headers.origin ?? null, cookie: req.headers.cookie ?? null, frames: 0 };
    seen.push(entry);
    const text = (body: string) => {
      const data = Buffer.from(body, "utf8");
      socket.write(Buffer.concat([Buffer.from([0x81, data.length]), data])); // short frames only
    };
    let pending = Buffer.alloc(0);
    socket.on("data", (chunk: Buffer) => {
      pending = Buffer.concat([pending, chunk]);
      while (pending.length >= 2) {
        const opcode = pending[0]! & 0x0f;
        let length = pending[1]! & 0x7f;
        let offset = 2;
        if (length === 126) {
          if (pending.length < 4) return;
          length = pending.readUInt16BE(2);
          offset = 4;
        } else if (length === 127) {
          if (pending.length < 10) return;
          length = Number(pending.readBigUInt64BE(2));
          offset = 10;
        }
        if (pending.length < offset + 4 + length) return;
        pending = pending.subarray(offset + 4 + length);
        if (opcode === 0x8) return socket.end();
        if (opcode === 0x2) {
          entry.frames += 1;
          if (entry.frames === 3) text(JSON.stringify({ type: "partial", text: "başım ağrıyor", words: [], stt_run_id: "run-tunnel" }));
        }
      }
    });
    socket.on("error", () => socket.destroy());
  };
}

const seen: Seen[] = [];
let booth: StaticServer;

test.beforeAll(async () => {
  booth = await startStaticServer({
    out: OUT,
    host: "localhost",
    upgrade: speechSocket(seen),
    // The gateway's per-kiosk label, set on pages of the tunnel listener only.
    pageHeaders: { "Set-Cookie": "onvizit_kiosk=kiosk-label-0123456789; Max-Age=600; Path=/; HttpOnly; SameSite=Strict" },
    stub: (req, url) => {
      // The API's booth cookie on the tunnel: no Secure, no __Host- name.
      if (url.pathname === "/prime") return { status: 200, body: {}, headers: { "Set-Cookie": "onvizit_booth=tok-1; Path=/; HttpOnly; SameSite=Strict" } };
      if (url.pathname === "/echo") return { status: 200, body: { cookie: req.headers.cookie ?? null, origin: req.headers.origin ?? null } };
      return null;
    },
  });
});
test.afterAll(async () => {
  await booth.close();
});

const port = () => new URL(booth.origin).port;

async function micOn(page: Page) {
  return page.evaluate(async () => {
    if (!window.isSecureContext || !navigator.mediaDevices) return { secure: window.isSecureContext, tracks: -1 };
    const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
    const tracks = stream.getAudioTracks().length;
    stream.getTracks().forEach((t) => t.stop());
    return { secure: true, tracks };
  });
}

test("http://localhost and http://127.0.0.1 are secure contexts: the microphone opens with no certificate", async ({ page }) => {
  for (const host of ["localhost", "127.0.0.1"]) {
    await page.goto(`http://${host}:${port()}/`);
    expect(await micOn(page)).toEqual({ secure: true, tracks: 1 });
  }
});

test("a plain-HTTP address that is not loopback is not: the reason the kiosk uses the tunnel", async ({ page }) => {
  await page.goto(`http://kiosk.test:${port()}/`);
  expect(await micOn(page)).toEqual({ secure: false, tracks: -1 });
});

test("a booth visit over http://localhost: cookies without Secure are kept, the speech socket is ws://localhost", async ({ page }) => {
  const api = new FixtureApi({ resumeAt: "narrative", mode: "voice" });
  await api.install(page);
  await page.addInitScript(() => {
    window.sessionStorage.setItem("onvizit.consents", JSON.stringify(["health_data_processing", "voice_recording"]));
  });
  await page.goto(`${booth.origin}/`);
  expect(await page.evaluate(() => window.isSecureContext)).toBe(true);
  // The booth cookie as the API sets it on the tunnel: the browser keeps it and sends it back.
  await page.evaluate(() => fetch("/prime", { method: "POST" }).then((r) => r.ok));
  const echoed = await page.evaluate(() => fetch("/echo", { method: "POST" }).then((r) => r.json() as Promise<{ cookie: string | null; origin: string | null }>));
  expect(echoed.cookie).toContain("onvizit_booth=tok-1");
  expect(echoed.cookie).toContain("onvizit_kiosk=kiosk-label-0123456789");
  expect(echoed.origin).toBe(booth.origin);

  // The patient speaks: the fake microphone streams to ws://localhost, with the page's origin and cookies.
  seen.length = 0;
  await page.getByRole("button", { name: "Konuşarak cevap ver" }).click();
  await expect(page.locator(".pw-composer__live")).toContainText("başım ağrıyor", { timeout: 15_000 });
  expect(seen).toHaveLength(1);
  expect(seen[0]!.path).toMatch(/^\/api\/v1\/sessions\/[^/]+\/stt/);
  expect(seen[0]!.origin).toBe(booth.origin);
  expect(seen[0]!.cookie).toContain("onvizit_booth=tok-1");
  expect(seen[0]!.frames).toBeGreaterThanOrEqual(3);
});
