import aws_cdk as cdk

from stacks.chat_stack import ChatStack, LlmConfig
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
    env=env,
)

# Deployed once by hand, not from CI.
GithubOidcStack(
    app,
    "GithubOidc",
    github_subject="repo:t0ster/resumable-chat:environment:production",
    env=env,
)

app.synth()
