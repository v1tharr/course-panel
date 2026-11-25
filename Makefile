.PHONY: dev build test up down logs clean

# Локально без Docker: бэкенд на :8000, фронтенд на :5173
dev:
	@echo "терминал 1: cd backend && uvicorn app.main:app --reload --port 8000"
	@echo "терминал 2: cd frontend && npm run dev"

build: ## собрать образ
	docker compose build

up: ## поднять
	docker compose up -d

down:
	docker compose down

logs:
	docker compose logs -f --tail=100

test:
	cd backend && python -m pytest -q

clean:
	rm -rf frontend/dist backend/__pycache__ backend/app/__pycache__
