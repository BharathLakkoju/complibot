# AWS deployment guide — CompliBot (demo environment)

**Current demo (ship this):** single EC2 + Caddy + on-box Postgres + S3 + SQS, HS256 email/password auth. Follow **[ec2-single-instance.md](ec2-single-instance.md)**. Prove it with `uv run python scripts/demo_proof.py --base-url https://<demo> --label public` and open `/demo-proof`.

The numbered Fargate / RDS / Cognito / Vercel steps below are a **future** full-PRD path. They are not what the Terraform under `infra/terraform/envs/demo/` deploys today.

| | |
|---|---|
| **Environment name** | `demo` |
| **Recommended region** | `us-east-1` (N. Virginia) |
| **GitHub repo** | `https://github.com/BharathLakkoju/complibot` |
| **Cost target** | [< $10/month single EC2](ec2-single-instance.md) (current) · ~$75/month ECS/RDS (future) |

## What the budget demo deploys (current)

| Piece | Platform |
|-------|----------|
| Next.js UI + FastAPI + worker | **One EC2** via `docker-compose.prod.yml` + Caddy TLS |
| Postgres | **On-box** (compose) |
| Documents | **S3** |
| Review jobs | **SQS** + DLQ |
| Login | **HS256** register/login (`DEV_AUTH_SECRET`); optional gated `dev-login` |
| LLM | mock or OpenRouter (Bedrock optional) |

## Future full-PRD path (not current Terraform)

| Piece | Platform | Doc step |
|-------|----------|----------|
| Next.js UI (`apps/web`) | **Vercel** (future) | [15-vercel-frontend.md](15-vercel-frontend.md) |
| FastAPI + WebSocket (`apps/api`) | **ECS Fargate** + **ALB** | [11-ecs-fargate-api-worker.md](11-ecs-fargate-api-worker.md), [12-alb-acm-dns.md](12-alb-acm-dns.md) |
| Pipeline worker (`apps/worker`) | **ECS Fargate** | [11-ecs-fargate-api-worker.md](11-ecs-fargate-api-worker.md) |
| Postgres + pgvector | **RDS** | [06-rds-postgres.md](06-rds-postgres.md) |
| Documents / reports | **S3** | [07-s3-bucket.md](07-s3-bucket.md) |
| Review jobs | **SQS** + DLQ | [08-sqs-queues.md](08-sqs-queues.md) |
| Login (JWT) | **Cognito** (future) | [09-cognito.md](09-cognito.md) |
| LLM / embeddings | **Bedrock** | [02-bedrock-model-access.md](02-bedrock-model-access.md) |
| Container images | **ECR** | [10-ecr-docker.md](10-ecr-docker.md) |
| Config / DB secrets | **SSM** + **Secrets Manager** | [13-ssm-secrets-env.md](13-ssm-secrets-env.md) |
| CI deploy | **GitHub Actions** + **OIDC** | [03-github-oidc-iam.md](03-github-oidc-iam.md), [17-cicd-github-actions.md](17-cicd-github-actions.md) |

## Order of operations (do not skip)

1. [00-prerequisites.md](00-prerequisites.md)
2. [01-aws-account-budgets.md](01-aws-account-budgets.md)
3. [02-bedrock-model-access.md](02-bedrock-model-access.md)
4. [03-github-oidc-iam.md](03-github-oidc-iam.md)
5. [04-terraform-state-bootstrap.md](04-terraform-state-bootstrap.md) — optional if you use console-only first; required for Terraform/IaC
6. [05-network-vpc.md](05-network-vpc.md)
7. [06-rds-postgres.md](06-rds-postgres.md)
8. [07-s3-bucket.md](07-s3-bucket.md)
9. [08-sqs-queues.md](08-sqs-queues.md)
10. [09-cognito.md](09-cognito.md)
11. [10-ecr-docker.md](10-ecr-docker.md)
12. [11-ecs-fargate-api-worker.md](11-ecs-fargate-api-worker.md)
13. [12-alb-acm-dns.md](12-alb-acm-dns.md)
14. [13-ssm-secrets-env.md](13-ssm-secrets-env.md)
15. [14-database-migrations.md](14-database-migrations.md)
16. [15-vercel-frontend.md](15-vercel-frontend.md)
17. [16-smoke-tests-and-rollback.md](16-smoke-tests-and-rollback.md)
18. [17-cicd-github-actions.md](17-cicd-github-actions.md)
19. [18-cost-scale-down.md](18-cost-scale-down.md)

## Budget demo path (recommended first)

For a **single EC2** stack under **$10/month** (Postgres on-box, S3 + SQS only), follow **[ec2-single-instance.md](ec2-single-instance.md)**. It uses the root `Dockerfile`, `docker-compose.prod.yml`, and `infra/terraform/envs/demo/`.

## Repo gaps (read before full PRD deploy)

The **ECS + RDS** path still needs:

- **Terraform modules** under `infra/terraform/modules/` (Fargate/ALB/RDS — not the EC2 demo)
- **Cognito JWKS** validation in the API (demo uses HS256 register/login today)
- **Bedrock** as the default LLM (demo often uses mock/OpenRouter)

Alembic migrations live under `database/alembic/` (`0001_baseline`, `0002_report_signoff`). Live probe is `GET /health`.

## Naming convention (use everywhere)

| Resource | Example name |
|----------|----------------|
| Project tag | `complibot` |
| Environment tag | `demo` |
| S3 state bucket | `complibot-tfstate-demo-us-east-1` |
| App data bucket | `complibot-demo-documents-<account-id>` |
| ECR repo | `complibot` |
| ECS cluster | `complibot-demo` |
| RDS identifier | `complibot-demo` |
| Cognito pool name | `complibot-demo` |
| SQS queue | `complibot-review-demo` |
| SQS DLQ | `complibot-review-demo-dlq` |

Replace `<account-id>` with your 12-digit AWS account ID (top-right menu in console → account).
