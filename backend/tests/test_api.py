AWS_CSV = (
    b"resource_id,resource_type,region,state,attached,cpu_utilization_pct,last_used_date,monthly_cost,billing_period\n"
    b"vol-orphan,EBS Volume,us-east-1,available,false,,2026-01-01,20.00,2026-06\n"
    b"vol-legit,EBS Volume,us-east-1,in-use,true,,,30.00,2026-06\n"
    b"i-idle,EC2 Instance,us-east-1,running,,2.0,2026-01-01,100.00,2026-06\n"
    b"i-prod,EC2 Instance,us-east-1,running,,80.0,2026-07-09,100.00,2026-06\n"
)


def test_health(client):
    resp = client.get("/api/health")
    assert resp.status_code == 200
    assert resp.json()["status"] == "healthy"


def test_config_endpoint_exposes_thresholds(client):
    resp = client.get("/api/config")
    assert resp.status_code == 200
    body = resp.json()
    assert "idle_cpu_threshold_pct" in body
    assert "idle_days_threshold" in body
    assert "snapshot_age_threshold_days" in body


def test_ingest_invalid_provider(client):
    resp = client.post("/api/ingest/gcp", files={"file": ("x.csv", b"a,b\n1,2\n", "text/csv")})
    assert resp.status_code == 400


def test_ingest_invalid_extension(client):
    resp = client.post("/api/ingest/aws", files={"file": ("x.txt", b"a,b\n1,2\n", "text/plain")})
    assert resp.status_code == 400


def test_ingest_and_summary_flow(client):
    resp = client.post("/api/ingest/aws", files={"file": ("aws.csv", AWS_CSV, "text/csv")})
    assert resp.status_code == 200
    body = resp.json()
    assert body["provider"] == "AWS"
    assert body["records_ingested"] == 4
    assert body["skipped_rows"] == 0
    assert body["orphaned_found"] == 2  # vol-orphan + i-idle

    summary = client.get("/api/summary").json()
    assert summary["total_records"] == 4
    assert summary["total_orphaned_resources"] == 2
    assert summary["total_monthly_spend"] == 250.0
    # resource distribution covers ALL scanned records, not just orphaned ones
    dist = {row["resource_type"]: row["count"] for row in summary["total_resources_by_type"]}
    assert dist == {"EBS_VOLUME": 2, "EC2_INSTANCE": 2}

    records = client.get("/api/records").json()
    assert len(records) == 4

    orphaned = client.get("/api/orphaned").json()
    assert len(orphaned) == 2
    resource_ids = {o["resource_id"] for o in orphaned}
    assert resource_ids == {"vol-orphan", "i-idle"}
    for o in orphaned:
        assert o["remediation"] is not None
        assert o["remediation"]["cli_command"]


def test_ingest_skips_rows_missing_resource_id(client):
    csv_with_bad_row = (
        b"resource_id,resource_type,attached,monthly_cost\n"
        b",EBS Volume,false,5.00\n"
        b"vol-ok,EBS Volume,false,7.00\n"
    )
    resp = client.post("/api/ingest/aws", files={"file": ("bad.csv", csv_with_bad_row, "text/csv")})
    assert resp.status_code == 200
    body = resp.json()
    assert body["records_ingested"] == 1
    assert body["skipped_rows"] == 1


def test_orphaned_status_transitions(client):
    client.post("/api/ingest/aws", files={"file": ("aws.csv", AWS_CSV, "text/csv")})
    orphaned = client.get("/api/orphaned").json()
    target_id = orphaned[0]["id"]

    resp = client.patch(f"/api/orphaned/{target_id}/status", json={"status": "REMEDIATED"})
    assert resp.status_code == 200
    assert resp.json()["status"] == "REMEDIATED"

    open_only = client.get("/api/orphaned", params={"status": "OPEN"}).json()
    assert target_id not in [o["id"] for o in open_only]

    resp_bad = client.patch(f"/api/orphaned/{target_id}/status", json={"status": "BOGUS"})
    assert resp_bad.status_code == 400

    resp_404 = client.patch("/api/orphaned/999999/status", json={"status": "OPEN"})
    assert resp_404.status_code == 404


def test_orphaned_region_filter(client):
    client.post("/api/ingest/aws", files={"file": ("aws.csv", AWS_CSV, "text/csv")})
    result = client.get("/api/orphaned", params={"region": "us-east-1"}).json()
    assert len(result) == 2
    result_other = client.get("/api/orphaned", params={"region": "eu-west-1"}).json()
    assert result_other == []


def test_orphaned_search_query(client):
    client.post("/api/ingest/aws", files={"file": ("aws.csv", AWS_CSV, "text/csv")})

    by_id = client.get("/api/orphaned", params={"q": "vol-orphan"}).json()
    assert len(by_id) == 1
    assert by_id[0]["resource_id"] == "vol-orphan"

    by_reason = client.get("/api/orphaned", params={"q": "CPU utilization"}).json()
    assert len(by_reason) == 1
    assert by_reason[0]["resource_id"] == "i-idle"

    no_match = client.get("/api/orphaned", params={"q": "nonexistent-xyz"}).json()
    assert no_match == []


def test_reset_clears_data(client):
    client.post("/api/ingest/aws", files={"file": ("aws.csv", AWS_CSV, "text/csv")})
    assert client.get("/api/summary").json()["total_records"] == 4

    resp = client.post("/api/reset")
    assert resp.status_code == 200

    summary = client.get("/api/summary").json()
    assert summary["total_records"] == 0
    assert summary["total_orphaned_resources"] == 0
