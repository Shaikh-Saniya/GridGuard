# Infrastructure

Deployment assets that are shared across the repository live here. Application
images are still defined next to their code (`backend/Dockerfile`,
`frontend/Dockerfile`), and `docker-compose.yml` stays at the repository root.

```
infrastructure/
├── docker/    # Compose overrides, reverse-proxy and observability configs
└── scripts/   # Operational helpers (backup, restore, migration wrappers)
```

## Related documentation

- [Docker deployment](../docs/deployment/docker-deployment.md)
- [Environment configuration](../docs/deployment/environment-configuration.md)
- [Local setup](../docs/development/local-setup.md)
