# Deploy to Amazon ECS

The [Python CDK stack](stacks/chat_stack.py) builds the frontend and backend Docker images and runs them as separate Fargate services. It also provisions an Application Load Balancer, Cloud Map service discovery, RDS for PostgreSQL and ElastiCache for Redis.

## Configure AWS

Use Docker, uv, the AWS CDK CLI and an AWS profile for the target account. [app.py](app.py) targets `eu-central-1` by default. Deploying creates billable resources.

1. **Choose a public HTTPS origin.** Replace the LocalStack value of `frontend_host` in [app.py](app.py) with your origin, for example `https://chat.example.com`. Omit the trailing slash.
2. **Configure TLS and DNS.** The stack currently exposes HTTP. Production sessions use [secure cookies](../../backend/app/core/config.py), so the default load balancer URL alone cannot support sign-in. Configure an HTTPS listener with a certificate for your domain or terminate TLS at an upstream proxy. Point your domain to that endpoint and ensure the proxy forwards streaming responses without buffering.
3. **Configure Google OAuth.** Register `<frontend_host>/api/oauth/google/callback` as the redirect URI for your web client.
4. **Choose a model.** Set `model` and provider-specific `model_kwargs` in [app.py](app.py). Keep credentials out of these fields.

Create these JSON secrets in AWS Secrets Manager in the stack region before deployment. The names come from [app.py](app.py).

| Secret | Required fields |
| --- | --- |
| `resumable-chat/google` | `client_id`, `client_secret` |
| `resumable-chat/llm` | `api_key`, `base_url` (use an empty string for the provider’s default endpoint) |

## Deploy

From the repository root, select your AWS profile and review the proposed changes before deploying.

```sh
cd infra/aws-cdk-ecs
export AWS_PROFILE=your-profile
uv sync --locked
cdk synth ResumableChat --no-lookups --quiet
cdk bootstrap  # once per account and region
cdk diff ResumableChat
cdk deploy ResumableChat
```

Once DNS and HTTPS are ready, open the configured origin, sign in with Google and send a message to verify streaming.

## LocalStack and CI

For LocalStack, use the `localstack` AWS profile and the HTTPS origin provided by your LocalStack gateway. The [GitHub Actions workflow](../../.github/workflows/ci.yml) targets LocalStack. Its separate [GitHub OIDC stack](stacks/github_oidc_stack.py) supplies the deployment role and is unnecessary for manual deployments.
