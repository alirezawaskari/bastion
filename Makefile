.PHONY: up down build migrate test lint typecheck format shell logs

up:
	docker compose up -d

down:
	docker compose down

build:
	docker compose build

migrate:
	docker compose exec web python manage.py migrate

makemigrations:
	docker compose exec web python manage.py makemigrations

test:
	docker compose exec web pytest

lint:
	docker compose exec web ruff check .

format:
	docker compose exec web ruff format .

typecheck:
	docker compose exec web mypy apps config

shell:
	docker compose exec web python manage.py shell

logs:
	docker compose logs -f
