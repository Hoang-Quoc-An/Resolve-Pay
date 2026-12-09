# ---- Stage 1: Build ----
FROM node:22-slim AS builder

WORKDIR /app

COPY package.json package-lock.json ./
RUN npm ci

COPY . .

# NEXT_PUBLIC_* được nhúng vào bundle lúc build, nên địa chỉ backend phải truyền
# vào ở đây chứ không thể đặt lúc chạy container.
ARG NEXT_PUBLIC_API_URL=http://localhost:8000
ARG NEXT_PUBLIC_DEMO_HINTS=false
ARG NEXT_PUBLIC_ENABLE_DEBUG_INVESTIGATE=false
ARG NEXT_PUBLIC_ENABLE_FAULT_INJECTION=false
ENV NEXT_PUBLIC_API_URL=$NEXT_PUBLIC_API_URL \
    NEXT_PUBLIC_DEMO_HINTS=$NEXT_PUBLIC_DEMO_HINTS \
    NEXT_PUBLIC_ENABLE_DEBUG_INVESTIGATE=$NEXT_PUBLIC_ENABLE_DEBUG_INVESTIGATE \
    NEXT_PUBLIC_ENABLE_FAULT_INJECTION=$NEXT_PUBLIC_ENABLE_FAULT_INJECTION

RUN npm run build

# ---- Stage 2: Runtime ----
FROM node:22-slim

WORKDIR /app

ENV NODE_ENV=production \
    PORT=3000

RUN useradd -m appuser

COPY --from=builder --chown=appuser:appuser /app/dist ./dist
COPY --from=builder --chown=appuser:appuser /app/node_modules ./node_modules
COPY --from=builder --chown=appuser:appuser /app/package.json ./package.json

USER appuser

EXPOSE 3000

HEALTHCHECK --interval=30s --timeout=5s --start-period=20s --retries=3 \
    CMD node -e "fetch('http://127.0.0.1:3000/').then(r=>process.exit(r.ok?0:1)).catch(()=>process.exit(1))"

CMD ["npx", "vinext", "start", "--port", "3000"]
