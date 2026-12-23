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

describe("#425: a play that fails is tried once more, then the line is reported silent with its cause", () => {
  it("the browser refused the sound: the same audio once more (at the next touch), then silent as blocked", async () => {
    const played: { url: string; retry: boolean }[] = [];
    const resolve = vi.fn(async () => "/api/v1/clips/live.mp3");
    const onSilent = vi.fn();
    const q = new SpeechQueue({
      resolve,
      play: async (url, _current, retry) => {
        played.push({ url, retry: !!retry });
        return "blocked";
      },
      stop: () => undefined,
      onSilent,
    });
    q.enqueue({ id: 4, text: "Merhaba", clip: "/api/v1/clips/own.mp3" });
    for (let i = 0; i < 4; i++) await settle();
    expect(played).toEqual([
      { url: "/api/v1/clips/own.mp3", retry: false },
      { url: "/api/v1/clips/own.mp3", retry: true },
    ]);
    expect(resolve).not.toHaveBeenCalled();
    expect(onSilent).toHaveBeenCalledWith(expect.objectContaining({ id: 4, reason: "blocked" }));
  });

  it("a refused line that plays at the retry is heard: nothing is reported", async () => {
    let n = 0;
    const onSilent = vi.fn();
    const q = new SpeechQueue({ resolve: async () => null, play: async () => (n++ === 0 ? "blocked" : true), stop: () => undefined, onSilent });
    q.enqueue({ id: 5, text: "Merhaba", clip: "/api/v1/clips/own.mp3" });
    for (let i = 0; i < 4; i++) await settle();
    expect(n).toBe(2);
    expect(onSilent).not.toHaveBeenCalled();
  });

  it("a line said live whose audio does not play (the pod's stored clip answers 503) is asked of live speech", async () => {
    const asked: { clip: string | null; live?: boolean }[] = [];
    const played: string[] = [];
    const q = new SpeechQueue({
      resolve: async (item) => {
        asked.push({ clip: item.clip, live: item.live });
        return item.live ? "/api/v1/clips/vela.mp3" : "/api/v1/clips/shipped.mp3";
      },
      play: async (url) => {
        played.push(url);
        return url !== "/api/v1/clips/shipped.mp3";
      },
      stop: () => undefined,
    });
    q.enqueue({ id: 6, text: "Merhaba, hoş geldiniz!", clip: null });
    for (let i = 0; i < 4; i++) await settle();
    expect(asked).toEqual([{ clip: null, live: undefined }, { clip: null, live: true }]);
    expect(played).toEqual(["/api/v1/clips/shipped.mp3", "/api/v1/clips/vela.mp3"]);
  });

  it("only once: a second failure is not tried a third time", async () => {
    const play = vi.fn(async () => false);
    const onSilent = vi.fn();
    const q = new SpeechQueue({ resolve: async () => "/api/v1/clips/live.mp3", play, stop: () => undefined, onSilent });
    q.enqueue({ id: 7, text: "Ateşiniz var mı?", clip: null });
    for (let i = 0; i < 6; i++) await settle();
    expect(play).toHaveBeenCalledTimes(2);
    expect(onSilent).toHaveBeenCalledWith(expect.objectContaining({ id: 7, reason: "failed" }));
  });
});
