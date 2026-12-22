from rag_service.embedded_files import compute_content_sha256


def test_compute_content_sha256_matches_known_digest() -> None:
    assert (
        compute_content_sha256(b"hello")
        == "2cf24dba5fb0a30e26e83b2ac5b9e29e1b161e5c1fa7425e73043362938b9824"
    )
