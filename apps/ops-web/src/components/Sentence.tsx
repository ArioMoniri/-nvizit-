import { Highlight } from "@onvizit/ui";
import type { Sentence } from "@/lib/sentence";

export function SentenceText({ sentence }: { sentence: Sentence }) {
  return (
    <>
      {sentence.map((p, i) =>
        typeof p === "string" ? (
          <span key={i}>{p}</span>
        ) : (
          <Highlight key={i} tone={p.tone}>
            {p.text}
          </Highlight>
        ),
      )}
    </>
  );
}
