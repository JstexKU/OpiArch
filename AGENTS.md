# Development instructions

- Work in cohesive OPI blocks; inspect previous CI first. One logical commit per block; report exact commit and Actions run URL/status.
- On error, inspect logs and fix the root cause before proceeding. Never claim a pending or missing run passed.
- Preserve the working physical reference device; no destructive disk/SPI operations without explicit owner approval and verified recovery.
- Do not commit raw backups, credentials, personal identifiers, private configs, wallpapers without rights, or generated binaries. Use sanitized templates.
- Preserve upstream patch authorship and per-component licensing. Own code uses GPL-3.0-only.
- Public PRs run on GitHub-hosted runners with read-only tokens, no secrets, no pull_request_target and no home runners. Pin external actions to reviewed full SHAs.
- Keep EN/RU README and ROADMAP pairs aligned in every milestone/status commit. Documentation-only changes must not trigger expensive kernel builds. Independent Codex review before major release gates.
