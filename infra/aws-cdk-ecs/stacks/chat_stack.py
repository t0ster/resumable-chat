import json
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import aws_cdk as cdk
from aws_cdk import aws_ec2 as ec2
from aws_cdk import aws_ecr_assets as ecr_assets
from aws_cdk import aws_ecs as ecs
from aws_cdk import aws_ecs_patterns as ecs_patterns
from aws_cdk import aws_elasticache as elasticache
from aws_cdk import aws_logs as logs
from aws_cdk import aws_rds as rds
from aws_cdk import aws_secretsmanager as secretsmanager
from aws_cdk import aws_servicediscovery as servicediscovery
from constructs import Construct

REPO_ROOT = Path(__file__).resolve().parents[3]
# The port the backend image serves on (backend/Dockerfile: --port 8000).
BACKEND_PORT = 8000


@dataclass(frozen=True)
class LlmConfig:
    """Which model the backend calls, and with which key."""

    # Name of a Secrets Manager secret created outside this stack, so it
    # outlives the stack. JSON with both keys present (ECS won't start a task
    # if one is missing):
    #   {"api_key": "...", "base_url": ""}
    # base_url: gateway URL, or "" for the provider's own endpoint (the
    # backend ignores empty settings). In the secret, not here, so a private
    # gateway URL stays out of git and the task definition.
    secret_name: str
    # init_chat_model id, "provider:model".
    model: str = "anthropic:claude-sonnet-5-5"
    # Extra init_chat_model kwargs, e.g. {"temperature": 0.2}. Plain text in
    # the template: never put secrets here.
    model_kwargs: Mapping[str, Any] = field(default_factory=dict[str, Any])


@dataclass(frozen=True)
class AuthConfig:
    """Google sign-in: the OAuth client, and where browsers reach the app."""

    # Name of a Secrets Manager secret created outside this stack, JSON:
    #   {"client_id": "...", "client_secret": "..."}
    google_secret_name: str
    # The origin browsers open (scheme, host, port; no trailing slash). Google
    # redirects to <frontend_host>/api/oauth/google/callback: register that on
    # the OAuth client. Must be https outside localhost (cookies are Secure).
    frontend_host: str


