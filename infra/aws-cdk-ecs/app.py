import aws_cdk as cdk

from stacks.chat_stack import AuthConfig, ChatStack, LlmConfig
from stacks.github_oidc_stack import GithubOidcStack

app = cdk.App()
env = cdk.Environment(region="eu-central-1")

ChatStack(
    app,
    "ResumableChat",
    llm=LlmConfig(
        secret_name="resumable-chat/llm",
        model="openai:gpt-6.2-sol",
        model_kwargs={"use_responses_api": True, "store": False},
    ),
    auth=AuthConfig(
        google_secret_name="resumable-chat/google",
        # LocalStack serves the load balancer on its gateway (:4566, TLS).
        frontend_host="https://lb-f988f9d2.elb.ls.btsolutions.co:4566",
    ),
    env=env,
)

# Deployed once by hand, not from CI.
GithubOidcStack(
    app,
    "GithubOidc",
    # Immutable subject format (owner@id/repo@id), the default for repos
    # created after 2026-07-15; it can't be turned off.
    github_subject="repo:t0ster@219471/resumable-chat@1495106384:environment:production",
    env=env,
)

app.synth()
