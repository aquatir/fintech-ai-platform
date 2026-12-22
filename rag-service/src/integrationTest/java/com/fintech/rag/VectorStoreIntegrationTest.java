package com.fintech.rag;

import java.util.List;

import org.junit.jupiter.api.Test;
import org.springframework.ai.document.Document;
import org.springframework.ai.vectorstore.SearchRequest;
import org.springframework.ai.vectorstore.VectorStore;
import org.springframework.beans.factory.annotation.Autowired;

import static org.assertj.core.api.Assertions.assertThat;

class VectorStoreIntegrationTest extends AbstractIntegrationTest {

    @Autowired
    private VectorStore vectorStore;

    @Test
    void storesDocumentAndFindsItBySimilarity() {
        Document document = new Document("pgvector stores embeddings for retrieval");
        vectorStore.add(List.of(document));

        List<Document> results = vectorStore.similaritySearch(
                SearchRequest.builder().query("pgvector embeddings").topK(5).build());

        assertThat(results).extracting(Document::getId).contains(document.getId());
    }
}
