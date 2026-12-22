# Plan: rag-service and multi-root workspace setup

## Goal

Turn `/Users/pavel/projects/fintech-ai-platform` into a VS Code multi-root workspace with two roots: `.` (repo root) and `rag-service`. Create `rag-service` as a Java 25 / Spring Boot 4.1.4 / Spring AI 2.1.0 Maven service that:

- Exposes `GET /hello` returning exactly `Hello, World`.
- Has Spring AI PGVector `VectorStore` support on the classpath (`spring-ai-starter-vector-store-pgvector`).
- Uses Flyway migrations, with `V1__enable_pgvector.sql` running `CREATE EXTENSION IF NOT EXISTS vector;`.
- Has a root `docker-compose.yml` running `pgvector/pgvector:pg17` (Postgres + pgvector).
- Has JUnit 6 + Mockito (via `spring-boot-starter-test`) and Testcontainers PostgreSQL.
- Runs unit tests only via `mvn test`, and unit + integration tests via `mvn verify`.
- Integration tests end with `IntegrationTest` and all extend a shared `AbstractIntegrationTest` base class that owns the Testcontainers Postgres + pgvector lifecycle.
- Has `AGENTS.md` in both repo root and `rag-service`.

## Versions

- Java: 25 (`java.version` = 25)
- Spring Boot parent: `4.1.4` (manages JUnit Jupiter 6.0.3, Mockito 5.23.0, Testcontainers 2.0.5, Flyway 12.4.0, PostgreSQL driver 42.7.15)
- Spring AI BOM: `2.1.0`
- Postgres image: `pgvector/pgvector:pg17`

## Files to create

All paths are relative to `/Users/pavel/projects/fintech-ai-platform`.

### 1. `fintech-ai-platform.code-workspace`

```json
{
  "folders": [
    {
      "name": "fintech-ai-platform",
      "path": "."
    },
    {
      "name": "rag-service",
      "path": "rag-service"
    }
  ],
  "settings": {}
}
```

### 2. `docker-compose.yml`

```yaml
services:
  postgres:
    image: pgvector/pgvector:pg17
    container_name: fintech-postgres
    environment:
      POSTGRES_DB: rag
      POSTGRES_USER: rag
      POSTGRES_PASSWORD: rag
    ports:
      - "5432:5432"
    volumes:
      - postgres_data:/var/lib/postgresql/data
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U rag -d rag"]
      interval: 5s
      timeout: 5s
      retries: 5

volumes:
  postgres_data:
```

### 3. `rag-service/pom.xml`

- Parent `org.springframework.boot:spring-boot-starter-parent:4.1.4`.
- Properties: `java.version=25`, `spring-ai.version=2.1.0`.
- Import `org.springframework.ai:spring-ai-bom:2.1.0` in `dependencyManagement`.
- Dependencies:
  - `org.springframework.boot:spring-boot-starter-webmvc`
  - `org.springframework.ai:spring-ai-starter-vector-store-pgvector`
  - `org.springframework.boot:spring-boot-starter-flyway`
  - `org.flywaydb:flyway-database-postgresql`
  - `org.postgresql:postgresql` (runtime)
  - `org.springframework.boot:spring-boot-starter-test` (test; includes JUnit 6, Mockito, AssertJ)
  - `org.springframework.boot:spring-boot-testcontainers` (test)
  - `org.testcontainers:testcontainers-junit-jupiter` (test)
  - `org.testcontainers:testcontainers-postgresql` (test)
- Build plugins:
  - `spring-boot-maven-plugin`
  - `maven-surefire-plugin` with `<excludes><exclude>**/*IntegrationTest.java</exclude></excludes>`
  - `maven-failsafe-plugin` with `<includes><include>**/*IntegrationTest.java</include></includes>` and executions for goals `integration-test` and `verify`.

Full file:

