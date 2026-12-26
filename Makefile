.PHONY: install ingest run test docker db answers

install:
	pip install -r requirements.txt

ingest:
	python -m app.rag.ingest

run:
	uvicorn app.main:app --reload

test:
	pytest -q

# Load the schema and seed data into an existing Postgres (docker compose does this automatically)
db:
	psql "$$DATABASE_URL" -f db/init.sql

docker:
	docker compose up --build

# Regenerate the answer table in the README with the configured model
answers:
	python scripts/test_questions.py
