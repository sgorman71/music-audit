# Security

Use GitHub's **Security → Report a vulnerability** when available. If private reporting is unavailable, open an issue requesting a private contact channel without disclosing vulnerability details. Keep credentials, logs, library paths and personal data out of issues.

Keep authentication enabled and use HTTPS behind a trusted reverse proxy for remote access. Keep the dashboard off the public internet. Everyone with dashboard access can see library data and change shared reviews. Store state outside the music library and restrict backups to trusted operators.

AccurateRip receives disc identifiers for eligible checks. Set `ACCURATERIP_ENABLED=false` to disable these requests. Clicking a Tidarr link shares the artist and album with the configured service. Use a URL without credentials or tokens. Leave it blank to hide links.
