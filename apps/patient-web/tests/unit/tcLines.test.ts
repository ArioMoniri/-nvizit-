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
    ["ask", "ar", "2bbf73546d23ca950d88aa8311525cd05b5fa532b946eb502d47329c28b1eeb5"],
    ["pick", "ar", "2c5b7b0a680368189022553cf88c16bf4ae8c0bfef182b42c9f17965a3bc276e"],
    ["found", "ar", "4828c14aa110c242e9731c273f4ab53da6e545335e315d803f06c3a2b977e40c"],
    ["exists", "ar", "fb95e00b5c9fc2368e1d91d807df5be2db43068aaa1212c7dee82d8113cb032d"],
    ["notFound", "ar", "e4bf728b0df834e2016f98c7d1bcba97c18970e08ca719ec4969da0b1f33652e"],
    ["invalid", "ar", "77f8ca3b5798a3a2731c1d245a62ec72fb401ebdfedd85005aee9b6fbcb8b173"],
    ["expired", "ar", "3581dd08bff9e66852c228ba95fa28b05d47e5d23fed3e58fc687e5a6781e5ba"],
    ["gone", "ar", "7ff86e39f1c6d1334afa7c3dc608e66ef20e6f744c92b4baacc312269d87c35f"],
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
