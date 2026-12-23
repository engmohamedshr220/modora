# modora Development Guidelines

Auto-generated from all feature plans. Last updated: 2026-12-21

## Active Technologies

- Markdown (GitHub Flavored) and Mermaid diagrams. The model targets Python 3.12, Django and DRF, built in later features.

## Project Structure

```text
apps/<domain>/
  models.py      # persistence & invariants
  services.py    # application use cases & transactions
  selectors.py   # scoped read queries
  policies.py    # domain rules when complex
  api/{views,serializers,urls}.py
  tasks.py       # delegates to services
  tests/
frontend/        # React + TypeScript + Vite + React Query
docs/            # architecture.md, decisions/, development.md, project-status.md
```

## Commands

cd apps/<domain> && pytest

## Code Style

Markdown (GitHub Flavored) and Mermaid diagrams: Follow standard conventions

## Recent Changes

- 001-domain-foundation: Added Markdown (GitHub Flavored) and Mermaid diagrams. The model targets Python 3.12, Django and DRF, built in later features.

<!-- MANUAL ADDITIONS START -->
<!-- MANUAL ADDITIONS END -->
