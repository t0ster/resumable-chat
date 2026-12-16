# Infra

AWS CDK app (Python, uv) for resumable-chat.

```bash
AWS_PROFILE=localstack cdk bootstrap   # once per account/region
AWS_PROFILE=localstack cdk synth       # print the CloudFormation template
AWS_PROFILE=localstack cdk diff        # compare with what's deployed
AWS_PROFILE=localstack cdk deploy
```

`localstack` is the LocalStack profile in `~/.aws/config`; use a real AWS
profile to deploy to AWS.
