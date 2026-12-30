# AGENTS.md — rag-service

## Stack

- Java 25, Maven (wrapper-less; use system `mvn`)
- Spring Boot 4.2.x, Spring AI 2.1.x (`spring-ai-starter-vector-store-pgvector` for the Vector Store API, `spring-ai-starter-model-ollama` for embeddings)
- Embeddings: Ollama (`nomic-embed-text`, 768 dimensions) running natively on the host at `http://localhost:11434` by default (override URL with `OLLAMA_BASE_URL`, host port with `OLLAMA_PORT`)
- PostgreSQL with `pgvector` extension; full schema owned by Flyway (`src/main/resources/db/migration/`): `V1` enables `vector`, `V2` creates `vector_store` and HNSW index `spring_ai_vector_index`. `PgVectorStore` uses `initialize-schema: false` and `schema-validation: true`.
- Testing: JUnit 6, Mockito, AssertJ (via `spring-boot-starter-test`), Testcontainers PostgreSQL (`pgvector/pgvector:pg19`)
- Local Postgres: `../docker-compose.yml` (db `rag`, user `rag`, password `rag`, host port `5433` by default, override with `RAG_POSTGRES_PORT`)
- Local Ollama: runs natively on the host (not in Docker) at `http://localhost:11434`; pull the required model with `ollama pull nomic-embed-text` or `../pull-ollama-models.sh`
- Run locally: `../run-rag-service.sh` (starts compose services, waits for Postgres/Ollama health and the model pull job, runs `mvn spring-boot:run`)

## Testing rules

- **After any code change, run the unit tests:**
  ```bash
  mvn test
  ```
  This runs only unit tests (`*Test` classes). Integration tests (`*IntegrationTest`) are excluded by `maven-surefire-plugin` and must not require Docker.
- **When a big piece of work is done, also run all integration tests:**
  ```bash
  mvn verify
  ```
  This runs unit tests first, then all `*IntegrationTest` classes via `maven-failsafe-plugin`. Docker must be running so Testcontainers can start `pgvector/pgvector:pg19`.
  A "big piece of work" means a completed feature, refactor, dependency change, or configuration/migration change.
- Do not report work as done if the required test run has not passed.

## Integration test conventions

- Every integration test class name must end with `IntegrationTest` (for example `HelloControllerIntegrationTest`). Failsafe selects on `**/*IntegrationTest.java`; any other name will silently not run.
- Integration tests live in `src/integrationTest/java` (unit tests live in `src/test/java`). Both are compiled as test sources; `build-helper-maven-plugin` adds `src/integrationTest/java`.
- Every integration test class **must extend `AbstractIntegrationTest`** (`src/integrationTest/java/com/fintech/rag/AbstractIntegrationTest.java`), which owns the Testcontainers Postgres + pgvector instance and wires it to Spring via `@ServiceConnection`.
- By default `AbstractIntegrationTest` uses a deterministic in-memory `EmbeddingModel` (`TestEmbeddingConfiguration` / `DeterministicEmbeddingModel`) and disables Ollama embeddings, so `mvn verify` needs Docker but not Ollama.
- To run integration tests against host Ollama with the real `nomic-embed-text` model, run `./pull-ollama-models.sh` in the repo root and run `mvn verify -Dtest.ollama=true` (or set `TEST_OLLAMA=true`). The model URL comes from `OLLAMA_BASE_URL` (default `http://localhost:11434`). Tests must work in both modes; do not hardcode assumptions about embedding vectors.
- Integration tests **must not** create, start, stop, or otherwise manage their own PostgreSQL/Testcontainers containers, and must not declare their own `@Testcontainers`, `@Container`, `@DynamicPropertySource`, or datasource URLs. Rely entirely on the superclass.
- Do not duplicate the Testcontainers setup in subclasses. If new shared infrastructure is needed, add it to `AbstractIntegrationTest` so all integration tests inherit it.
- Integration tests run with a random HTTP port; use the inherited `protected int port` to call endpoints.

## Unit test conventions

- Unit tests live under `src/test/java` and end with `Test` (not `IntegrationTest`). Integration tests live under `src/integrationTest/java`.
- Unit tests must be fast, must not start Spring or Docker, and must not depend on Postgres.

## Schema migrations

- All schema changes go in Flyway migrations under `src/main/resources/db/migration/` named `V<n>__<description>.sql`.
- Existing migrations are immutable; add a new `V<n+1>` file instead of editing an applied migration.
- `V1__enable_pgvector.sql` runs `CREATE EXTENSION IF NOT EXISTS vector;`.
- `V2__create_vector_store.sql` creates `public.vector_store` (`id uuid`, `content text`, `metadata json`, `embedding vector(768)`) and the HNSW cosine index `spring_ai_vector_index`. Column names, types, dimensions, and index name must stay aligned with `PgVectorStore` defaults and `spring.ai.vectorstore.pgvector.dimensions`.
- `PgVectorStore` runs with `initialize-schema: false` and `schema-validation: true`; if you change the embedding model dimensions, update `V2` (or add a new migration), drop/recreate the vector column, and re-embed all documents.
