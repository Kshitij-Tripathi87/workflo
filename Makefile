PYTHON ?= python3
PNPM ?= pnpm
GO ?= go
FOUNDATION_ENV ?= $(abspath ../.toolchains/foundation-$(notdir $(CURDIR)))
FOUNDATION_ARGS = --venv "$(FOUNDATION_ENV)" --pnpm "$(PNPM)" --go "$(GO)" $(if $(REPORT_DIR),--output "$(REPORT_DIR)",) $(if $(FRESH),--fresh,)

.PHONY: bootstrap check test baseline dirs python-install python-test test-ts test-go test-rls

bootstrap:
	$(PYTHON) scripts/ci/foundation/setup.py --venv "$(FOUNDATION_ENV)"
	$(PNPM) install --frozen-lockfile --ignore-scripts

dirs:
	mkdir -p var/transparency

check:
	$(PYTHON) scripts/ci/foundation/run.py check $(FOUNDATION_ARGS)

test: check

# The foundation kit contains fourteen local projects and hashed external wheels.
# Adjacent product/training environments remain outside this setup scope.
python-install:
	$(PYTHON) scripts/ci/foundation/setup.py --venv "$(FOUNDATION_ENV)"

python-test:
	$(PYTHON) scripts/ci/foundation/run.py python $(FOUNDATION_ARGS)

baseline:
	$(PYTHON) scripts/ci/foundation/run.py baseline $(FOUNDATION_ARGS)

test-ts:
	$(PYTHON) scripts/ci/foundation/run.py ts $(FOUNDATION_ARGS)

test-go:
	$(PYTHON) scripts/ci/foundation/run.py go $(FOUNDATION_ARGS)

test-rls:
	$(PYTHON) scripts/ci/foundation/run.py rls $(FOUNDATION_ARGS)
