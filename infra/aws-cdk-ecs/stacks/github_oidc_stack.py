import aws_cdk as cdk
from aws_cdk import aws_iam as iam
from constructs import Construct

GITHUB_OIDC_URL = "https://token.actions.githubusercontent.com"
GITHUB_OIDC_HOST = "token.actions.githubusercontent.com"


class GithubOidcStack(cdk.Stack):
    """Role GitHub Actions assumes to deploy, with no stored AWS keys.

    Deployed once by hand (`cdk deploy GithubOidc`), never from CI. The deploy
    job trades its GitHub OIDC token for this role, which may only assume the
    CDK bootstrap roles (qualifier hnb659fds); those do the actual deploy.
    """

    def __init__(
        self,
        scope: Construct,
        construct_id: str,
        *,
        github_subject: str,
        **kwargs: object,
    ) -> None:
        super().__init__(scope, construct_id, **kwargs)  # type: ignore[arg-type]

        # Not OidcProviderNative: LocalStack has no AWS::IAM::OIDCProvider and
        # deploys a stub. This one creates it through a custom resource.
        provider = iam.OpenIdConnectProvider(
            self,
            "GithubProvider",
            url=GITHUB_OIDC_URL,
            client_ids=["sts.amazonaws.com"],
        )

        role = iam.Role(
            self,
            "DeployRole",
            role_name="github-deploy",
            description="GitHub Actions deploys; assumes the CDK bootstrap roles",
            max_session_duration=cdk.Duration.hours(1),
            assumed_by=iam.WebIdentityPrincipal(
                provider.open_id_connect_provider_arn,
                conditions={
                    "StringEquals": {
                        f"{GITHUB_OIDC_HOST}:aud": "sts.amazonaws.com",
                        f"{GITHUB_OIDC_HOST}:sub": github_subject,
                    }
                },
            ),
        )
        role.add_to_policy(
            iam.PolicyStatement(
                actions=["sts:AssumeRole"],
                resources=[
                    self.format_arn(
                        service="iam",
                        region="",
                        resource="role",
                        resource_name="cdk-hnb659fds-*",
                    )
                ],
            )
        )

        cdk.CfnOutput(self, "DeployRoleArn", value=role.role_arn)
