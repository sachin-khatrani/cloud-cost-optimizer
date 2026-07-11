import json

from app.ingestion import aws_parser


def test_parse_csv_basic():
    csv_text = (
        "resource_id,resource_type,region,state,attached,monthly_cost,billing_period\n"
        "vol-1,EBS Volume,us-east-1,available,false,10.00,2026-06\n"
    ).encode("utf-8")

    rows, skipped = aws_parser.parse(csv_text, "csv")
    assert skipped == 0
    assert len(rows) == 1
    row = rows[0]
    assert row["provider"] == "AWS"
    assert row["resource_id"] == "vol-1"
    assert row["resource_type"] == "EBS_VOLUME"
    assert row["attached"] is False
    assert row["monthly_cost"] == 10.00


def test_resource_type_alias_normalization():
    csv_text = (
        "resource_id,resource_type,monthly_cost\n"
        "i-1,EC2_Instance,5\n"
        "eip-1,EIP,3\n"
        "snap-1,Snapshot,1\n"
    ).encode("utf-8")
    rows, skipped = aws_parser.parse(csv_text, "csv")
    types = {r["resource_id"]: r["resource_type"] for r in rows}
    assert types["i-1"] == "EC2_INSTANCE"
    assert types["eip-1"] == "ELASTIC_IP"
    assert types["snap-1"] == "SNAPSHOT"


def test_parse_json_records_key():
    payload = json.dumps({
        "records": [
            {"resource_id": "vol-json", "resource_type": "EBS Volume", "attached": False, "monthly_cost": 7.5}
        ]
    }).encode("utf-8")
    rows, skipped = aws_parser.parse(payload, "json")
    assert len(rows) == 1
    assert rows[0]["resource_id"] == "vol-json"
    assert rows[0]["attached"] is False


def test_parse_json_bare_list():
    payload = json.dumps([{"resource_id": "vol-a", "resource_type": "EBS Volume", "monthly_cost": 1}]).encode("utf-8")
    rows, skipped = aws_parser.parse(payload, "json")
    assert len(rows) == 1
    assert rows[0]["resource_id"] == "vol-a"


def test_missing_resource_id_is_skipped():
    csv_text = (
        "resource_id,resource_type,monthly_cost\n"
        ",EBS Volume,1\n"
        "vol-ok,EBS Volume,2\n"
    ).encode("utf-8")
    rows, skipped = aws_parser.parse(csv_text, "csv")
    assert skipped == 1
    assert len(rows) == 1
    assert rows[0]["resource_id"] == "vol-ok"


def test_tags_json_roundtrip():
    csv_text = (
        "resource_id,resource_type,tags\n"
        "vol-1,EBS Volume,\"{\"\"Name\"\":\"\"x\"\"}\"\n"
    ).encode("utf-8")
    rows, skipped = aws_parser.parse(csv_text, "csv")
    assert json.loads(rows[0]["tags_json"]) == {"Name": "x"}


def test_unsupported_format_raises():
    try:
        aws_parser.parse(b"whatever", "xml")
        assert False, "expected ValueError"
    except ValueError:
        pass
