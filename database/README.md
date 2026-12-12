# Database migrations

Alembic configuration: [`alembic.ini`](../apps/api/alembic.ini) (paths reference this folder).

```bash
uv run alembic -c apps/api/alembic.ini upgrade head
# or
make migrate
```

Baseline revision: `0001_baseline` (all MVP tables including `users.password_hash` and `report_versions`).

Local SQLite / `APP_ENV=local` still runs `create_all` on API startup for fast pytest. Demo and deploy must run Alembic (`scripts/deploy-ec2.sh` already does when versions exist).
