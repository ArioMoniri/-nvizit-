import { useId } from "react";

/**
 * The Önvizit mark: a soft squircle (indigo to teal) holding a speech bubble with a check, "you tell,
 * we write it down". One static mark for the header and the assistant's name row, so the only living
 * orb on screen is the voice state while it speaks or listens. Decorative: always aria-hidden.
 */
export function BrandMark({ size = 36, className }: { size?: number; className?: string }) {
  const id = useId().replace(/:/g, "");
  return (
    <svg className={className} width={size} height={size} viewBox="0 0 40 40" aria-hidden="true" focusable="false">
      <defs>
        <linearGradient id={`${id}-g`} x1="4" y1="2" x2="36" y2="38" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="var(--c-indigo, #4f46e5)" />
          <stop offset="0.6" stopColor="var(--accent, #2563eb)" />
          <stop offset="1" stopColor="var(--c-teal, #0d9488)" />
        </linearGradient>
        <linearGradient id={`${id}-s`} x1="20" y1="0" x2="20" y2="22" gradientUnits="userSpaceOnUse">
          <stop offset="0" stopColor="#fff" stopOpacity="0.32" />
          <stop offset="1" stopColor="#fff" stopOpacity="0" />
        </linearGradient>
      </defs>
      <path d="M20 1.5c10.6 0 18.5 2.9 18.5 18.5S30.6 38.5 20 38.5 1.5 35.6 1.5 20 9.4 1.5 20 1.5Z" fill={`url(#${id}-g)`} />
      <path d="M20 1.5c10.6 0 18.5 2.9 18.5 18.5H1.5C1.5 4.4 9.4 1.5 20 1.5Z" fill={`url(#${id}-s)`} />
      <path
        d="M12.5 11.5h15a3.5 3.5 0 0 1 3.5 3.5v8a3.5 3.5 0 0 1-3.5 3.5h-7.3l-4.6 3.9c-.5.4-1.1 0-1.1-.6v-3.3h-2a3.5 3.5 0 0 1-3.5-3.5v-8a3.5 3.5 0 0 1 3.5-3.5Z"
        fill="#fff"
      />
      <path d="m15.6 19.2 2.9 2.8 5.9-5.9" fill="none" stroke={`url(#${id}-g)`} strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
