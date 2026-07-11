"""Generates the exact AWS CLI / Azure CLI command (plus equivalent SDK call)
required to decommission a given orphaned resource. Nothing here executes
anything against a real cloud account -- it only produces the command text
for a human (or a separately-gated automation) to run.
"""
import logging
from typing import Dict, Any, Optional

logger = logging.getLogger("app.remediation")


def _azure_rg(account_id: Optional[str]) -> str:
    """account_id is stored as 'subscription_id/resource_group' for Azure records."""
    if account_id and "/" in account_id:
        return account_id.split("/", 1)[1]
    return "<RESOURCE_GROUP>"


def _region_flag_aws(region: Optional[str]) -> str:
    return f" --region {region}" if region else ""


def generate(provider: str, resource_type: str, rule_code: str, rec: Dict[str, Any]) -> Dict[str, str]:
    """Returns {cli_command, api_logic, warning} for the given finding."""
    rid = rec["resource_id"]
    region = _region_flag_aws(rec.get("region"))
    rg = _azure_rg(rec.get("account_id"))

    key = (provider, resource_type, rule_code)

    generators = {
        ("AWS", "EBS_VOLUME", "UNATTACHED_DISK"): lambda: {
            "cli_command": (
                f"aws ec2 create-snapshot --volume-id {rid} --description \"pre-delete-backup-{rid}\"{region}\n"
                f"aws ec2 delete-volume --volume-id {rid}{region}"
            ),
            "api_logic": (
                f"ec2 = boto3.client('ec2'); "
                f"ec2.create_snapshot(VolumeId='{rid}', Description='pre-delete-backup-{rid}'); "
                f"ec2.delete_volume(VolumeId='{rid}')"
            ),
            "warning": "Irreversible once the volume is deleted. A safety snapshot is created first.",
        },
        ("AWS", "EC2_INSTANCE", "STOPPED_INSTANCE_WASTE"): lambda: {
            "cli_command": f"aws ec2 terminate-instances --instance-ids {rid}{region}",
            "api_logic": f"boto3.client('ec2').terminate_instances(InstanceIds=['{rid}'])",
            "warning": "Terminating deletes the instance and any non-persistent storage. Confirm no dependent workload before running.",
        },
        ("AWS", "EC2_INSTANCE", "IDLE_VM"): lambda: {
            "cli_command": f"aws ec2 stop-instances --instance-ids {rid}{region}",
            "api_logic": f"boto3.client('ec2').stop_instances(InstanceIds=['{rid}'])",
            "warning": "Stop (reversible) is recommended over terminate for idle-but-possibly-needed instances. Consider `aws ec2 modify-instance-attribute` to rightsize before restarting.",
        },
        ("AWS", "ELASTIC_IP", "UNASSOCIATED_IP"): lambda: {
            "cli_command": f"aws ec2 release-address --allocation-id {rid}{region}",
            "api_logic": f"boto3.client('ec2').release_address(AllocationId='{rid}')",
            "warning": "Releasing the address makes it available for other AWS customers immediately.",
        },
        ("AWS", "SNAPSHOT", "ORPHANED_SNAPSHOT"): lambda: {
            "cli_command": f"aws ec2 delete-snapshot --snapshot-id {rid}{region}",
            "api_logic": f"boto3.client('ec2').delete_snapshot(SnapshotId='{rid}')",
            "warning": "Irreversible. Verify no AMI references this snapshot: `aws ec2 describe-images --filters Name=block-device-mapping.snapshot-id,Values={rid}`",
        },
        ("AWS", "LOAD_BALANCER", "IDLE_LOAD_BALANCER"): lambda: {
            "cli_command": f"aws elbv2 delete-load-balancer --load-balancer-arn {rid}{region}",
            "api_logic": f"boto3.client('elbv2').delete_load_balancer(LoadBalancerArn='{rid}')",
            "warning": "Deletes the load balancer and its listeners. Confirm no DNS/CNAME still points to it.",
        },
        ("AZURE", "MANAGED_DISK", "UNATTACHED_DISK"): lambda: {
            "cli_command": (
                f"az snapshot create --name \"predelete-{rid}\" --resource-group {rg} --source {rid}\n"
                f"az disk delete --name {rid} --resource-group {rg} --yes"
            ),
            "api_logic": (
                f"compute_client.snapshots.begin_create_or_update('{rg}', 'predelete-{rid}', "
                f"{{'location': location, 'creation_data': {{'create_option': 'Copy', 'source_uri': disk_id}}}}); "
                f"compute_client.disks.begin_delete('{rg}', '{rid}')"
            ),
            "warning": "Irreversible once the disk is deleted. A safety snapshot is created first.",
        },
        ("AZURE", "VIRTUAL_MACHINE", "STOPPED_INSTANCE_WASTE"): lambda: {
            "cli_command": f"az vm delete --name {rid} --resource-group {rg} --yes",
            "api_logic": f"compute_client.virtual_machines.begin_delete('{rg}', '{rid}')",
            "warning": "Deleting the VM object does not automatically delete attached managed disks -- review those separately.",
        },
        ("AZURE", "VIRTUAL_MACHINE", "IDLE_VM"): lambda: {
            "cli_command": f"az vm deallocate --name {rid} --resource-group {rg}",
            "api_logic": f"compute_client.virtual_machines.begin_deallocate('{rg}', '{rid}')",
            "warning": "Deallocate (reversible, stops compute billing) is recommended over delete for idle-but-possibly-needed VMs. Consider `az vm resize` before restarting.",
        },
        ("AZURE", "PUBLIC_IP", "UNASSOCIATED_IP"): lambda: {
            "cli_command": f"az network public-ip delete --name {rid} --resource-group {rg}",
            "api_logic": f"network_client.public_ip_addresses.begin_delete('{rg}', '{rid}')",
            "warning": "Releasing the address makes it available for reassignment immediately.",
        },
        ("AZURE", "SNAPSHOT", "ORPHANED_SNAPSHOT"): lambda: {
            "cli_command": f"az snapshot delete --name {rid} --resource-group {rg}",
            "api_logic": f"compute_client.snapshots.begin_delete('{rg}', '{rid}')",
            "warning": "Irreversible. Verify no disk/image is provisioned from this snapshot before deleting.",
        },
        ("AZURE", "LOAD_BALANCER", "IDLE_LOAD_BALANCER"): lambda: {
            "cli_command": f"az network lb delete --name {rid} --resource-group {rg}",
            "api_logic": f"network_client.load_balancers.begin_delete('{rg}', '{rid}')",
            "warning": "Deletes the load balancer and its rules. Confirm no DNS/CNAME still points to it.",
        },
    }

    fn = generators.get(key)
    if fn:
        return fn()

    # Fallback for any (provider, resource_type, rule_code) combo not explicitly modeled
    logger.warning("No remediation template for %s (resource_id=%s) -- returning manual-review fallback", key, rid)
    return {
        "cli_command": f"# No specific command template for {key}; manual review required for resource {rid}",
        "api_logic": f"# Manual review required -- unmapped combination {key}",
        "warning": "This resource/rule combination has no automated remediation template yet.",
    }
