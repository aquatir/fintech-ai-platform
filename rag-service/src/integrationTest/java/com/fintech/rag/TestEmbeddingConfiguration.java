package com.fintech.rag;

import org.springframework.ai.embedding.EmbeddingModel;
import org.springframework.boot.autoconfigure.condition.ConditionalOnProperty;
import org.springframework.boot.test.context.TestConfiguration;
import org.springframework.context.annotation.Bean;

@TestConfiguration(proxyBeanMethods = false)
public class TestEmbeddingConfiguration {

    @Bean
    @ConditionalOnProperty(name = "test.embedding.stub", havingValue = "true", matchIfMissing = true)
    EmbeddingModel embeddingModel() {
        return new DeterministicEmbeddingModel();
    }
}
