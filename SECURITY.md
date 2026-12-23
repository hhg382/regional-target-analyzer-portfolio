# Security and data handling

This portfolio is a local-only, single-user application. Do not bind it to a public interface or expose its settings or export endpoints to the internet. It does not implement multi-tenant authentication or authorization.

- Only synthetic data is included. Do not commit API responses, exports, logs, databases, real contact details or credentials.
- Use your own API credentials after reviewing the provider's terms. Prefer environment variables or an OS credential store. `.env.example` contains blank placeholders.
- Plaintext fallback for credential storage is disabled by default. Do not enable the optional fallback for normal use. The Kakao JavaScript key is a browser-side provider credential; restrict its allowed origins in the provider console.
- The API adapters are intended for official provider endpoints. No credentials or privately collected data are distributed with this repository.
- Report security concerns privately to the repository owner; do not post credentials or raw datasets in issues.

The repository is for review, not a security certification. Review dependencies and provider terms before any further use or deployment.
