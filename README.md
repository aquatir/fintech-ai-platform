# fintech-ai-platform

Learning monorepo for a fintech AI platform: RAG, evals, regulated AI, and agents.

## Directories

- `corpus/` — source regulatory documents for ingestion and evals.
- `rag-service/` — Java 25 / Spring Boot / Spring AI RAG service (Maven, Flyway).
- `rag-service-python/` — Python 3.13 / FastAPI RAG service (`uv`, psycopg + pgvector, Alembic).
- `.agents/plan/` — saved implementation plans.
- `docker-compose.yml` — shared Postgres + pgvector and Ollama (`nomic-embed-text`).
- `run-rag-service.sh`, `run-rag-service-python.sh` — start the shared infrastructure and one service.

## AI plans

- `ai-plan.md` — 14-week Java / Spring AI plan.
- `ai-plan-python.md` — 14-week Python / FastAPI plan.

## License

MIT — see `LICENSE`.
