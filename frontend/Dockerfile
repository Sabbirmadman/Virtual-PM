# Frontend image — Next.js (App Router) built and served in standalone mode.
FROM node:20-alpine AS builder
WORKDIR /app

# Install deps (uses package-lock if present, else falls back to install).
COPY package.json package-lock.json* ./
RUN npm install

COPY . .
RUN npm run build

# --- runtime ---
FROM node:20-alpine AS runner
WORKDIR /app
ENV NODE_ENV=production
ENV PORT=3000

# Next standalone output bundles only what's needed to run.
COPY --from=builder /app/.next/standalone ./
COPY --from=builder /app/.next/static ./.next/static
COPY --from=builder /app/public ./public

EXPOSE 3000
CMD ["node", "server.js"]
