# Music Audit

- Keep the music mount read-only. Store relative library paths in snapshots.
- Keep credentials, databases, audio and private exports out of Git. Use fictional data for documentation screenshots.
- Use Python 3.12 in the analysis environment. Run `python -m unittest discover -s tests` and `node --test tests/*.test.js` before release. The [contributor section](README.md#for-contributors) includes syntax checks.
- Keep the [Portainer walkthrough](README.md#install-with-portainer), [deployment reference](docs/deployment.md) and [findings guide](docs/findings.md) aligned with Compose, the release workflow and review defaults.
- Use fictional examples and documentation addresses only. Keep host paths, actual stack settings and private deployment instructions outside this repository.
- Before release, run `gitleaks git --redact --log-opts=--all` and review the Docker build context. Never publish from a private checkout.
