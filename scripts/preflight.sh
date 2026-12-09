#!/usr/bin/env bash
# Kiểm tra môi trường trước khi chạy stack local và sửa những thứ sửa được.
# Gọi tự động bởi `make demo`; chạy riêng bằng `make preflight`.
set -euo pipefail

cd "$(dirname "$0")/.."

fail=0
note() { printf '  \033[32m✓\033[0m %s\n' "$1"; }
warn() { printf '  \033[33m!\033[0m %s\n' "$1"; }
bad()  { printf '  \033[31m✗\033[0m %s\n' "$1"; fail=1; }

echo "Kiểm tra môi trường chạy local"

# --- Python ---
if [ -x .venv/bin/python ]; then
  version=$(.venv/bin/python -c 'import sys; print("%d.%d" % sys.version_info[:2])')
  case "$version" in
    3.1[1-9]|3.[2-9]*) note "Python $version trong .venv" ;;
    *) bad "Cần Python 3.11 trở lên, .venv đang dùng $version" ;;
  esac
else
  bad "Chưa có virtualenv. Chạy: python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt"
fi

if [ -x .venv/bin/python ] && ! .venv/bin/python -c 'import fastapi, langgraph, sqlalchemy' 2>/dev/null; then
  bad "Thiếu dependency backend. Chạy: .venv/bin/pip install -r requirements-dev.txt"
elif [ -x .venv/bin/python ]; then
  note "Dependency backend đã cài"
fi

# --- Node ---
if command -v node >/dev/null 2>&1; then
  major=$(node -v | sed 's/^v\([0-9]*\).*/\1/')
  if [ "$major" -ge 22 ]; then
    note "Node $(node -v)"
  else
    bad "Cần Node 22 trở lên, đang dùng $(node -v)"
  fi
else
  bad "Chưa cài Node. Xem https://nodejs.org"
fi

if [ -d frontend/node_modules ]; then
  note "Dependency frontend đã cài"
else
  warn "Chưa cài dependency frontend, đang chạy npm ci…"
  (cd frontend && npm ci --no-audit --no-fund) && note "Đã cài dependency frontend"
fi

# --- Cấu hình ---
if [ -f .env ]; then
  note "Đã có .env"
else
  warn "Chưa có .env, đang sao chép từ .env.example…"
  cp .env.example .env
  note "Đã tạo .env — mở file để điền khóa LLM nếu cần chạy điều tra bằng LLM thật"
fi

if [ ! -f frontend/.env.local ]; then
  warn "Chưa có frontend/.env.local, đang tạo cấu hình local mặc định…"
  printf 'NEXT_PUBLIC_API_URL=http://localhost:8000\nNEXT_PUBLIC_DEMO_HINTS=true\n' > frontend/.env.local
  note "Đã tạo frontend/.env.local"
fi

# --- Cổng ---
for port in 8000 3000; do
  if lsof -nP -iTCP:"$port" -sTCP:LISTEN >/dev/null 2>&1; then
    warn "Cổng $port đang bị chiếm — dừng tiến trình cũ trước khi chạy make demo"
  else
    note "Cổng $port còn trống"
  fi
done

mkdir -p data

if [ "$fail" -ne 0 ]; then
  echo
  echo "Còn lỗi cần xử lý trước khi chạy stack." >&2
  exit 1
fi

echo
echo "Môi trường sẵn sàng."
