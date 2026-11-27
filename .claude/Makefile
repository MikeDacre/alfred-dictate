# Alfred Dictate — see CLAUDE.md. Kit-owned; lives at .claude/Makefile and is
# run as `make -f .claude/Makefile <target>` (there is no root Makefile — every
# target wraps a script you can also call directly). Language targets are guarded so
# `make test` on a non-python project says what to do instead of failing.
SHELL      := /bin/bash
KS         := $(dir $(lastword $(MAKEFILE_LIST)))scripts
SLUG       := alfred-dictate
TOOL       := alfred-dictate
LANG_      := python
VERSION    := $(shell cat VERSION 2>/dev/null || echo 0.0.0)
PREFIX     ?= $(HOME)/.local
VENV       := .venv
RUN        := uv run
# project-owned tools (project.json paths.tools): bin/ in a shell tool,
# CLAUDE/bin in a non-code project, where root bin/ is the user's own
TOOLS      := $(or $(shell bash $(KS)/cfg.sh paths.tools "" 2>/dev/null),bin)

.DEFAULT_GOAL := help
.PHONY: help init env deps hooks test lint fmt build dist docs man install uninstall secrets alfred check toolchain ctx todo todo-due sync clean distclean release-patch release-minor release-major

help: ## Show this help
	@grep -hE '^[a-zA-Z_-]+:.*?## ' $(MAKEFILE_LIST) | awk -F':.*?## ' '{printf "  \033[1m%-16s\033[0m %s\n",$$1,$$2}'

init: env deps hooks ## Full setup from a fresh clone
	@git submodule update --init --recursive
	@echo "ready: $(SLUG) v$(VERSION) ($(LANG_))"

ifeq ($(LANG_),python)
env: ## Create the virtual environment
	@command -v uv >/dev/null || { echo "install uv: brew install uv"; exit 1; }
	@uv venv $(VENV)
deps: ## Install dependencies
	@uv sync
test: ## Run tests
	@$(RUN) pytest -q
# The '.' below is safe only because pyproject.toml's [tool.ruff] include /
# extend-include names this project's source roots. Do not widen it there
# without meaning to: 'fmt' rewrites in place, and an unbounded ruff reaches
# every file under the repo root, including anything this project does not own.
lint: ## Lint and type-check
	@$(RUN) ruff check . && $(RUN) ruff format --check .
fmt: ## Auto-format
	@$(RUN) ruff format . && $(RUN) ruff check --fix .
build: ## Build the project
	@$(RUN) python -m build
install: build ## Install the tool (+ man page when build.man is set) under $(PREFIX)
	@uv tool install --force .
	@[ -z "$$(bash $(KS)/cfg.sh build.man 2>/dev/null)" ] || { $(MAKE) -f $(lastword $(MAKEFILE_LIST)) --no-print-directory man \
	  && mkdir -p $(PREFIX)/share/man/man1 && cp man/$(TOOL).1 $(PREFIX)/share/man/man1/; }
uninstall: ## Remove installed tool and man page
	@uv tool uninstall $(SLUG) || true
	@rm -f $(PREFIX)/share/man/man1/$(TOOL).1
else ifeq ($(LANG_),node)
env: ## (node) nothing to create
	@true
deps: ## Install dependencies
	@npm install
test: ## Run tests
	@npm test
lint: ## Lint
	@npm run lint --if-present
fmt: ## Format
	@npm run fmt --if-present
build: ## Build
	@npm run build --if-present
install uninstall: ## Not defined for node projects
	@echo "define $@ for this project in the Makefile"
else ifeq ($(LANG_),shell)
env deps: ## Nothing to create for shell projects
	@true
