import type { SVGProps } from "react";

export type IconName =
  | "check"
  | "clock"
  | "alert"
  | "info"
  | "archive"
  | "platform"
  | "close"
  | "search"
  | "bell"
  | "chevron-down"
  | "chevron-right"
  | "mic"
  | "keyboard"
  | "retry"
  | "dot"
  | "spark"
  | "hospital"
  | "inbox"
  | "arrow-right"
  | "arrow-up"
  | "stop"
  | "speaker"
  | "speaker-off"
  | "plus";

const paths: Record<IconName, string> = {
  check: "M5 12.5l4.2 4.2L19 7",
  clock: "M12 7v5l3 2M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z",
  alert: "M12 8v5M12 16.5v.5M10.3 3.9L2.6 17.5A2 2 0 0 0 4.3 20.5h15.4a2 2 0 0 0 1.7-3L13.7 3.9a2 2 0 0 0-3.4 0z",
  info: "M12 11v5M12 8v.5M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18z",
  archive: "M4 7h16M5 7v11a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2V7M4 4h16v3H4zM10 11h4",
  platform: "M4 6h16v9H4zM9 19h6M12 15v4",
  close: "M6 6l12 12M18 6L6 18",
  search: "M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4",
  bell: "M6 16V11a6 6 0 1 1 12 0v5l1.5 2h-15zM10 20a2 2 0 0 0 4 0",
  "chevron-down": "M6 9l6 6 6-6",
  "chevron-right": "M9 6l6 6-6 6",
  mic: "M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3zM5 11a7 7 0 0 0 14 0M12 18v3",
  keyboard: "M3 7h18v11H3zM7 11h.01M11 11h.01M15 11h.01M8 15h8",
  retry: "M4 12a8 8 0 1 0 2.3-5.7M4 4v4h4",
  dot: "M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6z",
  spark: "M12 3v4M12 17v4M3 12h4M17 12h4M6 6l2.5 2.5M15.5 15.5L18 18M6 18l2.5-2.5M15.5 8.5L18 6",
  hospital: "M4 21V7l8-4 8 4v14M10 21v-5h4v5M12 8v5M9.5 10.5h5",
  inbox: "M3 13l3-8h12l3 8v6H3zM3 13h5l1 2h6l1-2h5",
  "arrow-right": "M5 12h14M13 6l6 6-6 6",
  "arrow-up": "M12 19V5M6 11l6-6 6 6",
  stop: "M7 7h10v10H7z",
  speaker: "M4 10v4h4l5 4V6L8 10H4zM16.5 8.5a5 5 0 0 1 0 7M19 6a8.5 8.5 0 0 1 0 12",
  "speaker-off": "M4 10v4h4l5 4V6L8 10H4zM17 9.5l5 5M22 9.5l-5 5",
  plus: "M12 5v14M5 12h14",
};

export function Icon({ name, size = 20, ...rest }: { name: IconName; size?: number } & SVGProps<SVGSVGElement>) {
  return (
    <svg
      width={size}
      height={size}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth={2}
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
      {...rest}
    >
      <path d={paths[name]} />
    </svg>
  );
}
