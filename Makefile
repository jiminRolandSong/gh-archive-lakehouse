# 자주 쓰는 명령 (CLAUDE.md §8). Windows PowerShell에는 make가 없으므로 아래 python 명령을 직접 실행해도 된다.
# 예: make bench ENGINE=duckdb LAYOUT=silver_day SCALE=m ARGS=--official

ENGINE ?= duckdb
LAYOUT ?= silver_day
SCALE ?= s
ARGS ?=

.PHONY: fetch bench lint test

# 규모별 고정 테이블의 로컬 사본 받기 (bench/fetch_tables.py, ADR-029)
fetch:
	python bench/fetch_tables.py --layout $(LAYOUT) --scale $(SCALE)

# 벤치마크 실행 (bench/engines/<엔진>_engine.py)
bench:
	python bench/engines/$(ENGINE)_engine.py --layout $(LAYOUT) --scale $(SCALE) $(ARGS)

lint:
	ruff check .
	ruff format --check .
	sqlfluff lint models macros

test:
	pytest
