.PHONY: help install test lint dev dev-backend dev-frontend clean

help:
	@echo "Available commands:"
	@echo "  make install       Install backend and frontend dependencies"
	@echo "  make test          Run pytest suite on backend"
	@echo "  make lint          Run strict mypy type check on services"
	@echo "  make dev-backend   Run FastAPI development server"
	@echo "  make dev-frontend  Run Vite React development server"

install:
	pip install -r backend/requirements.txt
	cd frontend && npm install

test:
	PYTHONPATH=backend pytest -v backend/tests -o cache_dir=.pytest_cache_local

lint:
	python -m mypy --strict --follow-imports=skip backend/app/services/pdf_ingest.py backend/app/services/ollama.py backend/app/services/embeddings.py backend/app/services/rag.py backend/app/services/render_pdf.py

dev-backend:
	uvicorn app.main:app --app-dir backend --reload --port 8000

dev-frontend:
	cd frontend && npm run dev

clean:
	find . -type d -name "__pycache__" -exec rm -rf {} + 2>/dev/null || true
	rm -rf .pytest_cache .pytest_cache_local
