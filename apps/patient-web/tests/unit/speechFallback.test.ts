import { describe, expect, it, vi } from "vitest";
import { SpeechQueue, type SpeechItem } from "@/chat/speech";

const settle = () => new Promise((r) => setTimeout(r, 0));

describe("a line whose clip is missing on this pod is said live, never left silent", () => {
  it("the clip fails to play: the line is asked of live speech and that is played", async () => {
    const played: string[] = [];
    const resolve = vi.fn(async (item: SpeechItem) => (item.clip ? item.clip : "/api/v1/clips/live.mp3"));
    const onSilent = vi.fn();
    const q = new SpeechQueue({
      resolve,
      play: async (url) => {
        played.push(url);
        return url !== "/api/v1/clips/missing.mp3"; // the paired clip 404s here
      },
      stop: () => undefined,
      onSilent,
    });
    q.enqueue({ id: 1, text: "Şikâyetiniz ne zaman başladı?", clip: "/api/v1/clips/missing.mp3" });
    await settle();
    await settle();
    expect(played).toEqual(["/api/v1/clips/missing.mp3", "/api/v1/clips/live.mp3"]);
    // Owner addendum 2026-12-22, item 7: said live by Vela (the on-prem voice), never the host's voice.
    expect(resolve).toHaveBeenCalledWith(expect.objectContaining({ clip: null, speaker: "vela" }), expect.anything());
    expect(onSilent).not.toHaveBeenCalled();
  });

  it("neither the clip nor live speech: the line is reported silent (its text stays on screen)", async () => {
    const onSilent = vi.fn();
    const q = new SpeechQueue({ resolve: async () => null, play: async () => false, stop: () => undefined, onSilent });
    q.enqueue({ id: 2, text: "Ateşiniz var mı?", clip: "/api/v1/clips/missing.mp3" });
    await settle();
    await settle();
    expect(onSilent).toHaveBeenCalledWith(expect.objectContaining({ id: 2 }));
  });

  it("a clip that plays is not asked again", async () => {
    const resolve = vi.fn(async () => "/api/v1/clips/live.mp3");
    const q = new SpeechQueue({ resolve, play: async () => true, stop: () => undefined });
    q.enqueue({ id: 3, text: "Merhaba", clip: "/api/v1/clips/own.mp3" });
    await settle();
    expect(resolve).not.toHaveBeenCalled();
  });
});
