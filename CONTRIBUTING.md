# Contributing

Start with the [project walkthrough](README.md) and [architecture](docs/architecture.md). Keep local credentials, databases, and generated outputs out of commits. Use a separate local stack for database and chain tests.

The repository uses one root Python environment for the platform. The SDK and verifier also have their own package configuration so they can be installed separately. Container startup files live in `deploy/`. Commands a developer runs from the checkout live in `scripts/`.

Run the checks for the area you changed. Use pytest for backend and SDK code, Forge for contracts, and the [console instructions](frontend/README.md) for frontend builds and browser tests. For deployment changes, validate the Compose configuration and try a fresh local startup. Add a regression test for changes to permissions, event recording, or proof verification.
