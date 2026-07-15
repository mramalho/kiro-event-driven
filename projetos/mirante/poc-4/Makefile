# =============================================================================
# Makefile — ECS Reference App
#
# Provides ergonomic shortcuts for common development tasks.
# All Docker operations delegate to docker compose / docker CLI.
#
# Usage:
#   make help          — list all available targets
#   make up            — build and start the full local environment
#   make down          — stop and remove containers
#   make logs          — tail logs from all services
#
# Requirements:
#   - Docker >= 24
#   - Docker Compose plugin (docker compose, not docker-compose)
#   - Python >= 3.13  (for local lint / security targets)
#   - GNU Make >= 3.81
# =============================================================================

# ---------------------------------------------------------------------------
# Variables
# ---------------------------------------------------------------------------

# Image tag: use git short SHA when inside a repository, otherwise "local".
GIT_SHA        := $(shell git rev-parse --short HEAD 2>/dev/null || echo local)
IMAGE_TAG      ?= $(GIT_SHA)
BUILD_DATE     := $(shell date -u +%Y-%m-%dT%H:%M:%SZ)

# Docker Compose project name — keeps containers isolated per project.
COMPOSE_PROJECT_NAME ?= ecs-ref
export COMPOSE_PROJECT_NAME

# Docker image names (local build tags).
IMAGE_BACKEND  := ecs-ref-backend
IMAGE_FRONTEND := ecs-ref-frontend

# Python interpreter — prefer python3 if python is absent.
PYTHON         := $(shell command -v python3 2>/dev/null || echo python)

# Colour codes for pretty output (disabled when NO_COLOR is set).
NO_COLOR       ?=
ifdef NO_COLOR
  BOLD  :=
  RESET :=
  GREEN :=
  YELLOW:=
  CYAN  :=
