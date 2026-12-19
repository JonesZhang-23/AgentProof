# Container deployment

The root [Compose file](../docker-compose.yml) starts the demo. This directory contains the shared Python image and the container-only bootstrap files.

| Path | Purpose |
| --- | --- |
| `Dockerfile` | Build the Python image for the API, worker and MCP service |
| `bootstrap/mysql_certs.py` | Generate certificates for MySQL in the Compose network |
| `bootstrap/mysql-start.sh` | Start MySQL using those certificates |
| `bootstrap/seed_demo.py` | Populate an isolated demo project on first startup |

To start or configure the stack, follow the [deployment guide](../docs/deployment.md).
