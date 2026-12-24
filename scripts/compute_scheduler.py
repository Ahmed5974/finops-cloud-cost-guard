import os
import sys
import boto3
import requests

REGION = os.getenv("AWS_REGION", "ap-southeast-2")
SLACK_WEBHOOK = os.getenv("SLACK_WEBHOOK_URL")
ACTION = sys.argv[1].lower() if len(sys.argv) > 1 else "stop"

ec2 = boto3.client("ec2", region_name=REGION)


def get_tags(tag_list):
    return {t["Key"]: t["Value"] for t in (tag_list or [])}


def notify_slack(text):
    if SLACK_WEBHOOK:
        requests.post(SLACK_WEBHOOK, json={"text": text}, timeout=10)


def main():
    print(f"=== FinOps Compute Scheduler | Action: {ACTION.upper()} | Region: {REGION} ===")
    response = ec2.describe_instances(
        Filters=[{"Name": "instance-state-name", "Values": ["running", "stopped"]}]
    )

    target_ids = []
    skipped_prod = []

    for res in response["Reservations"]:
        for inst in res["Instances"]:
            inst_id = inst["InstanceId"]
            state = inst["State"]["Name"]
            tags = get_tags(inst.get("Tags"))
            name = tags.get("Name", "Unnamed")
            env = tags.get("Environment", "Unknown")
            protection = tags.get("Protection", "")
            auto_stop = tags.get("AutoStop", "False")

            if env == "Prod" or protection == "DoNotDelete":
                print(f"[PROTECTED - SKIPPED] {name} ({inst_id}) | Env={env} | Protection={protection}")
                skipped_prod.append(f"{name} (`{inst_id}`)")
                continue

            if env in ("Dev", "Staging") and auto_stop == "True":
                if ACTION == "stop" and state == "running":
                    target_ids.append(inst_id)
                    print(f"[TARGETED FOR STOP] {name} ({inst_id}) | Env={env}")
                elif ACTION == "start" and state == "stopped":
                    target_ids.append(inst_id)
                    print(f"[TARGETED FOR START] {name} ({inst_id}) | Env={env}")

    if not target_ids:
        print("No eligible instances required state change.")
        return

    if ACTION == "stop":
        ec2.stop_instances(InstanceIds=target_ids)
        est_monthly_savings = len(target_ids) * 7.50 * 0.65
        msg = (
            f"🌙 *FinOps Auto-Stop Executed*\n"
            f"• *Stopped Dev Instances ({len(target_ids)}):* `{', '.join(target_ids)}`\n"
            f"• *Protected Prod Instances Untouched:* {', '.join(skipped_prod) or 'None'}\n"
            f"• *Estimated Monthly Savings (~65% off-hours):* *${est_monthly_savings:.2f}/month*"
        )
    else:
        ec2.start_instances(InstanceIds=target_ids)
        msg = (
            f"☀️ *FinOps Auto-Start Executed*\n"
            f"• *Started Dev Instances ({len(target_ids)}):* `{', '.join(target_ids)}`\n"
            f"• *Status:* Non-production environments are booting for workday readiness."
        )

    print("\n" + msg)
    notify_slack(msg)


if __name__ == "__main__":
    main()
