-- Manual schema for Spring AI's PgVectorStore (spring.ai.vectorstore.pgvector.initialize-schema=false).
-- Column names and types must match PgVectorStore's defaults:
--   table: public.vector_store, id: uuid, content: text, metadata: json, embedding: vector(768)
CREATE TABLE IF NOT EXISTS public.vector_store (
    id uuid PRIMARY KEY,
    content text,
    metadata json,
    embedding vector(768)
);

-- HNSW index for cosine distance. The name matches Spring AI's default index name.
CREATE INDEX IF NOT EXISTS spring_ai_vector_index
    ON public.vector_store
    USING hnsw (embedding vector_cosine_ops);
