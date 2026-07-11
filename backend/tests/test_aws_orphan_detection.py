"""End-to-end proof that all four AWS orphan categories called out in the
brief -- unattached EBS volumes, idle EC2 instances, unused Elastic IPs,
unused Load Balancers -- are detected with correct savings totals and each
get a generated AWS CLI remediation command."""

AWS_CSV = (
    b"resource_id,resource_type,region,state,attached,cpu_utilization_pct,last_used_date,monthly_cost,billing_period\n"
    # unattached EBS volume
    b"vol-orphan,EBS Volume,us-east-1,available,false,,2026-01-01,20.00,2026-06\n"
    # idle EC2 instance (low CPU, stale activity)
    b"i-idle,EC2 Instance,us-east-1,running,,2.0,2026-01-01,90.00,2026-06\n"
    # unused Elastic IP
    b"eip-unused,Elastic IP,us-east-1,,false,,2026-01-01,3.60,2026-06\n"
    # unused Load Balancer (no healthy targets)
    b"lb-idle,Elastic Load Balancer,us-east-1,no_targets,false,,2026-01-01,22.00,2026-06\n"
    # legit resources that must NOT be flagged
    b"vol-legit,EBS Volume,us-east-1,in-use,true,,,30.00,2026-06\n"
    b"i-prod,EC2 Instance,us-east-1,running,,85.0,2026-07-09,150.00,2026-06\n"
)


def test_all_four_aws_orphan_categories_detected(client):
    resp = client.post("/api/ingest/aws", files={"file": ("aws.csv", AWS_CSV, "text/csv")})
    assert resp.status_code == 200
    body = resp.json()
    assert body["orphaned_found"] == 4
    assert body["estimated_monthly_waste"] == 20.00 + 81.00 + 3.60 + 22.00  # IDLE_VM keeps 90% of cost

    orphaned = client.get("/api/orphaned").json()
    by_rule = {o["rule_code"] for o in orphaned}
    assert by_rule == {"UNATTACHED_DISK", "IDLE_VM", "UNASSOCIATED_IP", "IDLE_LOAD_BALANCER"}

    # legit resources must not appear
    flagged_ids = {o["resource_id"] for o in orphaned}
    assert "vol-legit" not in flagged_ids
    assert "i-prod" not in flagged_ids

    # every finding has an AWS CLI remediation command generated
    for o in orphaned:
        assert o["remediation"]["cli_command"].startswith("aws ")
