import type { Instrumentation } from "next";

/** Server errors go to GlitchTip, scrubbed (src/server/errorReport.ts). Node runtime only. */
export const onRequestError: Instrumentation.onRequestError = async (err, request, context) => {
  if (process.env.NEXT_RUNTIME !== "nodejs") return;
  const { reportRequestError } = await import("./server/errorReport");
  await reportRequestError(err, request, context, "patient-web");
};
