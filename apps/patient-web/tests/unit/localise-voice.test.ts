import { describe, expect, it } from "vitest";
import { localiseLines } from "@/chat/model";
import { Localise } from "@/lib/schemas";

const base = { kind: "place", text: "Ağrı başın neresinde?", help: "Yerini resim üzerinde de gösterebilirsiniz." };

describe("the place question's voice (owner decision 103)", () => {
  it("is Viva's clip, with her note pose flag, when the api sent one; the help line keeps its own voice", () => {
    const lz = Localise.parse({ ...base, speaker: "viva", clip_url: "/api/v1/clips/a.mp3", help_speaker: "viva", help_clip_url: "/api/v1/clips/b.mp3" });
    expect(localiseLines(lz)).toEqual([
      { text: base.text, clip: "/api/v1/clips/a.mp3", notes: true },
      { text: base.help, clip: "/api/v1/clips/b.mp3", notes: true },
    ]);
    const live = Localise.parse({ ...base, kind: "check", speaker: "viva", clip_url: "/api/v1/clips/a.mp3", help_speaker: "vela" });
    expect(localiseLines(live)[1]).toEqual({ text: base.help, by: "vela" });
  });

  it("is Vela's live line without a clip (the older api too)", () => {
    expect(localiseLines(Localise.parse(base))).toEqual([{ text: base.text, by: "vela", sub: base.help }]);
    expect(localiseLines(Localise.parse({ ...base, speaker: "viva" }))[0]!.by).toBe("vela");
  });
});
