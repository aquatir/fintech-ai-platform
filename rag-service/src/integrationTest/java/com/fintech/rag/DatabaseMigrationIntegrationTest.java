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

    @Test
    void flywayCreatesVectorStoreTableWithExpectedColumnTypes() {
        String embeddingType = jdbcTemplate.queryForObject(
                "SELECT format_type(a.atttypid, a.atttypmod) "
                        + "FROM pg_attribute a "
                        + "JOIN pg_class c ON c.oid = a.attrelid "
                        + "JOIN pg_namespace n ON n.oid = c.relnamespace "
                        + "WHERE n.nspname = 'public' AND c.relname = 'vector_store' "
                        + "AND a.attname = 'embedding' AND NOT a.attisdropped",
                String.class);

        assertThat(embeddingType).isEqualTo("vector(768)");

        Integer columnCount = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM information_schema.columns "
                        + "WHERE table_schema = 'public' AND table_name = 'vector_store' "
                        + "AND column_name IN ('id', 'content', 'metadata', 'embedding')",
                Integer.class);

        assertThat(columnCount).isEqualTo(4);
    }

    @Test
    void flywayCreatesHnswIndexOnVectorStore() {
        Integer indexCount = jdbcTemplate.queryForObject(
                "SELECT count(*) FROM pg_indexes "
                        + "WHERE schemaname = 'public' AND tablename = 'vector_store' "
                        + "AND indexname = 'spring_ai_vector_index' "
                        + "AND indexdef ILIKE '%USING hnsw%'",
                Integer.class);

        assertThat(indexCount).isEqualTo(1);
    }
}
