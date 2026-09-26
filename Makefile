.PHONY: help dev dev-backend dev-frontend test migrate seed demo up down clean

PYTHON ?= python
VENV_PYTHON ?= .venv/bin/python
ifeq ($(OS),Windows_NT)
	VENV_PYTHON = .venv/Scripts/python.exe
endif

help:
	@echo "Context Studio - Model-agnostic persistent context layer"
	@echo ""
	@echo "Usage:"
	@echo "  make dev         Start backend and frontend development servers"
	@echo "  make test        Run all unit and integration tests with coverage"
	@echo "  make migrate     Run Alembic database migrations"
	@echo "  make seed        Seed database with demo user, project and memory"
	@echo "  make demo        Seed demo data and start the full stack"
	@echo "  make up          Start Postgres (pgvector) and Redis in Docker"
	@echo "  make down        Stop Docker services"
	@echo "  make clean       Remove temporary files and caches"

up:
	docker compose up -d

down:
	docker compose down

migrate:
	cd backend && $(VENV_PYTHON) -m alembic upgrade head

seed:
	cd backend && $(VENV_PYTHON) scripts/seed.py

test:
	cd backend && $(VENV_PYTHON) -m pytest -v --cov=app --cov-report=term-missing app/tests

dev-backend:
	cd backend && $(VENV_PYTHON) -m uvicorn app.main:app --reload --host 0.0.0.0 --port 8000

dev-frontend:
	cd frontend && npm run dev

dev:
	@echo "Starting Context Studio services..."
	@docker compose up -d
	@echo "Run backend: make dev-backend"
	@echo "Run frontend: make dev-frontend"

demo: up
	@echo "Running migrations and seeding demo data..."
	@sleep 3
	@$(MAKE) migrate || true
	@$(MAKE) seed
	@echo "Context Studio demo is ready!"
	@$(MAKE) dev

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} +
	find . -type f -name "*.pyc" -delete
	rm -rf .pytest_cache .coverage backend/.pytest_cache frontend/dist
