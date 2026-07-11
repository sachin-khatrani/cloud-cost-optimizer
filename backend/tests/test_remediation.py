import pytest

from app.remediation import generator

# Every (provider, resource_type, rule_code) combination generator.py has an
# explicit template for. Keeping this list in the test (rather than
# introspecting generators.keys()) means a new mapping added to generator.py
# without a matching test here shows up as a coverage gap, not a silent pass.
ALL_MAPPED_COMBINATIONS = [
    ("AWS", "EBS_VOLUME", "UNATTACHED_DISK"),
    ("AWS", "EC2_INSTANCE", "STOPPED_INSTANCE_WASTE"),
    ("AWS", "EC2_INSTANCE", "IDLE_VM"),
    ("AWS", "ELASTIC_IP", "UNASSOCIATED_IP"),
    ("AWS", "SNAPSHOT", "ORPHANED_SNAPSHOT"),
    ("AWS", "LOAD_BALANCER", "IDLE_LOAD_BALANCER"),
    ("AZURE", "MANAGED_DISK", "UNATTACHED_DISK"),
    ("AZURE", "VIRTUAL_MACHINE", "STOPPED_INSTANCE_WASTE"),
    ("AZURE", "VIRTUAL_MACHINE", "IDLE_VM"),
    ("AZURE", "PUBLIC_IP", "UNASSOCIATED_IP"),
    ("AZURE", "SNAPSHOT", "ORPHANED_SNAPSHOT"),
    ("AZURE", "LOAD_BALANCER", "IDLE_LOAD_BALANCER"),
]


@pytest.mark.parametrize("provider,resource_type,rule_code", ALL_MAPPED_COMBINATIONS)
def test_every_mapped_combination_returns_a_real_command_not_the_fallback(provider, resource_type, rule_code):
    rec = {"resource_id": "res-1", "region": "us-east-1", "account_id": "sub-123/rg-test"}
    result = generator.generate(provider, resource_type, rule_code, rec)

    prefix = "aws " if provider == "AWS" else "az "
    assert result["cli_command"].lower().startswith(prefix), result["cli_command"]
    assert "res-1" in result["cli_command"]
    assert "manual review" not in result["cli_command"].lower()
    assert "no specific command" not in result["cli_command"].lower()
    assert result["api_logic"]
    assert result["warning"]


def test_aws_orphaned_snapshot_command():
    rec = {"resource_id": "snap-123", "region": "us-east-1", "account_id": "111122223333"}
    result = generator.generate("AWS", "SNAPSHOT", "ORPHANED_SNAPSHOT", rec)
    assert "aws ec2 delete-snapshot --snapshot-id snap-123" in result["cli_command"]
    assert "delete_snapshot" in result["api_logic"]
    assert result["warning"]


def test_azure_stopped_instance_uses_delete():
    rec = {"resource_id": "vm-legacy", "region": "eastus", "account_id": "sub-abc/rg-dev"}
    result = generator.generate("AZURE", "VIRTUAL_MACHINE", "STOPPED_INSTANCE_WASTE", rec)
    assert "az vm delete --name vm-legacy --resource-group rg-dev" in result["cli_command"]


def test_azure_unused_public_ip_command():
    rec = {"resource_id": "pip-1", "region": "eastus", "account_id": "sub-abc/rg-prod"}
    result = generator.generate("AZURE", "PUBLIC_IP", "UNASSOCIATED_IP", rec)
    assert "az network public-ip delete --name pip-1 --resource-group rg-prod" in result["cli_command"]


def test_azure_orphaned_snapshot_command():
    rec = {"resource_id": "snap-1", "region": "eastus", "account_id": "sub-abc/rg-dev"}
    result = generator.generate("AZURE", "SNAPSHOT", "ORPHANED_SNAPSHOT", rec)
    assert "az snapshot delete --name snap-1 --resource-group rg-dev" in result["cli_command"]


def test_azure_unused_load_balancer_command():
    rec = {"resource_id": "lb-1", "region": "eastus", "account_id": "sub-abc/rg-dev"}
    result = generator.generate("AZURE", "LOAD_BALANCER", "IDLE_LOAD_BALANCER", rec)
    assert "az network lb delete --name lb-1 --resource-group rg-dev" in result["cli_command"]


