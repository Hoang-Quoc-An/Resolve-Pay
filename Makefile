PYTHON ?= .venv/bin/python
UVICORN ?= .venv/bin/uvicorn
API_BASE_URL ?= http://127.0.0.1:8000

.PHONY: help install preflight run frontend demo seed test test-cov smoke lint format typecheck check \
        demo-data frontend-test frontend-check up down logs clean docs-workflow docs-policy corpus corpus-nlu fixture-conversations

help: ## Liệt kê các lệnh có sẵn
	@grep -hE '^[a-z][a-zA-Z0-9_-]*:.*?## ' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-16s\033[0m %s\n", $$1, $$2}'

# ---------------------------------------------------------------- thiết lập

install: ## Cài toàn bộ dependency backend và frontend
	python3 -m venv .venv
	.venv/bin/pip install --upgrade pip
	.venv/bin/pip install -r requirements-dev.txt
	cd frontend && npm ci

preflight: ## Kiểm tra môi trường trước khi chạy
	@bash scripts/preflight.sh

# ---------------------------------------------------------------- chạy local

run: ## Chạy riêng backend FastAPI
	$(UVICORN) src.main:app --reload --host 0.0.0.0 --port 8000

frontend: ## Chạy riêng giao diện
	cd frontend && npm run dev

demo: preflight seed ## Chạy cả backend và frontend cho bản demo local
	@echo "Khách hàng: http://localhost:3000   ·   Nhân viên: http://localhost:3000/nhan-vien"
	$(MAKE) -j2 run frontend

seed: ## Nạp dữ liệu mẫu vào database đang cấu hình
	$(PYTHON) -m src.services.db --seed

docs-workflow: ## Sinh bản in workflow ACTIVE trong data/workflow_versions
	$(PYTHON) scripts/generate_docs_workflow.py

docs-policy: ## Sinh ánh xạ clause_code → văn bản nguồn, kiểm câu chữ khớp registry
	$(PYTHON) scripts/gen_policy_docs_index.py

fixture-conversations: ## Dựng lại fixture đoạn hội thoại cho R2/R3
	$(PYTHON) scripts/build_conversation_fixture.py

corpus-nlu: ## Dựng lại corpus đánh giá NLU (nhãn gán tay)
	$(PYTHON) scripts/build_nlu_corpus.py

corpus: ## Dựng lại corpus replay của engine
	$(PYTHON) scripts/build_corpus.py

demo-data: ## Dựng dữ liệu demo qua API thật (backend phải đang chạy)
	$(PYTHON) scripts/seed_demo.py --base-url $(API_BASE_URL)

# ---------------------------------------------------------------- container

up: ## Chạy toàn bộ sản phẩm bằng Docker Compose
	docker compose up --build -d
	@echo "Khách hàng: http://localhost:3000   ·   Nhân viên: http://localhost:3000/nhan-vien"

down: ## Dừng stack Docker Compose
	docker compose down

logs: ## Xem log của stack
	docker compose logs -f

# ---------------------------------------------------------------- kiểm thử

test: ## Chạy toàn bộ test backend
	$(PYTHON) -m pytest tests/ -v

test-cov: ## Chạy test kèm báo cáo độ phủ
	$(PYTHON) -m pytest tests/ --cov=src --cov-report=term-missing --cov-fail-under=80

smoke: ## Kiểm tra toàn tuyến trên một API đang chạy
	$(PYTHON) scripts/e2e_smoke.py --base-url $(API_BASE_URL)

lint: ## Kiểm tra lint backend
	$(PYTHON) -m ruff check src/ tests/ scripts/e2e_smoke.py

format: ## Kiểm tra định dạng backend
	$(PYTHON) -m ruff format --check src/ tests/

typecheck: ## Kiểm tra kiểu backend
	$(PYTHON) -m mypy src/

frontend-test: ## Chạy test frontend
	cd frontend && npm run test

frontend-check: ## Lint, kiểm kiểu, test và build frontend
	cd frontend && npm run lint && npm run typecheck && npm run test && npm run build

check: lint format typecheck test-cov ## Cổng chất lượng backend giống CI

clean: ## Dọn cache và file tạm
	find . -type d -name __pycache__ -exec rm -rf {} +
	find . -type d -name .pytest_cache -exec rm -rf {} +
	find . -type d -name .ruff_cache -exec rm -rf {} +
	rm -rf .coverage coverage.xml htmlcov
