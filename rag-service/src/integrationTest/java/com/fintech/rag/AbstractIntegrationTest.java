package com.fintech.rag;

import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.springframework.context.annotation.Import;
import org.springframework.test.context.DynamicPropertyRegistry;
import org.springframework.test.context.DynamicPropertySource;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

/**
 * Base class for all integration tests. It starts one shared PostgreSQL + pgvector
 * Testcontainer and wires it into Spring via {@code @ServiceConnection}.
 *
 * <p>By default integration tests use a fast, deterministic in-memory
 * {@link DeterministicEmbeddingModel} and do not need Ollama. To run against the
 * Ollama instance started by {@code docker-compose.yml} (same {@code nomic-embed-text}
 * model as production configuration), run tests with {@code -Dtest.ollama=true}
 * (or set the {@code TEST_OLLAMA=true} environment variable). The Ollama URL is taken
 * from the {@code OLLAMA_BASE_URL} environment variable, defaulting to
 * {@code http://localhost:11434}.</p>
 */
@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
@Import(TestEmbeddingConfiguration.class)
public abstract class AbstractIntegrationTest {

    private static final boolean USE_OLLAMA = Boolean.parseBoolean(
            System.getProperty("test.ollama",
                    System.getenv().getOrDefault("TEST_OLLAMA", "false")));

    private static final DockerImageName PGVECTOR_IMAGE =
            DockerImageName.parse("pgvector/pgvector:pg19")
                    .asCompatibleSubstituteFor("postgres");

    @ServiceConnection
    protected static final PostgreSQLContainer POSTGRES =
            new PostgreSQLContainer(PGVECTOR_IMAGE);

    static {
        POSTGRES.start();
    }

    @DynamicPropertySource
    static void embeddingProperties(DynamicPropertyRegistry registry) {
        if (USE_OLLAMA) {
            registry.add("spring.ai.model.embedding", () -> "ollama");
            registry.add("spring.ai.ollama.init.pull-model-strategy", () -> "when_missing");
            registry.add("test.embedding.stub", () -> "false");
        }
        else {
            registry.add("spring.ai.model.embedding", () -> "none");
            registry.add("spring.ai.ollama.init.pull-model-strategy", () -> "never");
            registry.add("test.embedding.stub", () -> "true");
        }
    }

    @LocalServerPort
    protected int port;
}
