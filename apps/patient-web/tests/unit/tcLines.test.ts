import { describe, expect, it } from "vitest";
import { DICTS } from "@/i18n";
import { phraseClipKey } from "@/stage/tcLines";

/** Kit 3f.2: the T.C. lines' clip keys, as the clip store (onvizit_protocols.compiler.clip_sha256) computes them. */
const KEYS: [string, "tr" | "en" | "ar" | "ru", string][] = [
    ["ask", "tr", "646519e776ba8f88fc47daf82273d2dbbb0ae8a815cc7183638c08c6a63defa5"],
    ["pick", "tr", "8784566b646e1a51448df2c6b6e8f0421977562c435abbb5996b26ed89a2682d"],
    ["found", "tr", "e873c948b04516a2eddf66a6e4b267b93ce6c4dd969a360b3896e82ebbd5bf55"],
    ["exists", "tr", "c6c88332d9f6e1904cf8c52fd7394e19c6dcd858537a7a389e83099e1353318e"],
    ["notFound", "tr", "29b64331289f4427f80ce8762f59126b5db1a2eaa5f60e7cc662cb30a3c617cb"],
    ["invalid", "tr", "5511eab1def8025a7fa3a8e9133665021b5257be71f643fdbbaff1b25f6fb90c"],
    ["expired", "tr", "4e13c74281380ee1fa43bc3da0a58027a6c3fde400af23e3294ff561e243c10b"],
    ["gone", "tr", "2c9b803f373bdbd1b96b0ec544c8bfc4f35a00c2abe95eaae05ebfb1ace45229"],
    ["ask", "en", "c22880ee377ad6e0ead4feb4e8eb97769721dbbf04c78847f2c41b83be353c83"],
    ["pick", "en", "d4c6f9f473842ed923ce04e9c006052cdb11faf6da5734105bad2e4142a42e31"],
    ["found", "en", "1e5d81f096c8a3554126ba3eae29c70eff51c869e65c1d0f4569a2504023179d"],
    ["exists", "en", "cea27c707c4f6394466dcd23a99a54a869b61f16017a51b1e6b31f8c0b804e83"],
    ["notFound", "en", "489da4cf5ca1484985ddd3caf223094f54ed2c8a5246128ebd9e801816561e41"],
    ["invalid", "en", "f0987a5c09ecd1fe5776d93c0a326862b1ba604e97fbccedcd641dd987b0062e"],
    ["expired", "en", "969d03cc3f0b817a4ef80d96c6ca152df78a07ef1d93c431885b39cac93a28a0"],
    ["gone", "en", "00f79cda99f5326b5558fcf3211f062357b03a31a6cb343be236c41961a0db78"],
    ["ask", "ar", "ec84d0b77a13baed3f1097f94f53abbb3c8c221967b2315aa7df741cc29a1f7e"],
    ["pick", "ar", "0ebf5ca0fdb0cc7df5d5656945ecb42dbfa0fc4c1f260eadb7f62aec39e2a22e"],
    ["found", "ar", "82b63bd5afe14bb500041b38f49f858c8c3e0d777fef8153aec0ee6a81ac11b5"],
    ["exists", "ar", "b736608f915c2f7c83c45ad4126c81b71915dec7c285504e9d323a2b0e100f6d"],
    ["notFound", "ar", "8bf4a6f60f78b94f94546f9950a5f6217f15c6a62d08943fe1ccd0f655614997"],
    // the formal plural «هل تدخلونه» (2026-12-24, as ar.ts and booth_phrase_clips): a new clip key; live voice until rendered
    ["invalid", "ar", "8e204acce18ab14d3f80977d9cc3a5cdd51735eb1bba5c936ce0e978c85ec508"],
    ["expired", "ar", "fb7de502e162beff05bc565d9fbc120a32e915446d7475e8038fa8c8dbc1522b"],
    ["gone", "ar", "01fd4e1143a38ca674b1f742fb6932158d64fc2a8d2eb2f3caf8db30d319cdbb"],
    ["ask", "ru", "2e08207fc0b31b7828f0adbe1b883b6c420809ec3b318be85dcdf020776eb798"],
    ["pick", "ru", "07a6c319dce03f1997eb66b3e1ebe7623975866aa02c29c59a97b543f84b4683"],
    ["found", "ru", "d4aee1a97c16d075c98063fc111a3f073d55d100c8733ceebe9c5a976f91e679"],
    ["exists", "ru", "335a7677c08610007984375fcfc4d5dab170104c6e4e37b92b16ccc7d1d4d6d2"],
    ["notFound", "ru", "f2846450273fd613fb2639be4ad7c41f2a1d87ba41313a08f85576d80e84b7a3"],
    ["invalid", "ru", "4165cf8e86abe88428fa57057c2219d6193968fa0c32f573186bfc85983897f9"],
    ["expired", "ru", "c9927c25165e4beeba7cffbf52251bea46c1e378e8e5503df6d37d28059c8c9b"],
    ["gone", "ru", "0201694c69e336b66b41e8f8be91755111f859a972d615fcb2ecebc8af2cab12"],
];

describe("kit 3f.2: the T.C. lines' clip keys", () => {
  it("are the clip store's keys for every line in every language", async () => {
    for (const [key, lang, sha] of KEYS) {
      const text = (DICTS[lang].stage.onboarding as unknown as Record<string, string>)[key]!;
      expect(await phraseClipKey(text, lang), `${key}/${lang}`).toBe(sha);
    }
  });
  it("leaves a text with a numeral to the server (it says numerals as words)", async () => {
    expect(await phraseClipKey("Saat 9", "tr")).toBeNull();
  });
});
