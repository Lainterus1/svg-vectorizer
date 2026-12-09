PYTHON ?= .venv/bin/python

.PHONY: specs check

specs:
	"$(PYTHON)" -m unittest discover -s specs -v

check: specs
	"$(PYTHON)" -m unittest discover -s tests -v
