.PHONY: run test docker-up docker-down

run:
	python run.py

test:
	pytest tests/

docker-up:
	docker-compose up -d --build

docker-down:
	docker-compose down