else
  BOLD   := \033[1m
  RESET  := \033[0m
  GREEN  := \033[0;32m
  YELLOW := \033[0;33m
  CYAN   := \033[0;36m
endif

# Helper macro: print a section header.
define header
	@printf "\n$(BOLD)$(CYAN)>>> $(1)$(RESET)\n\n"
endef

# ---------------------------------------------------------------------------
# Default target
# ---------------------------------------------------------------------------

.DEFAULT_GOAL := help

# Declare all targets that do not correspond to files.
.PHONY: help \
        up up-detached down restart \
        logs logs-backend logs-frontend logs-localstack \
        build build-backend build-frontend \
        ps status \
        lint format security \
        clean clean-volumes clean-images clean-all \
        env-setup \
        localstack-health \
        backend-shell frontend-shell \
        api-health api-info

# ---------------------------------------------------------------------------
# help — auto-generated from ## comments
# ---------------------------------------------------------------------------

help: ## Show this help message
	@printf "\n$(BOLD)ECS Reference App — available targets$(RESET)\n\n"
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
		| awk 'BEGIN {FS = ":.*?## "}; {printf "  $(GREEN)%-22s$(RESET) %s\n", $$1, $$2}'
	@printf "\n"

# ---------------------------------------------------------------------------
# Environment
# ---------------------------------------------------------------------------

env-setup: ## Copy .env.example to .env (skips if .env already exists)
	$(call header,Environment setup)
	@if [ -f .env ]; then \
		printf "$(YELLOW).env already exists — skipping.$(RESET)\n"; \
	else \
		cp .env.example .env; \
		printf "$(GREEN).env created from .env.example$(RESET)\n"; \
		printf "$(YELLOW)Edit .env and set your values before running 'make up'.$(RESET)\n"; \
	fi

# ---------------------------------------------------------------------------
# Docker Compose — lifecycle
# ---------------------------------------------------------------------------

up: env-setup ## Build images and start all services (foreground)
	$(call header,Starting all services)
	IMAGE_TAG=$(IMAGE_TAG) BUILD_DATE=$(BUILD_DATE) \
	docker compose up --build

up-detached: env-setup ## Build images and start all services (background)
	$(call header,Starting all services in detached mode)
	IMAGE_TAG=$(IMAGE_TAG) BUILD_DATE=$(BUILD_DATE) \
	docker compose up --build --detach
	@printf "\n$(GREEN)Services started.$(RESET)\n"
	@printf "  Frontend  → http://localhost:8080\n"
	@printf "  Backend   → http://localhost:8000/docs\n"
	@printf "  LocalStack→ http://localhost:4566\n\n"

down: ## Stop and remove containers (preserves volumes)
	$(call header,Stopping services)
	docker compose down

restart: ## Restart all services
	$(call header,Restarting services)
	docker compose restart

ps: ## Show running containers and their status
	docker compose ps

status: ps ## Alias for ps

# ---------------------------------------------------------------------------
# Logs
# ---------------------------------------------------------------------------

logs: ## Tail logs from all services
	docker compose logs --follow --tail=100

logs-backend: ## Tail logs from the backend service
	docker compose logs --follow --tail=100 backend

logs-frontend: ## Tail logs from the frontend service
	docker compose logs --follow --tail=100 frontend

logs-localstack: ## Tail logs from the LocalStack service
	docker compose logs --follow --tail=100 localstack

# ---------------------------------------------------------------------------
# Docker — individual builds
# ---------------------------------------------------------------------------

build: build-backend build-frontend ## Build both Docker images

build-backend: ## Build the backend Docker image
	$(call header,Building backend image)
	docker build \
		--build-arg IMAGE_TAG=$(IMAGE_TAG) \
		--build-arg BUILD_DATE=$(BUILD_DATE) \
		--build-arg VCS_REF=$(GIT_SHA) \
		--tag $(IMAGE_BACKEND):$(IMAGE_TAG) \
		--tag $(IMAGE_BACKEND):latest \
		./backend
	@printf "$(GREEN)Built: $(IMAGE_BACKEND):$(IMAGE_TAG)$(RESET)\n"

build-frontend: ## Build the frontend Docker image
	$(call header,Building frontend image)
	docker build \
		--build-arg IMAGE_TAG=$(IMAGE_TAG) \
		--build-arg BUILD_DATE=$(BUILD_DATE) \
		--build-arg VCS_REF=$(GIT_SHA) \
		--tag $(IMAGE_FRONTEND):$(IMAGE_TAG) \
		--tag $(IMAGE_FRONTEND):latest \
		./frontend
	@printf "$(GREEN)Built: $(IMAGE_FRONTEND):$(IMAGE_TAG)$(RESET)\n"

# ---------------------------------------------------------------------------
# Code quality — runs locally (outside Docker)
# ---------------------------------------------------------------------------

lint: ## Run ruff linter on backend source
	$(call header,Lint — ruff check)
	cd backend && $(PYTHON) -m ruff check app/

format: ## Auto-format backend source with ruff
	$(call header,Format — ruff format)
	cd backend && $(PYTHON) -m ruff format app/

format-check: ## Check formatting without making changes (CI mode)
	$(call header,Format check — ruff format --check)
	cd backend && $(PYTHON) -m ruff format --check app/

security: ## Run bandit (SAST) and pip-audit (CVEs) on backend
	$(call header,Security — bandit)
	cd backend && $(PYTHON) -m bandit -r app/ \
		--severity-level medium \
		--confidence-level medium
	$(call header,Security — pip-audit)
	cd backend && $(PYTHON) -m pip_audit -r requirements.txt

# ---------------------------------------------------------------------------
# Shell access
# ---------------------------------------------------------------------------

backend-shell: ## Open a shell inside the running backend container
	docker compose exec backend /bin/sh

frontend-shell: ## Open a shell inside the running frontend container
	docker compose exec frontend /bin/sh

# ---------------------------------------------------------------------------
# API smoke tests (requires running services)
# ---------------------------------------------------------------------------

api-health: ## Call GET /api/health and print the response
	$(call header,Smoke test — GET /api/health)
	@curl -sf http://localhost:8000/api/health | python3 -m json.tool \
		|| (printf "$(YELLOW)Is the backend running? Try: make up-detached$(RESET)\n" && exit 1)

api-info: ## Call GET /api/info and print the response
	$(call header,Smoke test — GET /api/info)
	@curl -sf http://localhost:8000/api/info | python3 -m json.tool \
		|| (printf "$(YELLOW)Is the backend running? Try: make up-detached$(RESET)\n" && exit 1)

# ---------------------------------------------------------------------------
# LocalStack
# ---------------------------------------------------------------------------

localstack-health: ## Check LocalStack health endpoint
	$(call header,LocalStack health check)
	@curl -sf http://localhost:4566/_localstack/health | python3 -m json.tool \
		|| printf "$(YELLOW)LocalStack is not running. Try: make up-detached$(RESET)\n"

# ---------------------------------------------------------------------------
# Clean-up
# ---------------------------------------------------------------------------

clean: down ## Stop containers and remove build artefacts
	$(call header,Cleaning build artefacts)
	find . -type d -name __pycache__ -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .ruff_cache  -exec rm -rf {} + 2>/dev/null || true
	find . -type d -name .pytest_cache -exec rm -rf {} + 2>/dev/null || true
	find . -type f -name "*.pyc"       -delete 2>/dev/null || true
	@printf "$(GREEN)Done.$(RESET)\n"

clean-volumes: down ## Stop containers and remove ALL volumes (loses LocalStack state)
	$(call header,Removing volumes)
	docker compose down --volumes
	@printf "$(YELLOW)All volumes removed.$(RESET)\n"

clean-images: ## Remove locally built Docker images
	$(call header,Removing local Docker images)
	docker rmi --force $(IMAGE_BACKEND):$(IMAGE_TAG) $(IMAGE_BACKEND):latest 2>/dev/null || true
	docker rmi --force $(IMAGE_FRONTEND):$(IMAGE_TAG) $(IMAGE_FRONTEND):latest 2>/dev/null || true
	@printf "$(GREEN)Images removed.$(RESET)\n"

clean-all: clean clean-volumes clean-images ## Full clean: containers, volumes, images, artefacts
	$(call header,Full clean complete)
