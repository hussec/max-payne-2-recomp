PY ?= .venv/bin/python
GAME ?= $(MP2_GAME_DIR)
HOST = build/mp2host

.PHONY: all host test check census lift clean doctor

all: host

host:
	$(MAKE) -C host

test:
	$(PY) -m unittest discover -s tests -v

check:
	$(PY) -m mp2recomp check --game "$(GAME)"

census:
	$(PY) -m mp2recomp census --game "$(GAME)"

lift:
	$(PY) -m mp2recomp lift --game "$(GAME)" --group all

doctor:
	$(PY) -m mp2recomp doctor --game "$(GAME)"

clean:
	rm -rf build build-lift lift-out census captures
	$(MAKE) -C host clean || true
