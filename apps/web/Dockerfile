# syntax=docker/dockerfile:1.7
# AgentControl dashboard — production image for Cloud Run.
# Build: docker build -t agentcontrol-web \
#          --build-arg NEXT_PUBLIC_AUTH_MODE=firebase \
#          --build-arg NEXT_PUBLIC_FIREBASE_API_KEY=... \
#          --build-arg NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN=... \
#          --build-arg NEXT_PUBLIC_FIREBASE_PROJECT_ID=... .
# Run:   docker run -p 8080:8080 -e API_URL=https://api.example.com agentcontrol-web

ARG NODE_VERSION=24.10.0

FROM node:${NODE_VERSION}-alpine AS deps
WORKDIR /app
COPY package.json package-lock.json ./
RUN npm ci --no-audit --no-fund

FROM node:${NODE_VERSION}-alpine AS build
WORKDIR /app
# NEXT_PUBLIC_* values are inlined into the client bundle at build time.
ARG NEXT_PUBLIC_AUTH_MODE=firebase
ARG NEXT_PUBLIC_FIREBASE_API_KEY=
ARG NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN=
ARG NEXT_PUBLIC_FIREBASE_PROJECT_ID=
ARG NEXT_PUBLIC_FIREBASE_GOOGLE_ENABLED=false
ENV NEXT_PUBLIC_AUTH_MODE=${NEXT_PUBLIC_AUTH_MODE} \
    NEXT_PUBLIC_FIREBASE_API_KEY=${NEXT_PUBLIC_FIREBASE_API_KEY} \
    NEXT_PUBLIC_FIREBASE_GOOGLE_ENABLED=${NEXT_PUBLIC_FIREBASE_GOOGLE_ENABLED} \
    NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN=${NEXT_PUBLIC_FIREBASE_AUTH_DOMAIN} \
    NEXT_PUBLIC_FIREBASE_PROJECT_ID=${NEXT_PUBLIC_FIREBASE_PROJECT_ID} \
    NEXT_TELEMETRY_DISABLED=1
COPY --from=deps /app/node_modules ./node_modules
COPY . .
RUN npm run build

FROM node:${NODE_VERSION}-alpine AS runtime
WORKDIR /app
ENV NODE_ENV=production \
    NEXT_TELEMETRY_DISABLED=1 \
    PORT=8080 \
    HOSTNAME=0.0.0.0
RUN addgroup -S -g 1001 app && adduser -S -u 1001 -G app app
COPY --from=build --chown=app:app /app/.next/standalone ./
COPY --from=build --chown=app:app /app/.next/static ./.next/static
COPY --from=build --chown=app:app /app/public ./public
USER app
EXPOSE 8080
# API_URL (server-side only) must be provided at runtime.
CMD ["node", "server.js"]
