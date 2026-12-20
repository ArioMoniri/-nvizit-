import { z } from "zod";

// The booth's Content-Security-Policy has no 'unsafe-eval', so zod can never compile its fast path there.
// Saying so before any schema is built stops it from probing `new Function`, which the browser reports as
// a CSP violation. Every module that builds a schema imports `z` from here, so the order of imports
// cannot undo it.
z.config({ jitless: true });

export { z };