```xml
<?xml version="1.0" encoding="UTF-8"?>
<project xmlns="http://maven.apache.org/POM/4.0.0"
         xmlns:xsi="http://www.w3.org/2001/XMLSchema-instance"
         xsi:schemaLocation="http://maven.apache.org/POM/4.0.0 https://maven.apache.org/xsd/maven-4.0.0.xsd">
    <modelVersion>4.0.0</modelVersion>

    <parent>
        <groupId>org.springframework.boot</groupId>
        <artifactId>spring-boot-starter-parent</artifactId>
        <version>4.1.4</version>
        <relativePath/>
    </parent>

    <groupId>com.fintech</groupId>
    <artifactId>rag-service</artifactId>
    <version>0.0.1-SNAPSHOT</version>
    <name>rag-service</name>
    <description>RAG service for the fintech AI platform</description>

    <properties>
        <java.version>25</java.version>
        <spring-ai.version>2.1.0</spring-ai.version>
    </properties>

    <dependencyManagement>
        <dependencies>
            <dependency>
                <groupId>org.springframework.ai</groupId>
                <artifactId>spring-ai-bom</artifactId>
                <version>${spring-ai.version}</version>
                <type>pom</type>
                <scope>import</scope>
            </dependency>
        </dependencies>
    </dependencyManagement>

    <dependencies>
        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-webmvc</artifactId>
        </dependency>
        <dependency>
            <groupId>org.springframework.ai</groupId>
            <artifactId>spring-ai-starter-vector-store-pgvector</artifactId>
        </dependency>
        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-flyway</artifactId>
        </dependency>
        <dependency>
            <groupId>org.flywaydb</groupId>
            <artifactId>flyway-database-postgresql</artifactId>
        </dependency>
        <dependency>
            <groupId>org.postgresql</groupId>
            <artifactId>postgresql</artifactId>
            <scope>runtime</scope>
        </dependency>

        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-starter-test</artifactId>
            <scope>test</scope>
        </dependency>
        <dependency>
            <groupId>org.springframework.boot</groupId>
            <artifactId>spring-boot-testcontainers</artifactId>
            <scope>test</scope>
        </dependency>
        <dependency>
            <groupId>org.testcontainers</groupId>
            <artifactId>testcontainers-junit-jupiter</artifactId>
            <scope>test</scope>
        </dependency>
        <dependency>
            <groupId>org.testcontainers</groupId>
            <artifactId>testcontainers-postgresql</artifactId>
            <scope>test</scope>
        </dependency>
    </dependencies>

    <build>
        <plugins>
            <plugin>
                <groupId>org.springframework.boot</groupId>
                <artifactId>spring-boot-maven-plugin</artifactId>
            </plugin>
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-surefire-plugin</artifactId>
                <configuration>
                    <excludes>
                        <exclude>**/*IntegrationTest.java</exclude>
                    </excludes>
                </configuration>
            </plugin>
            <plugin>
                <groupId>org.apache.maven.plugins</groupId>
                <artifactId>maven-failsafe-plugin</artifactId>
                <configuration>
                    <includes>
                        <include>**/*IntegrationTest.java</include>
                    </includes>
                </configuration>
                <executions>
                    <execution>
                        <goals>
                            <goal>integration-test</goal>
                            <goal>verify</goal>
                        </goals>
                    </execution>
                </executions>
            </plugin>
        </plugins>
    </build>
</project>
```

### 4. `rag-service/src/main/java/com/fintech/rag/RagServiceApplication.java`

```java
package com.fintech.rag;

import org.springframework.boot.SpringApplication;
import org.springframework.boot.autoconfigure.SpringBootApplication;

@SpringBootApplication
public class RagServiceApplication {

    public static void main(String[] args) {
        SpringApplication.run(RagServiceApplication.class, args);
    }
}
```

### 5. `rag-service/src/main/java/com/fintech/rag/controller/HelloController.java`

```java
package com.fintech.rag.controller;

import org.springframework.web.bind.annotation.GetMapping;
import org.springframework.web.bind.annotation.RestController;

@RestController
public class HelloController {

    @GetMapping("/hello")
    public String hello() {
        return "Hello, World";
    }
}
```

### 6. `rag-service/src/main/resources/application.yml`

Notes:
- PgVectorStore auto-configuration requires an `EmbeddingModel` bean. None is configured yet, so `spring.ai.vectorstore.type: none` keeps auto-configuration off while the starter and API stay on the classpath. Switch to `pgvector` once an embedding model starter is added.
- `spring.ai.vectorstore.pgvector.initialize-schema: false` because Flyway owns schema setup.
- Flyway runs `db/migration/V1__enable_pgvector.sql` on startup.

```yaml
spring:
  application:
    name: rag-service
  datasource:
    url: ${DB_URL:jdbc:postgresql://localhost:5432/rag}
    username: ${DB_USER:rag}
    password: ${DB_PASSWORD:rag}
  flyway:
    enabled: true
  ai:
    vectorstore:
      # PgVectorStore auto-configuration requires an EmbeddingModel bean.
      # No embedding model is configured yet; set this to "pgvector" after
      # adding one (e.g. spring-ai-starter-model-openai or ollama).
      type: none
      pgvector:
        initialize-schema: false
```

### 7. `rag-service/src/main/resources/db/migration/V1__enable_pgvector.sql`

```sql
CREATE EXTENSION IF NOT EXISTS vector;
```

### 8. `rag-service/src/test/java/com/fintech/rag/AbstractIntegrationTest.java`

Base class that owns the Testcontainers Postgres + pgvector instance. Uses `org.testcontainers.postgresql.PostgreSQLContainer` (Testcontainers 2.x package; note: it is non-generic, so declare it as `PostgreSQLContainer`, not `PostgreSQLContainer<?>`) and Spring Boot `@ServiceConnection`. Container is started once in a static initializer and shared by all subclasses in the same JVM. Subclasses must not create or start their own containers.

