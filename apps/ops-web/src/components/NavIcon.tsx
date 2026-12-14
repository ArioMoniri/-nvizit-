/** Sidebar glyphs for the console sections: 20 px, 1.75 px stroke, currentColor. Decorative only. */
const PATHS: Record<string, string[]> = {
  izleme: ["M3 12h4l2.5-6 5 12 2.5-6H21"],
  kapasite: ["M4.5 17a8 8 0 1 1 15 0", "M12 13l3.5-4", "M12 13h.01"],
  "hasta-yuku": ["M9 11a3.5 3.5 0 1 0 0-7 3.5 3.5 0 0 0 0 7Z", "M2.5 20c.6-3.4 3.2-5.5 6.5-5.5s5.9 2.1 6.5 5.5", "M16 4.3a3.5 3.5 0 0 1 0 6.4", "M18 14.8c1.9.7 3.2 2.5 3.5 5.2"],
  guvenlik: ["M12 3l7.5 3v5.5c0 4.6-3.2 8.2-7.5 9.5-4.3-1.3-7.5-4.9-7.5-9.5V6L12 3Z", "M9 12l2 2 4-4"],
  hatalar: ["M12 4.5L21 19.5H3L12 4.5Z", "M12 10v4.5", "M12 17h.01"],
  medlog: ["M7 3.5h7l4 4V20a.5.5 0 0 1-.5.5h-10A.5.5 0 0 1 7 20V3.5Z", "M14 3.5V8h4", "M10 12.5h5", "M10 16h5"],
  icerik: ["M12 3l8.5 4.5L12 12 3.5 7.5 12 3Z", "M3.5 12L12 16.5 20.5 12", "M3.5 16.5L12 21l8.5-4.5"],
  ses: ["M12 3.5a2.75 2.75 0 0 0-2.75 2.75v5.5a2.75 2.75 0 0 0 5.5 0v-5.5A2.75 2.75 0 0 0 12 3.5Z", "M6 11a6 6 0 0 0 12 0", "M12 17v3.5"],
  modeller: ["M7.5 6h9A1.5 1.5 0 0 1 18 7.5v9a1.5 1.5 0 0 1-1.5 1.5h-9A1.5 1.5 0 0 1 6 16.5v-9A1.5 1.5 0 0 1 7.5 6Z", "M9.5 9.5h5v5h-5z", "M9.5 3v3M14.5 3v3M9.5 18v3M14.5 18v3M3 9.5h3M3 14.5h3M18 9.5h3M18 14.5h3"],
  "api-ayarlari": ["M12 15a3 3 0 1 0 0-6 3 3 0 0 0 0 6Z", "M19.4 15a1.7 1.7 0 0 0 .3 1.8l.1.1a2 2 0 1 1-2.8 2.8l-.1-.1a1.7 1.7 0 0 0-1.8-.3 1.7 1.7 0 0 0-1 1.5V21a2 2 0 1 1-4 0v-.1a1.7 1.7 0 0 0-1.1-1.5 1.7 1.7 0 0 0-1.8.3l-.1.1a2 2 0 1 1-2.8-2.8l.1-.1a1.7 1.7 0 0 0 .3-1.8 1.7 1.7 0 0 0-1.5-1H3a2 2 0 1 1 0-4h.1a1.7 1.7 0 0 0 1.5-1.1 1.7 1.7 0 0 0-.3-1.8l-.1-.1a2 2 0 1 1 2.8-2.8l.1.1a1.7 1.7 0 0 0 1.8.3H9a1.7 1.7 0 0 0 1-1.5V3a2 2 0 1 1 4 0v.1a1.7 1.7 0 0 0 1 1.5 1.7 1.7 0 0 0 1.8-.3l.1-.1a2 2 0 1 1 2.8 2.8l-.1.1a1.7 1.7 0 0 0-.3 1.8V9a1.7 1.7 0 0 0 1.5 1H21a2 2 0 1 1 0 4h-.1a1.7 1.7 0 0 0-1.5 1Z"],
  arastirma: ["M9.5 3.5v6L4.8 18a1.7 1.7 0 0 0 1.5 2.5h11.4a1.7 1.7 0 0 0 1.5-2.5L14.5 9.5v-6", "M8 3.5h8", "M7.5 14.5h9"],
  erisim: ["M8 20a4.5 4.5 0 1 0 0-9 4.5 4.5 0 0 0 0 9Z", "M11.2 12.3L20 3.5", "M16.5 7l2.5 2.5", "M14 9.5l2 2"],
};

export function NavIcon({ id, size = 20 }: { id: string; size?: number }) {
  const paths = PATHS[id] ?? PATHS.izleme!;
  return (
    <svg width={size} height={size} viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth={1.75} strokeLinecap="round" strokeLinejoin="round" aria-hidden="true" focusable="false">
      {paths.map((d) => (
        <path key={d} d={d} />
      ))}
    </svg>
  );
}
