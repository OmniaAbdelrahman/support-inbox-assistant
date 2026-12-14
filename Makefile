.PHONY: run eval test

run:
	uvicorn app.main:app --host 0.0.0.0 --port 8010

eval:
	python -m eval.run_eval

test:
	python -m pytest -v
