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
