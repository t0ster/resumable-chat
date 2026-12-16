# /// script
# requires-python = ">=3.13"
# dependencies = ["boto3>=1.35"]
# ///
"""Remove the backend's service-discovery entries for tasks that are gone.

LocalStack keeps a replaced task's Cloud Map instance and/or its Route 53 A
record, so backend.resumable-chat.local can resolve to a dead task and the
frontend gets 502s. Both carry the task's ID (instance ID, record
SetIdentifier), so anything without a running task is stale.

Waits for the ECS service to settle first: the old task stops after
`cdk deploy` returns.

Reads the AWS endpoint, region and keys from the environment, e.g.
AWS_ENDPOINT_URL. Usage: uv run --script cloudmap_cleanup.py [--dry-run]
"""

import argparse
from typing import Any

import boto3

NAMESPACE = "resumable-chat.local"
SERVICE = "backend"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    verb = "would delete" if args.dry_run else "deleting"

    sd = boto3.client("servicediscovery")
    ecs = boto3.client("ecs")
    r53 = boto3.client("route53")

    [ns] = [n for n in sd.list_namespaces()["Namespaces"] if n["Name"] == NAMESPACE]
    [service] = [
        s["Id"]
        for s in sd.list_services(
            Filters=[{"Name": "NAMESPACE_ID", "Values": [ns["Id"]], "Condition": "EQ"}]
        )["Services"]
        if s["Name"] == SERVICE
    ]
    instances = sd.list_instances(ServiceId=service)["Instances"]

    # ECS services behind the instances: wait until one deployment remains and
    # running == desired, then collect their running tasks.
    ecs_services = {
        (i["Attributes"]["ECS_CLUSTER_NAME"], i["Attributes"]["ECS_SERVICE_NAME"])
        for i in instances
    }
    running: set[str] = set()
    for cluster, ecs_service in ecs_services:
        print(f"waiting for {cluster}/{ecs_service} to be stable")
        ecs.get_waiter("services_stable").wait(
            cluster=cluster,
            services=[ecs_service],
            WaiterConfig={"Delay": 10, "MaxAttempts": 60},
        )
        arns = ecs.list_tasks(
            cluster=cluster, serviceName=ecs_service, desiredStatus="RUNNING"
        )["taskArns"]
        running |= {arn.rsplit("/", 1)[-1] for arn in arns}
    if not running:
        raise SystemExit("no running backend task: refusing to clean up")

    # Cloud Map instances.
    stale = [i for i in instances if i["Id"] not in running]
    print(f"{len(instances)} instances, {len(stale)} stale")
    for i in stale:
        print(f"{verb} instance {i['Id']} ({i['Attributes'].get('AWS_INSTANCE_IPV4')})")
        if not args.dry_run:
            sd.deregister_instance(ServiceId=service, InstanceId=i["Id"])

    # Route 53 A records for <service>.<namespace>.
    zone = sd.get_namespace(Id=ns["Id"])["Namespace"]["Properties"]["DnsProperties"][
        "HostedZoneId"
    ]
    name = f"{SERVICE}.{NAMESPACE}."
    records = [
        r
        for page in r53.get_paginator("list_resource_record_sets").paginate(
            HostedZoneId=zone
        )
        for r in page["ResourceRecordSets"]
        if r["Type"] == "A" and r["Name"] == name
    ]
    stale_records = [r for r in records if r.get("SetIdentifier") not in running]
    print(f"{len(records)} A records, {len(stale_records)} stale")
    for r in stale_records:
        ips = [v["Value"] for v in r.get("ResourceRecords", [])]
        print(f"{verb} A record {r.get('SetIdentifier')} {ips}")
    if stale_records and not args.dry_run:
        changes: list[Any] = [
            {"Action": "DELETE", "ResourceRecordSet": r} for r in stale_records
        ]
        r53.change_resource_record_sets(
            HostedZoneId=zone, ChangeBatch={"Changes": changes}
        )


if __name__ == "__main__":
    main()
