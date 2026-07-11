from app.ingestion import azure_parser


def test_parse_csv_basic_and_resource_group():
    csv_text = (
        "resource_id,resource_type,subscription_id,resource_group,region,attached,monthly_cost\n"
        "disk-1,Managed Disk,sub-123,rg-prod,eastus,false,15.00\n"
    ).encode("utf-8")

    rows, skipped = azure_parser.parse(csv_text, "csv")
    assert skipped == 0
    assert len(rows) == 1
    row = rows[0]
    assert row["provider"] == "AZURE"
    assert row["resource_type"] == "MANAGED_DISK"
    assert row["attached"] is False
    assert row["account_id"] == "sub-123/rg-prod"
    assert row["monthly_cost"] == 15.00


def test_resource_type_alias_normalization():
    csv_text = (
        "resource_id,resource_type,monthly_cost\n"
        "vm-1,VM,1\n"
        "pip-1,Public IP,1\n"
        "lb-1,Load Balancer,1\n"
    ).encode("utf-8")
    rows, skipped = azure_parser.parse(csv_text, "csv")
    types = {r["resource_id"]: r["resource_type"] for r in rows}
    assert types["vm-1"] == "VIRTUAL_MACHINE"
    assert types["pip-1"] == "PUBLIC_IP"
    assert types["lb-1"] == "LOAD_BALANCER"


def test_no_resource_group_falls_back_to_subscription_only():
    csv_text = "resource_id,resource_type,subscription_id,monthly_cost\nvm-1,VM,sub-999,1\n".encode("utf-8")
    rows, skipped = azure_parser.parse(csv_text, "csv")
    assert rows[0]["account_id"] == "sub-999"


def test_parse_json():
    import json
    payload = json.dumps({"items": [{"resource_id": "vm-json", "resource_type": "Virtual Machine", "monthly_cost": 2}]}).encode("utf-8")
    rows, skipped = azure_parser.parse(payload, "json")
    assert rows[0]["resource_id"] == "vm-json"


def test_missing_resource_id_is_skipped():
    csv_text = (
        "resource_id,resource_type,monthly_cost\n"
        ",Managed Disk,1\n"
        "disk-ok,Managed Disk,2\n"
    ).encode("utf-8")
    rows, skipped = azure_parser.parse(csv_text, "csv")
    assert skipped == 1
    assert len(rows) == 1
    assert rows[0]["resource_id"] == "disk-ok"
