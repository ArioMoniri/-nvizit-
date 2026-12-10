# syntax=docker/dockerfile:1.7
# Build context: repository root (infra/compose/apps.yml: context ., dockerfile apps/patient-web/Dockerfile).
FROM node:22-alpine AS base
ENV PNPM_HOME=/pnpm PATH=/pnpm:$PATH NEXT_TELEMETRY_DISABLED=1
RUN corepack enable && corepack prepare pnpm@10.28.0 --activate

FROM base AS deps
WORKDIR /repo
COPY pnpm-workspace.yaml package.json pnpm-lock.yaml* ./
COPY apps/patient-web/package.json apps/patient-web/
COPY packages/ui/package.json packages/ui/
RUN --mount=type=cache,id=pnpm,target=/pnpm/store pnpm install --frozen-lockfile --filter @onvizit/patient-web...

FROM deps AS build
COPY packages/ui packages/ui
COPY apps/patient-web apps/patient-web
RUN pnpm --filter @onvizit/patient-web build

FROM node:22-alpine AS runtime
ENV NODE_ENV=production NEXT_TELEMETRY_DISABLED=1 PORT=3000 HOSTNAME=0.0.0.0
WORKDIR /app
# The standalone server needs only node: drop the package managers (and their vulnerable deps) from the runtime image.
RUN apk upgrade --no-cache \
 && rm -rf /usr/local/lib/node_modules/npm /usr/local/lib/node_modules/corepack \
    /usr/local/bin/npm /usr/local/bin/npx /usr/local/bin/corepack /usr/local/bin/yarn /usr/local/bin/yarnpkg /opt/yarn-* \
 && addgroup -S -g 10001 onvizit && adduser -S -u 10001 -G onvizit onvizit
COPY --from=build --chown=onvizit:onvizit /repo/apps/patient-web/.next/standalone ./
COPY --from=build --chown=onvizit:onvizit /repo/apps/patient-web/.next/static ./apps/patient-web/.next/static
COPY --from=build --chown=onvizit:onvizit /repo/apps/patient-web/public ./apps/patient-web/public
USER 10001:10001
EXPOSE 3000
HEALTHCHECK --interval=10s --timeout=3s --retries=30 CMD node -e "fetch('http://127.0.0.1:3000/healthz').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"
CMD ["node", "apps/patient-web/server.js"]
