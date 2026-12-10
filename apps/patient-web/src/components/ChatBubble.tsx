import type { ReactNode } from "react";

export type ChatBubbleProps = {
  from: "assistant" | "patient";
  children: ReactNode;
  compact?: boolean;
};

/** One turn of the conversation history. */
export function ChatBubble({ from, children, compact }: ChatBubbleProps) {
  return <div className={["pw-bubble", `pw-bubble--${from}`, compact && "pw-bubble--compact"].filter(Boolean).join(" ")}>{children}</div>;
}