def test_aws_command_omits_region_flag_when_region_missing():
    rec = {"resource_id": "vol-1", "region": None, "account_id": "111122223333"}
    result = generator.generate("AWS", "EBS_VOLUME", "UNATTACHED_DISK", rec)
    assert "--region" not in result["cli_command"]


def test_aws_unattached_disk_command():
    rec = {"resource_id": "vol-123", "region": "us-east-1", "account_id": "111122223333"}
    result = generator.generate("AWS", "EBS_VOLUME", "UNATTACHED_DISK", rec)
    assert "aws ec2 delete-volume --volume-id vol-123" in result["cli_command"]
    assert "create-snapshot" in result["cli_command"]
    assert "boto3" in result["api_logic"]
    assert result["warning"]


def test_aws_idle_vm_command_uses_stop_not_terminate():
    rec = {"resource_id": "i-123", "region": "us-east-1", "account_id": "111122223333"}
    result = generator.generate("AWS", "EC2_INSTANCE", "IDLE_VM", rec)
    assert "aws ec2 stop-instances --instance-ids i-123" in result["cli_command"]


def test_aws_stopped_instance_uses_terminate():
    rec = {"resource_id": "i-999", "region": "us-east-1", "account_id": "111122223333"}
    result = generator.generate("AWS", "EC2_INSTANCE", "STOPPED_INSTANCE_WASTE", rec)
    assert "terminate-instances --instance-ids i-999" in result["cli_command"]


def test_aws_unused_elastic_ip_command():
    rec = {"resource_id": "eipalloc-abc123", "region": "us-east-1", "account_id": "111122223333"}
    result = generator.generate("AWS", "ELASTIC_IP", "UNASSOCIATED_IP", rec)
    assert "aws ec2 release-address --allocation-id eipalloc-abc123" in result["cli_command"]
    assert "release_address" in result["api_logic"]
    assert result["warning"]


def test_aws_unused_load_balancer_command():
    rec = {"resource_id": "arn:aws:elasticloadbalancing:us-east-1:111122223333:loadbalancer/app/x/1", "region": "us-east-1", "account_id": "111122223333"}
    result = generator.generate("AWS", "LOAD_BALANCER", "IDLE_LOAD_BALANCER", rec)
    assert "aws elbv2 delete-load-balancer --load-balancer-arn" in result["cli_command"]
    assert "delete_load_balancer" in result["api_logic"]
    assert result["warning"]


def test_azure_unattached_disk_resolves_resource_group():
    rec = {"resource_id": "disk-1", "region": "eastus", "account_id": "sub-abc/rg-prod"}
    result = generator.generate("AZURE", "MANAGED_DISK", "UNATTACHED_DISK", rec)
    assert "--resource-group rg-prod" in result["cli_command"]
    assert "az disk delete --name disk-1" in result["cli_command"]


def test_azure_missing_resource_group_uses_placeholder():
    rec = {"resource_id": "disk-1", "region": "eastus", "account_id": "sub-abc"}
    result = generator.generate("AZURE", "MANAGED_DISK", "UNATTACHED_DISK", rec)
    assert "<RESOURCE_GROUP>" in result["cli_command"]


def test_azure_idle_vm_uses_deallocate():
    rec = {"resource_id": "vm-1", "region": "eastus", "account_id": "sub-abc/rg-dev"}
    result = generator.generate("AZURE", "VIRTUAL_MACHINE", "IDLE_VM", rec)
    assert "az vm deallocate --name vm-1 --resource-group rg-dev" in result["cli_command"]


def test_unmapped_combination_returns_fallback_without_raising():
    rec = {"resource_id": "x-1", "region": "us-east-1", "account_id": "111122223333"}
    result = generator.generate("AWS", "RDS_INSTANCE", "SOME_UNKNOWN_RULE", rec)
    assert "manual review" in result["cli_command"].lower() or "no specific command" in result["cli_command"].lower()
    assert result["warning"]
