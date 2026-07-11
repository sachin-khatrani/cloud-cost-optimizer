AWS_CSV = (
    b"resource_id,resource_type,region,state,attached,monthly_cost,billing_period\n"
    b"vol-orphan,EBS Volume,us-east-1,available,false,20.00,2026-06\n"
    b"vol-legit,EBS Volume,us-east-1,in-use,true,30.00,2026-06\n"
)


def test_remediation_script_contains_command_and_header(client):
    client.post("/api/ingest/aws", files={"file": ("aws.csv", AWS_CSV, "text/csv")})

    resp = client.get("/api/export/remediation-script")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/x-sh")
    assert "attachment" in resp.headers["content-disposition"]

    body = resp.text
    assert "#!/usr/bin/env bash" in body
    assert "vol-orphan" in body
    assert "aws ec2 delete-volume --volume-id vol-orphan" in body
    assert "vol-legit" not in body  # attached volume is not waste, must not appear


def test_remediation_script_provider_filter(client):
    client.post("/api/ingest/aws", files={"file": ("aws.csv", AWS_CSV, "text/csv")})
    resp = client.get("/api/export/remediation-script", params={"provider": "azure"})
    assert resp.status_code == 200
    assert "No matching orphaned resources" in resp.text


def test_findings_csv_export(client):
    client.post("/api/ingest/aws", files={"file": ("aws.csv", AWS_CSV, "text/csv")})
    resp = client.get("/api/export/findings-csv")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/csv")
    lines = resp.text.strip().splitlines()
    assert lines[0].startswith("provider,resource_id,resource_type")
    assert any("vol-orphan" in line for line in lines[1:])
    assert not any("vol-legit" in line for line in lines[1:])
