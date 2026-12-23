/**
 * The Önvizit mark: a squircle with a speech bubble and a check, as on the patient screen
 * (apps/patient-web/src/stage/icons.tsx `Tick`). Decorative: the brand name is always written next to it.
 */
export function OnvizitMark({ size = 22 }: { size?: number }) {
  return (
    <svg className="ops-mark" width={size} height={size} viewBox="0 0 40 40" aria-hidden="true" focusable="false" data-mark="onvizit">
      <path d="M20 1.5c10.6 0 18.5 2.9 18.5 18.5S30.6 38.5 20 38.5 1.5 35.6 1.5 20 9.4 1.5 20 1.5Z" fill="var(--ops-accent)" />
      <path d="M12.5 11.5h15a3.5 3.5 0 0 1 3.5 3.5v8a3.5 3.5 0 0 1-3.5 3.5h-7.3l-4.6 3.9c-.5.4-1.1 0-1.1-.6v-3.3h-2a3.5 3.5 0 0 1-3.5-3.5v-8a3.5 3.5 0 0 1 3.5-3.5Z" fill="#fff" />
      <path d="m15.6 19.2 2.9 2.8 5.9-5.9" fill="none" stroke="var(--ops-accent)" strokeWidth="2.4" strokeLinecap="round" strokeLinejoin="round" />
    </svg>
  );
}
