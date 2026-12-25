// GATE ONLY: Glisse skips its own <style> injection (blocked by our CSP nonce) when an element with this id exists;
// its stylesheet comes in through our bundled CSS instead (import "glisse/styles.css"), which the CSP allows.
export default function Layout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <span id="glisse-styles" hidden />
      {children}
    </>
  );
}
