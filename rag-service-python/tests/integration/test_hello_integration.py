from fastapi.testclient import TestClient


def test_hello_endpoint_returns_hello_world(api_client: TestClient) -> None:
    response = api_client.get("/hello")

    assert response.status_code == 200
    assert response.text == "Hello, World"
