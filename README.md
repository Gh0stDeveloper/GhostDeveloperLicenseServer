# Ghost Developer License Server

### Licensing, activation and secure distribution backend

This repository contains a FastAPI-based licensing service developed for self-hosted deployment and controlled distribution of Nexora Tunnel-related software.

## Features

- One-time activation codes with configurable expiration.
- License activation tied to authorized installations.
- Server-side revocation and management.
- Nonce and timestamp checks for replay protection.
- HMAC-based storage of license-key fingerprints.
- Signed authorization workflows.
- Temporary private download links and authenticated update flows.
- Audit events and automation hooks for Telegram notifications.
- Versioned deployments with service health checks.

## Technology

Python · FastAPI · SQLite · HMAC-SHA256 · RSA signatures · Linux

## Deployment

This is a self-hosted backend, not a publicly available license service. Review the environment variables, security configuration and operational scripts in the repository before deployment.

**Security boundary:** License enforcement belongs on the server. A downloadable client must not be trusted to independently decide whether an activation is valid.

## Related projects

- [Nexora Tunnel](https://github.com/Gh0stDeveloper/Nexora-Tunnel)
- [TeleBotGen](https://github.com/Gh0stDeveloper/TeleBotGen)

---

**Controlled software activation and distribution for authorized deployments.**
