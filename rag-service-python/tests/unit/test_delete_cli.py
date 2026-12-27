from rag_service.ingest_cli import main


def test_delete_mode_calls_repository_without_parsing_pdf(
    monkeypatch, capsys
) -> None:
    calls: dict[str, object] = {}

    class FakeRepository:
        def __init__(self, db_url: str) -> None:
            calls["db_url"] = db_url

        def delete_by_file_name_and_model(
            self,
            *,
            file_name: str,
            model_name: str,
        ) -> tuple[int, int]:
            calls["file_name"] = file_name
            calls["model_name"] = model_name
            return 7, 1

    def fail_prepare(*args, **kwargs):
        raise AssertionError("prepare_pdf must not be called in DELETE mode")

    monkeypatch.setattr(
        "rag_service.ingest_cli.EmbeddedFilesRepository", FakeRepository
    )
    monkeypatch.setattr("rag_service.ingest_cli.prepare_pdf", fail_prepare)

    exit_code = main(
        [
            "--file=/tmp/EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf",
            "--mode=DELETE",
            "--model=nomic-embed-text",
        ]
    )

    assert exit_code == 0
    assert calls["file_name"] == "EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf"
    assert calls["model_name"] == "nomic-embed-text"
    assert "db_url" in calls
    assert capsys.readouterr().out.strip() == (
        "Deleted: file_name=EPC004-16-2025-SCT-Instant-Rulebook-v1.2.pdf "
        "model_name=nomic-embed-text embedded_files_deleted=1 chunks_deleted=7"
    )