class ChatStack(cdk.Stack):
    """Everything the app needs, deployed as one CloudFormation stack."""

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        llm: LlmConfig,
        auth: AuthConfig,
        **kwargs: object,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)  # type: ignore[arg-type]

        cdk.Tags.of(self).add("Project", "resumable-chat")

        self.vpc = ec2.Vpc(self, "Vpc", max_azs=2, nat_gateways=1)

        # --- Postgres (L2 construct) ----------------------------------------

        self.db = rds.DatabaseInstance(
            self,
            "Database",
            engine=rds.DatabaseInstanceEngine.postgres(
                version=rds.PostgresEngineVersion.VER_17
            ),
            instance_type=ec2.InstanceType.of(
                ec2.InstanceClass.BURSTABLE4_GRAVITON, ec2.InstanceSize.MICRO
            ),
            vpc=self.vpc,
            database_name="app",
            # Secrets Manager secret with username, password, host, port, dbname.
            # No URL delimiters in the password: the backend builds its DB URL
            # from it unescaped (a "," reads as a second host).
            credentials=rds.Credentials.from_generated_secret(
                "postgres", exclude_characters=" %+~`#$&*()|[]{}:;<>?!'/@\"\\,^"
            ),
            # Defaults here are 100 GiB of gp2, unencrypted.
            allocated_storage=20,
            max_allocated_storage=100,
            storage_type=rds.StorageType.GP3,
            storage_encrypted=True,
            backup_retention=cdk.Duration.days(7),
        )

        # --- Redis (L1 constructs: ElastiCache has no stable L2) ------------

        self.cache_sg = ec2.SecurityGroup(self, "CacheSecurityGroup", vpc=self.vpc)

        cache_subnets = elasticache.CfnSubnetGroup(
            self,
            "CacheSubnets",
            description="Private subnets for Redis",
            subnet_ids=self.vpc.select_subnets(
                subnet_type=ec2.SubnetType.PRIVATE_WITH_EGRESS
            ).subnet_ids,
        )

        # A single-node Redis cluster, not a Valkey replication group:
        # LocalStack leaves a replication group's endpoint attributes as
        # "unknown", and CreateCacheCluster doesn't accept Valkey. No at-rest
        # encryption here (replication groups only).
        self.cache = elasticache.CfnCacheCluster(
            self,
            "CacheCluster",
            engine="redis",
            engine_version="7.1",
            cache_node_type="cache.t4g.micro",
            num_cache_nodes=1,
            port=6379,
            cache_subnet_group_name=cache_subnets.ref,
            vpc_security_group_ids=[self.cache_sg.security_group_id],
            # Plain TCP: LocalStack doesn't serve TLS. Reachable from inside
            # the VPC only (see the security group rules below).
            transit_encryption_enabled=False,
        )

        # --- Images (built by the CDK CLI on deploy) -------------------------

        # Built from each Dockerfile and pushed to the bootstrap ECR repo,
        # tagged with a hash of the build context. x86 (Fargate's default)
        # unless `-c cpu_arch=arm64`, e.g. for LocalStack on an arm64 host,
        # which runs the tasks as containers on its own Docker.
        cpu_arch = self.node.try_get_context("cpu_arch") or "x86_64"
        if cpu_arch == "arm64":
            image_platform = ecr_assets.Platform.LINUX_ARM64
            runtime_platform = ecs.RuntimePlatform(
                cpu_architecture=ecs.CpuArchitecture.ARM64,
                operating_system_family=ecs.OperatingSystemFamily.LINUX,
            )
        elif cpu_arch == "x86_64":
            image_platform = ecr_assets.Platform.LINUX_AMD64
            runtime_platform = ecs.RuntimePlatform(
                cpu_architecture=ecs.CpuArchitecture.X86_64,
                operating_system_family=ecs.OperatingSystemFamily.LINUX,
            )
        else:
            raise ValueError(f"cpu_arch must be x86_64 or arm64, not {cpu_arch!r}")

        self.backend_image = ecr_assets.DockerImageAsset(
            self,
            "BackendImage",
            directory=str(REPO_ROOT / "backend"),
            platform=image_platform,
        )
        self.frontend_image = ecr_assets.DockerImageAsset(
            self,
            "FrontendImage",
            directory=str(REPO_ROOT / "frontend"),
            platform=image_platform,
        )

        # --- ECS cluster -----------------------------------------------------

        self.cluster = ecs.Cluster(self, "Cluster", vpc=self.vpc)

        # Private DNS zone, so services find each other by name
        # (backend.resumable-chat.local).
        namespace = servicediscovery.PrivateDnsNamespace(
            self, "Namespace", name="resumable-chat.local", vpc=self.vpc
        )

        # --- Backend service (Fargate, private) ------------------------------

        llm_secret = secretsmanager.Secret.from_secret_name_v2(
            self, "LlmSecret", llm.secret_name
        )

        google_secret = secretsmanager.Secret.from_secret_name_v2(
            self, "GoogleSecret", auth.google_secret_name
        )

        # Signs session cookies (backend SECRET_KEY); generated once.
        session_secret = secretsmanager.Secret(
            self,
            "SessionSecret",
            generate_secret_string=secretsmanager.SecretStringGenerator(
                password_length=48, exclude_punctuation=True
            ),
        )

        backend_task = ecs.FargateTaskDefinition(
            self,
            "BackendTask",
            cpu=256,
            memory_limit_mib=512,
            runtime_platform=runtime_platform,
        )
        assert self.db.secret is not None
        backend_task.add_container(
            "backend",
            image=ecs.ContainerImage.from_docker_image_asset(self.backend_image),
            port_mappings=[ecs.PortMapping(container_port=BACKEND_PORT)],
            environment={
                "ENVIRONMENT": "production",
                "POSTGRES_SERVER": self.db.db_instance_endpoint_address,
                "POSTGRES_PORT": self.db.db_instance_endpoint_port,
                "POSTGRES_DB": "app",
                "REDIS_URL": (
                    f"redis://{self.cache.attr_redis_endpoint_address}"
                    f":{self.cache.attr_redis_endpoint_port}/0"
                ),
                "FRONTEND_HOST": auth.frontend_host,
                "LLM_MODEL": llm.model,
                **(
                    {"LLM_MODEL_KWARGS": json.dumps(llm.model_kwargs)}
                    if llm.model_kwargs
                    else {}
                ),
            },
            # Injected by ECS at task start; the values never reach the template.
            secrets={
                "POSTGRES_USER": ecs.Secret.from_secrets_manager(
                    self.db.secret, "username"
                ),
                "POSTGRES_PASSWORD": ecs.Secret.from_secrets_manager(
                    self.db.secret, "password"
                ),
                "LLM_API_KEY": ecs.Secret.from_secrets_manager(llm_secret, "api_key"),
                "LLM_BASE_URL": ecs.Secret.from_secrets_manager(llm_secret, "base_url"),
                "SECRET_KEY": ecs.Secret.from_secrets_manager(session_secret),
                "GOOGLE_CLIENT_ID": ecs.Secret.from_secrets_manager(
                    google_secret, "client_id"
                ),
                "GOOGLE_CLIENT_SECRET": ecs.Secret.from_secrets_manager(
                    google_secret, "client_secret"
                ),
            },
            health_check=ecs.HealthCheck(
                command=[
                    "CMD",
                    "python",
                    "-c",
                    "import urllib.request; urllib.request.urlopen("
                    f"'http://localhost:{BACKEND_PORT}/api/v1/utils/health-check/')",
                ],
                start_period=cdk.Duration.seconds(30),
            ),
            # Time between SIGTERM and SIGKILL on stop or deploy, so running
            # replies can finish (default 30 s; 120 s is Fargate's maximum).
            stop_timeout=cdk.Duration.seconds(120),
            logging=ecs.LogDrivers.aws_logs(
                stream_prefix="backend",
                log_group=logs.LogGroup(
                    self,
                    "BackendLogs",
                    retention=logs.RetentionDays.ONE_WEEK,
                    removal_policy=cdk.RemovalPolicy.DESTROY,
                ),
            ),
        )

        self.backend_service = ecs.FargateService(
            self,
            "BackendService",
            cluster=self.cluster,
            task_definition=backend_task,
            desired_count=1,
            # On a failed deploy, roll back to the last working task definition.
            circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True),
            # Start the new task before stopping the old one.
            min_healthy_percent=100,
            # Lets you open a shell in the container (aws ecs execute-command).
            enable_execute_command=True,
            cloud_map_options=ecs.CloudMapOptions(
                cloud_map_namespace=namespace, name="backend"
            ),
        )

        # Security groups: anything inside the VPC may reach Postgres and Redis.
        vpc_peer = ec2.Peer.ipv4(self.vpc.vpc_cidr_block)
        self.db.connections.allow_default_port_from(vpc_peer)
        self.cache_sg.connections.allow_from(vpc_peer, ec2.Port.tcp(6379))

        # --- Frontend service + ALB (L3 pattern) -----------------------------

        # The backend's Cloud Map DNS name: <service>.<namespace>.
        assert self.backend_service.cloud_map_service is not None
        backend_url = (
            f"http://{self.backend_service.cloud_map_service.service_name}"
            f".{namespace.namespace_name}:{BACKEND_PORT}"
        )

        # One construct: ALB, listener on :80, target group, Fargate service,
        # task definition, log group and security groups, wired together.
        frontend = ecs_patterns.ApplicationLoadBalancedFargateService(
            self,
            "Frontend",
            cluster=self.cluster,
            cpu=256,
            memory_limit_mib=512,
            runtime_platform=runtime_platform,
            desired_count=1,
            public_load_balancer=True,
            # Default is 60 s; a reply stream can go quiet for longer.
            idle_timeout=cdk.Duration.minutes(5),
            circuit_breaker=ecs.DeploymentCircuitBreaker(rollback=True),
            min_healthy_percent=100,
            enable_execute_command=True,
            task_image_options=ecs_patterns.ApplicationLoadBalancedTaskImageOptions(
                container_name="frontend",
                image=ecs.ContainerImage.from_docker_image_asset(self.frontend_image),
                container_port=3000,
                # Server-side only: the browser talks to the frontend, which
                # proxies /api to the backend by its Cloud Map name.
                environment={"BACKEND_URL": backend_url},
                # Our own log group: the pattern's default keeps logs forever
                # and leaves the group behind when the stack is deleted.
                log_driver=ecs.LogDrivers.aws_logs(
                    stream_prefix="frontend",
                    log_group=logs.LogGroup(
                        self,
                        "FrontendLogs",
                        retention=logs.RetentionDays.ONE_WEEK,
                        removal_policy=cdk.RemovalPolicy.DESTROY,
                    ),
                ),
            ),
        )
        frontend.target_group.configure_health_check(path="/")

        # The backend accepts traffic only from the frontend.
        self.backend_service.connections.allow_from(
            frontend.service, ec2.Port.tcp(BACKEND_PORT)
        )

        cdk.CfnOutput(
            self, "Url", value=f"http://{frontend.load_balancer.load_balancer_dns_name}"
        )
