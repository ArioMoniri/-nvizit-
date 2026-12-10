/** First 8 characters of a UUID-like id (the full id stays in the title and for screen readers). */
export function shortId(id: string): string {
  return id.length > 8 ? id.slice(0, 8) : id;
}

/** A session/run id shown short (`0193a1b2`), with the full id as tooltip and accessible name. */
export function ShortId({ id }: { id: string }) {
  const short = shortId(id);
  if (short === id) return <code>{id}</code>;
  return (
    <code title={id} aria-label={id} className="ops-shortid">
      {short}
    </code>
  );
}
