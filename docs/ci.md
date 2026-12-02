# CI pipeline

Two stages: **pull request** (gate before merge) and **commit** (what runs once code is on `main`).

## Pull request stage - gate
| Workflow | Job (check name) | Blocking |
|---|---|---|
| CI | `Lint, types, tests` (ruff, mypy, import boundaries, pytest + TimescaleDB with 80% total coverage, 80% coverage on changed lines via diff-cover, Alembic single head + `alembic check`, kustomize render) | **yes** |
| CI | `Build, scan and publish image` (build; Trivy step is warn-only; no push) | **yes** (build) |
| Security | `Secret scan (gitleaks)` | **yes** |
| Security | `Dockerfile lint (hadolint)` | **yes** |
| Security | `Dependency audit (pip-audit)` | no - warns |

Trivy and pip-audit findings appear as warning annotations on the run; the job stays green.

## Commit stage - push to `main`
Runs the same jobs again on the merged result (catches semantic merge conflicts), then:
- publishes the image to GHCR as `sha-<commit>` and `latest` (only if build succeeded);
- `pip-audit` also runs every Monday, since new CVEs appear without commits.
Nothing here gates a merge; a failure means `main` is broken and must be fixed forward.
Nothing deploys yet.

## Local commit - pre-commit hooks
Config: `.pre-commit-config.yaml`. Install once per clone: `uvx pre-commit install`.
Runs on staged files: ruff (lint + format), gitleaks, YAML validity, large files, merge-conflict
markers, end-of-file and trailing whitespace (test fixtures are excluded to stay byte-exact).
Run on everything: `uvx pre-commit run --all-files`. mypy and pytest are left to CI to keep commits fast.
The ruff `rev` must match the version locked in `uv.lock`.

## Branch protection for `main`
Require a PR, require the four blocking checks above and an up-to-date branch, block direct pushes.

## Code owners (`.github/CODEOWNERS`)
The file only takes effect with GitHub settings: in the `main` ruleset enable **Require a pull
request** and **Require review from Code Owners**, plus the required checks above. Owners must be
users (or org teams) with write access. Last matching pattern wins; the scraper paths and
`registry.py` are intentionally not owned, so scraper PRs need no owner approval.
**Solo caveat:** GitHub does not let an author approve their own PR, so with a single owner the
code-owner rule would block your own core PRs. Until there is a second owner, the rule is documented
here but not enabled; core changes are self-reviewed.

## Notes
- gitleaks needs a `GITLEAKS_LICENSE` secret on organisation-owned repositories.
- Actions are pinned to commit SHAs; Dependabot keeps them current.
