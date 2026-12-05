# Infrastructure scripts

Operational scripts that support deployment belong here. They must be safe to
run repeatedly and must never delete data without an explicit flag.

Current schema management is performed by Alembic:

```bash
docker compose exec backend alembic upgrade head
```

Database backups should target the Compose volume:

```bash
docker compose exec postgres pg_dump -U postgres gridguard > gridguard.sql
```
