AWS_CSV = (
    b"resource_id,resource_type,attached,monthly_cost\n"
    b"vol-1,EBS Volume,false,10.00\n"
    b"vol-2,EBS Volume,false,20.00\n"
    b"vol-3,EBS Volume,false,30.00\n"
)


def test_orphaned_pagination_offset_and_total_count(client):
    client.post("/api/ingest/aws", files={"file": ("a.csv", AWS_CSV, "text/csv")})

    first_page = client.get("/api/orphaned", params={"limit": 2, "offset": 0})
    assert first_page.status_code == 200
    assert first_page.headers["x-total-count"] == "3"
    assert len(first_page.json()) == 2

    second_page = client.get("/api/orphaned", params={"limit": 2, "offset": 2})
    assert second_page.headers["x-total-count"] == "3"
    assert len(second_page.json()) == 1

    first_ids = {o["id"] for o in first_page.json()}
    second_ids = {o["id"] for o in second_page.json()}
    assert first_ids.isdisjoint(second_ids)  # no overlap between pages


def test_records_pagination_offset_and_total_count(client):
    client.post("/api/ingest/aws", files={"file": ("a.csv", AWS_CSV, "text/csv")})

    first_page = client.get("/api/records", params={"limit": 2, "offset": 0})
    assert first_page.headers["x-total-count"] == "3"
    assert len(first_page.json()) == 2

    second_page = client.get("/api/records", params={"limit": 2, "offset": 2})
    assert len(second_page.json()) == 1


def test_limit_rejects_non_positive_values(client):
    resp = client.get("/api/orphaned", params={"limit": 0})
    assert resp.status_code == 422
    resp = client.get("/api/records", params={"limit": -5})
    assert resp.status_code == 422


def test_offset_rejects_negative_values(client):
    resp = client.get("/api/orphaned", params={"offset": -1})
    assert resp.status_code == 422
