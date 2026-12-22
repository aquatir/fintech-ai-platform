from rag_service.main import hello


def test_hello_returns_hello_world() -> None:
    assert hello() == "Hello, World"
