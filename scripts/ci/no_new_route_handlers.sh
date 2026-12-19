#!/usr/bin/env bash
# The pod serves both frontends as static files (scripts/bundle/build_static.sh), with no Node server.
# A route handler cannot run there, so none may be added: the browser calls a same-origin path and the
# gateway answers it. The handlers of the cloud (server) build are listed in route_handlers.allow, which
# may only shrink.
#
# The static build takes only `.tsx` files as routes. That is what keeps `route.ts`, `proxy.ts` and
# `instrumentation.ts` out of it, so a server file must never be `.tsx` and a page must never be `.ts`.
set -euo pipefail
cd "$(git rev-parse --show-toplevel)"

allow_file="scripts/ci/route_handlers.allow"
fail=0
mapfile -t files < <(git ls-files -co --exclude-standard -- 'apps/*/src/**' | LC_ALL=C sort)

for f in "${files[@]}"; do
  base="${f##*/}"
  case "$base" in
    route.ts | route.js | route.mjs)
      if ! grep -qxF "$f" "$allow_file"; then
        echo "$f: new route handler. The static build has no server; call a same-origin path that the gateway answers."
        fail=1
      fi
      ;;
    route.tsx | route.jsx | proxy.tsx | proxy.jsx | middleware.tsx | middleware.jsx | instrumentation.tsx | instrumentation.jsx)
      echo "$f: server files must be .ts so that the static build leaves them out."
      fail=1
      ;;
    page.ts | page.js | layout.ts | layout.js | not-found.ts | not-found.js | error.ts | error.js | loading.ts | loading.js | template.ts | template.js | default.ts | default.js)
      echo "$f: pages and layouts must be .tsx, or the static build drops them."
      fail=1
      ;;
  esac
done

while IFS= read -r listed; do
  [[ -z "$listed" || -e "$listed" ]] && continue
  echo "$allow_file: $listed no longer exists; remove the line."
  fail=1
done < "$allow_file"

exit "$fail"
