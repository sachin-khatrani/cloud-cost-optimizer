"""Tests for the optional API-key gate and the upload size cap.

The API-key tests monkeypatch app.config.settings.api_key directly rather
than setting an env var, since Settings is already instantiated by the time
tests run (env vars are only read once, at import time).
"""
import io

import pytest


AWS_CSV = b"resource_id,resource_type,attached,monthly_cost\nvol-1,EBS Volume,false,5.00\n"


def test_ingest_unauthenticated_by_default(client):
    # No COST_OPT_API_KEY configured -> no auth required (current default posture)
    resp = client.post("/api/ingest/aws", files={"file": ("a.csv", AWS_CSV, "text/csv")})
    assert resp.status_code == 200


def test_ingest_requires_api_key_when_configured(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "api_key", "secret-123")

    no_key_resp = client.post("/api/ingest/aws", files={"file": ("a.csv", AWS_CSV, "text/csv")})
    assert no_key_resp.status_code == 401

    wrong_key_resp = client.post(
        "/api/ingest/aws", files={"file": ("a.csv", AWS_CSV, "text/csv")}, headers={"X-API-Key": "nope"}
    )
    assert wrong_key_resp.status_code == 401

    right_key_resp = client.post(
        "/api/ingest/aws", files={"file": ("a.csv", AWS_CSV, "text/csv")}, headers={"X-API-Key": "secret-123"}
    )
    assert right_key_resp.status_code == 200


def test_reset_requires_api_key_when_configured(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "api_key", "secret-123")
    resp = client.post("/api/reset")
    assert resp.status_code == 401


def test_read_endpoints_never_require_api_key(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "api_key", "secret-123")
    # GETs must stay open even with a key configured -- only mutating endpoints are gated
    assert client.get("/api/summary").status_code == 200
    assert client.get("/api/orphaned").status_code == 200
    assert client.get("/api/records").status_code == 200
    assert client.get("/api/config").status_code == 200


def test_upload_over_size_limit_rejected(client, monkeypatch):
    from app.config import settings

    monkeypatch.setattr(settings, "max_upload_size_mb", 0)  # 0MB -> any non-empty file exceeds it
    resp = client.post("/api/ingest/aws", files={"file": ("a.csv", AWS_CSV, "text/csv")})
    assert resp.status_code == 413
    assert "maximum upload size" in resp.json()["detail"]