```java
package com.fintech.rag;

import org.springframework.boot.test.context.SpringBootTest;
import org.springframework.boot.test.web.server.LocalServerPort;
import org.springframework.boot.testcontainers.service.connection.ServiceConnection;
import org.testcontainers.postgresql.PostgreSQLContainer;
import org.testcontainers.utility.DockerImageName;

@SpringBootTest(webEnvironment = SpringBootTest.WebEnvironment.RANDOM_PORT)
public abstract class AbstractIntegrationTest {

    private static final DockerImageName PGVECTOR_IMAGE =
            DockerImageName.parse("pgvector/pgvector:pg17")
                    .asCompatibleSubstituteFor("postgres");

    @ServiceConnection
    protected static final PostgreSQLContainer POSTGRES =
            new PostgreSQLContainer(PGVECTOR_IMAGE);

    static {
        POSTGRES.start();
    }

    @LocalServerPort
    protected int port;
}
```

### 9. `rag-service/src/test/java/com/fintech/rag/controller/HelloControllerTest.java`

Unit test, no Spring context, no Docker.

```java
package com.fintech.rag.controller;

import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class HelloControllerTest {

    private final HelloController controller = new HelloController();

    @Test
    void helloReturnsHelloWorld() {
        assertThat(controller.hello()).isEqualTo("Hello, World");
    }
}
```

### 10. `rag-service/src/test/java/com/fintech/rag/controller/HelloControllerIntegrationTest.java`

Extends `AbstractIntegrationTest`, calls `GET /hello` on the random port.

```java
package com.fintech.rag.controller;

import com.fintech.rag.AbstractIntegrationTest;
import org.junit.jupiter.api.Test;

import java.net.URI;
import java.net.http.HttpClient;
import java.net.http.HttpRequest;
import java.net.http.HttpResponse;

import static org.assertj.core.api.Assertions.assertThat;

class HelloControllerIntegrationTest extends AbstractIntegrationTest {

    private final HttpClient httpClient = HttpClient.newHttpClient();

    @Test
    void helloEndpointReturnsHelloWorld() throws Exception {
        HttpRequest request = HttpRequest.newBuilder()
                .uri(URI.create("http://localhost:" + port + "/hello"))
                .GET()
                .build();

        HttpResponse<String> response = httpClient.send(request, HttpResponse.BodyHandlers.ofString());

        assertThat(response.statusCode()).isEqualTo(200);
        assertThat(response.body()).isEqualTo("Hello, World");
    }
}
```

### 11. `rag-service/src/test/java/com/fintech/rag/DatabaseMigrationIntegrationTest.java`

Extends `AbstractIntegrationTest`, verifies Flyway enabled the `vector` extension.

```java
package com.fintech.rag;

import org.junit.jupiter.api.Test;
import org.springframework.beans.factory.annotation.Autowired;
import org.springframework.jdbc.core.JdbcTemplate;

import static org.assertj.core.api.Assertions.assertThat;

class DatabaseMigrationIntegrationTest extends AbstractIntegrationTest {

    @Autowired
    private JdbcTemplate jdbcTemplate;

    @Test
    void flywayEnablesPgvectorExtension() {
        Integer installed = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM pg_extension WHERE extname = 'vector'",
                Integer.class);

        assertThat(installed).isEqualTo(1);
    }
}
```

### 12. Root `AGENTS.md`

Must contain:
- Repo/workspace overview and `rag-service` summary.
- A **Plans** section stating:
  - Plans must be full and comprehensively written, assuming a smaller model will read and execute them. Include exact file paths, full file contents/code, versions, config blocks, commands, and verification steps; do not leave steps implicit.
  - Before executing any plan, save the plan into `.agents/plan/` using filename format `yyyy-mm-dd-hh:mm-<short-description>.md`, for example `.agents/plan/2026-12-22-16:26-rag-service-and-repo-setup.md`.
- Quick commands for docker compose and Maven.

### 13. `rag-service/AGENTS.md`

Must contain:
- Stack summary (Java 25, Spring Boot 4.1.x, Spring AI 2.1.x PGVector, Flyway, Postgres + pgvector, JUnit 6, Mockito, Testcontainers).
- Rules:
  - After any code change, run unit tests: `mvn test` (runs only `*Test`, excludes `*IntegrationTest`).
  - When a big piece of work is done, also run all integration tests: `mvn verify` (runs unit tests + `*IntegrationTest` via failsafe).
  - Integration tests must end with `IntegrationTest`.
  - Every integration test must extend `AbstractIntegrationTest` and must not create/start/stop its own Postgres or Testcontainers instance.
  - Unit tests must not need Docker or a Spring context.

## Verification steps

Run from `/Users/pavel/projects/fintech-ai-platform/rag-service`:

1. `mvn test`
   - Expect only `HelloControllerTest` to run (1 test), 0 failures, no Docker/Testcontainers started, and `*IntegrationTest` classes not executed.
2. `mvn verify` (Docker daemon running)
   - Expect `HelloControllerTest` (1 test) plus `HelloControllerIntegrationTest` and `DatabaseMigrationIntegrationTest` to run and pass. Postgres container uses `pgvector/pgvector:pg17`; Flyway applies `V1__enable_pgvector.sql`.
3. Optional: `docker compose config` from repo root to validate compose file.