test: ## Run every tests/*.sh (each must exit 0)
	@ls tests/*.sh >/dev/null 2>&1 || { echo "no tests/*.sh yet — add one (CLAUDE.md §6)"; exit 1; }
	@for t in tests/*.sh; do echo "== $$t"; bash "$$t" || exit 1; done
lint: ## bash -n on kit scripts + $(TOOLS), shellcheck when installed, py_compile
	@rc=0; for f in $(KS)/*.sh $(TOOLS)/*.sh $(TOOLS)/$(TOOL); do [ -f "$$f" ] || continue; bash -n "$$f" || rc=1; done; exit $$rc
	@if command -v shellcheck >/dev/null; then \
	  files="$(KS)/*.sh"; \
	  for f in $(TOOLS)/*.sh $(TOOLS)/$(TOOL); do [ -f "$$f" ] && files="$$files $$f"; done; \
	  shellcheck -S error $$files; \
	else echo "shellcheck not installed (brew install shellcheck) — syntax only"; fi
	@rc=0; for f in $(KS)/*.py $(TOOLS)/*.py; do [ -f "$$f" ] || continue; python3 -m py_compile "$$f" || rc=1; done; rm -rf $(KS)/__pycache__ $(TOOLS)/__pycache__; exit $$rc
fmt build install uninstall: ## Not defined for shell projects
	@echo "define $@ for this project in the Makefile"
else
env deps: ## No environment for $(LANG_) projects
	@true
test: ## Define the test target for this project
	@echo "no test target defined for LANG=$(LANG_) — add one to the Makefile (CLAUDE.md §6)"; exit 1
lint fmt build install uninstall: ## Not defined for $(LANG_) projects
	@echo "define $@ for this project in the Makefile"
endif

dist: ## Build release artifacts into dist/ (code projects; build.dist empty = none)
	@if [ -z "$$(bash $(KS)/cfg.sh build.dist 2>/dev/null)" ]; then echo "no dist for this project (build.dist is empty)"; \
	 else $(MAKE) -f $(lastword $(MAKEFILE_LIST)) --no-print-directory build && { ls -1 dist/ 2>/dev/null || true; }; fi

docs: ## Regenerate all generated documentation (man page only when project.json build.man is set)
	@[ -z "$$(bash $(KS)/cfg.sh build.man 2>/dev/null)" ] || $(MAKE) -f $(lastword $(MAKEFILE_LIST)) --no-print-directory man
	@python3 $(KS)/changelog.py lint

# Always rebuilt (-B): make's mtime test disagreed with check.sh's git-based
# stale() in a fresh worktree, where checkout order sets the mtimes (TODO #93).
man: ## Regenerate the man page from README.md (only when build.man is set)
	@if [ -z "$$(bash $(KS)/cfg.sh build.man 2>/dev/null)" ]; then echo "no man page for this project (build.man is empty)"; \
	 else $(MAKE) -B -f $(lastword $(MAKEFILE_LIST)) --no-print-directory man/$(TOOL).1; fi

man/$(TOOL).1: README.md
	@mkdir -p man
	@command -v pandoc >/dev/null \
	  && pandoc -s -f markdown -t man README.md -o man/$(TOOL).1 \
	  || echo "pandoc not found (brew install pandoc) — man page not regenerated"

hooks: ## Install git hooks
	@mkdir -p .git/hooks
	@printf '#!/bin/sh\nexec bash "$$(git rev-parse --show-toplevel)/$(KS)/hooks/pre-commit"\n' > .git/hooks/pre-commit
	@chmod +x .git/hooks/pre-commit

secrets: ## Create project.yaml from project.yaml.example (1Password refs resolve at read time)
	@bash $(KS)/secrets-init.sh

alfred: ## Build an Alfred workflow from CLAUDE/alfred.json
	@python3 $(KS)/mkalfred.py CLAUDE/alfred.json dist/$(SLUG).alfredworkflow

check: ## Repo health check (placeholders, syntax, changelog, secrets, symlinks, generated docs)
	@bash $(KS)/check.sh

toolchain: ## Toolchain preflight (kit-owned name; a project's own `doctor` target is free)
	@bash $(KS)/doctor.sh

ctx: ## Print the session context digest
	@bash $(KS)/session.sh ctx

todo: ## Show open tasks from TODO.txt
	@python3 $(KS)/todo.py list

todo-due: ## Tasks due within 7 days or overdue
	@python3 $(KS)/todo.py due

sync: ## Push/pull per project.json sync mode
	@bash $(KS)/sync.sh auto

release-patch: ## Cut a patch release
	@bash $(KS)/release.sh patch
release-minor: ## Cut a minor release (+ GitHub release)
	@bash $(KS)/release.sh minor
release-major: ## Cut a major release (+ GitHub release)
	@bash $(KS)/release.sh major

clean: ## Remove build artifacts
	@rm -rf build dist *.egg-info .pytest_cache .ruff_cache .mypy_cache
	@find . -name __pycache__ -prune -exec rm -rf {} +

distclean: clean ## Also remove the virtual environment
	@rm -rf $(VENV)
