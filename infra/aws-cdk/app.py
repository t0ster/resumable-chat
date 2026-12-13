import os

import aws_cdk as cdk

from stacks.chat_stack import ChatStack, LlmConfig

app = cdk.App()

ChatStack(
    app,
    "ResumableChat",
    llm=LlmConfig(
        secret_name="resumable-chat/llm",
        model="openai:gpt-6.2-sol",
        model_kwargs={"use_responses_api": True, "store": False},
    ),
    env=cdk.Environment(
        account=os.environ["CDK_DEFAULT_ACCOUNT"],
        region="eu-central-1",
    ),
)

app.synth()
