# Secret Handling and Leak Response

This document defines the repository policy for API keys, service tokens, and
other credentials.

## Current Remediation

- The tracked live ablation files were removed:
  `.env.ablation.xai` and `.env.ablation.minimax`.
- Safe templates were added:
  `.env.ablation.xai.example` and `.env.ablation.minimax.example`.
- `.gitignore` now blocks `.env.*` files by default while allowing
  `.env.example` and `.env.*.example` templates.
- Pre-commit now scans changed files with `scripts/check_secrets.py`.
- Pre-push now scans all tracked files with `scripts/check_secrets.py --all`.
- CI runs the same repository policy scanner against the tracked tree.

## Required Manual Action

The exposed xAI and MiniMax keys must be revoked or rotated in their provider
dashboards. Removing a key from Git does not make the old value private again.

## Repository Rules

- Never commit real `.env`, `.env.*`, token, credential, or private-key files.
- Commit only `.example` files with non-working placeholders such as
  `REPLACE_ME`.
- Store production and CI credentials in the deployment system or GitHub
  Actions secrets, not in repository files.
- Keep provider keys narrowly scoped and rotate them after incidents, staff
  turnover, or abnormal usage.
- Review changes to authentication, deployment, and configuration files with
  secret leakage in mind.

## Local Workflow

Install the hooks once:

```bash
uv run pre-commit install
uv run pre-commit install --hook-type pre-push
```

Run the repository scanner manually:

```bash
uv run python scripts/check_secrets.py --all
```

## Historical Copies

Revoking or rotating the exposed credentials is the required remediation. A
history rewrite is optional and disruptive: do it only if a credential remains
usable or a compliance requirement explicitly requires removal from shared Git
history. Coordinate that operation with all collaborators; do not force-push it
as part of routine cleanup.

## Incident Checklist

1. Revoke or rotate the credential immediately.
2. Check provider audit logs and billing for abnormal usage.
3. Remove the secret from the current tree.
4. Add or update prevention controls if the existing controls missed it.
5. Decide whether to rewrite Git history based on repository exposure and team
   coordination cost.
6. Re-run the repository scanner.
7. Document the incident and close it only after the new scans pass.
