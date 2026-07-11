def test_missing_file_triggers_validation_error_handler(client):
    resp = client.post("/api/ingest/aws")  # no 'file' field at all
    assert resp.status_code == 422
    body = resp.json()
    assert body["detail"] == "Request validation failed"
    assert "errors" in body
    assert isinstance(body["errors"], list)


def test_http_exception_keeps_detail_shape(client):
    resp = client.get("/api/orphaned/999999")
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Not found"}


def test_unhandled_exception_returns_generic_500(client, monkeypatch):
    from unittest.mock import patch

    from fastapi.testclient import TestClient

    from app import services
    from app.main import app

    def boom(*args, **kwargs):
        raise RuntimeError("boom -- simulated unexpected failure")

    monkeypatch.setattr(services, "compute_summary", boom)

    # The shared `client` fixture uses a TestClient that re-raises server
    # exceptions (so real bugs fail loudly in other tests); here we need one
    # that surfaces the actual HTTP response our handler produces instead.
    with patch("app.main.run_migrations"):
        with TestClient(app, raise_server_exceptions=False) as no_raise_client:
            resp = no_raise_client.get("/api/summary")

    assert resp.status_code == 500
    assert resp.json() == {"detail": "Internal server error"}
    assert "boom" not in resp.text  # internals must never leak to the client
