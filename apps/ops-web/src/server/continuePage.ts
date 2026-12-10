/**
 * A tiny page that navigates on. Used after the IdP redirect (so the SameSite=Strict session cookie is sent on
 * the next, same-site request) and for logout (a top-level navigation is not restricted by `form-action`).
 */
export function continuePage(target: string): Response {
  const href = target.replace(/&/g, "&amp;").replace(/"/g, "&quot;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  const html = `<!doctype html><html lang="tr"><head><meta charset="utf-8"><meta name="robots" content="noindex, nofollow"><meta http-equiv="refresh" content="0;url=${href}"><title>Önvizit İzleme merkezi</title></head><body><p><a href="${href}">Devam et</a></p></body></html>`;
  return new Response(html, { status: 200, headers: { "Content-Type": "text/html; charset=utf-8", "Cache-Control": "no-store" } });
}
