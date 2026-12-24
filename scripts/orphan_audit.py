import os
import sys
import boto3
import requests

REGION = os.getenv("AWS_REGION", "ap-southeast-2")
SLACK_WEBHOOK = os.getenv("SLACK_WEBHOOK_URL")
MODE = sys.argv[1].lower() if len(sys.argv) > 1 else "audit"

ec2 = boto3.client("ec2", region_name=REGION)


def get_tags(tag_list):
    return {t["Key"]: t["Value"] for t in (tag_list or [])}


def notify_slack(text):
    if SLACK_WEBHOOK:
        requests.post(SLACK_WEBHOOK, json={"text": text}, timeout=10)


def main():
    print(f"=== FinOps Orphan Asset Audit | Mode: {MODE.upper()} | Region: {REGION} ===")

    vols = ec2.describe_volumes(
        Filters=[{"Name": "status", "Values": ["available"]}]
    )["Volumes"]

    orphan_vols = []
    for v in vols:
        tags = get_tags(v.get("Tags"))
        if tags.get("Protection") == "DoNotDelete":
            print(f"[PROTECTED VOLUME SKIPPED] {v['VolumeId']}")
            continue
        monthly_cost = v["Size"] * 0.08
        orphan_vols.append({
            "id": v["VolumeId"],
            "name": tags.get("Name", "Unnamed-Volume"),
            "size": v["Size"],
            "cost": monthly_cost
        })

    addrs = ec2.describe_addresses()["Addresses"]
    orphan_eips = []
    for a in addrs:
        if "AssociationId" not in a:
            tags = get_tags(a.get("Tags"))
            if tags.get("Protection") == "DoNotDelete":
                continue
            orphan_eips.append({
                "alloc_id": a["AllocationId"],
                "ip": a["PublicIp"],
                "name": tags.get("Name", "Unnamed-EIP"),
                "cost": 3.65
            })

    total_waste = sum(v["cost"] for v in orphan_vols) + sum(e["cost"] for e in orphan_eips)

    if not orphan_vols and not orphan_eips:
        print("Clean account: No orphaned EBS volumes or unassociated Elastic IPs found.")
        return

    if MODE == "audit":
        lines = ["🚨 *FinOps Orphaned Resource Alert (Human Approval Required)*"]
        for v in orphan_vols:
            print(f"[ORPHAN VOLUME] {v['name']} ({v['id']}) | {v['size']} GB | ${v['cost']:.2f}/mo")
            lines.append(f"• *Unattached EBS Volume:* `{v['id']}` ({v['name']}, {v['size']} GB) — *${v['cost']:.2f}/mo*")
        for e in orphan_eips:
            print(f"[ORPHAN EIP] {e['name']} ({e['ip']}) | ${e['cost']:.2f}/mo")
            lines.append(f"• *Unassociated Elastic IP:* `{e['ip']}` ({e['name']}) — *${e['cost']:.2f}/mo*")
        lines.append(f"\n💰 *Total Monthly Waste Identified:* *${total_waste:.2f}/month*")
        lines.append("👉 *Next Step:* Review assets and trigger `purge` in GitHub Actions to back up and clean up safely.")
        notify_slack("\n".join(lines))

    elif MODE == "purge":
        lines = ["✅ *FinOps Approved Cleanup Completed (With Snapshot Safety Net)*"]
        waiter = ec2.get_waiter("snapshot_completed")

        for v in orphan_vols:
            print(f"[BACKUP] Creating compressed S3 snapshot for {v['id']}...")
            snap = ec2.create_snapshot(
                VolumeId=v["id"],
                Description=f"FinOps pre-deletion backup for {v['id']}",
                TagSpecifications=[{
                    "ResourceType": "snapshot",
                    "Tags": [{"Key": "Name", "Value": f"Backup-{v['name']}"}]
                }]
            )
            snap_id = snap["SnapshotId"]
            print(f"[WAIT] Waiting for snapshot {snap_id} to complete...")
            waiter.wait(SnapshotIds=[snap_id], WaiterConfig={"Delay": 5, "MaxAttempts": 30})
            print(f"[DELETE] Deleting orphaned volume {v['id']}...")
            ec2.delete_volume(VolumeId=v["id"])
            lines.append(f"• *Volume Deleted:* `{v['id']}` → *Backup Snapshot Created:* `{snap_id}`")

        for e in orphan_eips:
            print(f"[RELEASE] Releasing unassociated Elastic IP {e['ip']} ({e['alloc_id']})...")
            ec2.release_address(AllocationId=e["alloc_id"])
            lines.append(f"• *Elastic IP Released:* `{e['ip']}` (`{e['alloc_id']}`)")

        lines.append(f"\n💰 *Monthly Waste Eliminated:* *${total_waste:.2f}/month*")
        notify_slack("\n".join(lines))


if __name__ == "__main__":
    main()
