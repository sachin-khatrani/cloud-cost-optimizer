"""Proves the shipped sample_data/ files (referenced throughout the docs as
the quickstart/demo dataset) actually ingest cleanly through the real API --
catching drift if either side changes without the other."""
import os

import pytest

SAMPLE_DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "sample_data")


@pytest.mark.parametrize(
    "provider,filename,content_type,expected_records,expected_orphaned",
    [
        ("aws", "aws_billing_sample.csv", "text/csv", 20, 12),
        ("aws", "aws_billing_sample.json", "application/json", 4, 3),
        ("azure", "azure_billing_sample.csv", "text/csv", 16, 10),
        ("azure", "azure_billing_sample.json", "application/json", 4, 3),
    ],
)
def test_shipped_sample_file_ingests_cleanly(client, provider, filename, content_type, expected_records, expected_orphaned):
    path = os.path.join(SAMPLE_DATA_DIR, filename)
    with open(path, "rb") as f:
        resp = client.post(f"/api/ingest/{provider}", files={"file": (filename, f, content_type)})

    assert resp.status_code == 200, resp.text
    body = resp.json()
    assert body["skipped_rows"] == 0, f"{filename} has a row the parser can't read"
    assert body["records_ingested"] == expected_records
    assert body["orphaned_found"] == expected_orphaned

    # every finding must have a generated remediation command -- a sample
    # file that produces an orphan with no command would be a real bug
    orphaned = client.get("/api/orphaned", params={"provider": provider.upper()}).json()
    for item in orphaned:
        assert item["remediation"] is not None
        assert item["remediation"]["cli_command"]
