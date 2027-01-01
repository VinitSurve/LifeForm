# LIFEFORM Permanent Engineering & Security Workflow

This workflow applies permanently to all future changes in `VinitSurve/LifeForm`.

---

## 1. Mandatory 10-Step Pull Request Workflow

1. **Inspect first:** Read relevant modules, contracts (`packages/contracts/lifeform-domain.json`), workflows, and AWS constraints before editing.
2. **Feature branch:** Create a dedicated `feat/*`, `fix/*`, or `chore/*` branch for substantial work. Never force-push or work blindly directly on protected `main`.
3. **Implement cleanly:** Preserve local-first AES-256-GCM encryption, explicit cloud-sync consent, Cognito `token_use="access"` enforcement, user ownership scoping, and separate math vs AI explanations.
4. **Run local tests:**
   - Backend: `cd backend && .venv/bin/pytest -v`
   - Web: `pnpm --filter @lifeform/web typecheck && pnpm --filter @lifeform/web lint && pnpm --filter @lifeform/web test && pnpm --filter @lifeform/web build`
   - Android: `cd apps/android && ./gradlew testDebugUnitTest --no-daemon`
   - iOS: `cd apps/ios && swift run LifeFormCoreVerify && swift test`
5. **Run local security scans (where installed):**
   - `gitleaks detect --source . --config .gitleaks.toml --log-opts="--all" --redact`
   - `backend/.venv/bin/pip-audit -r backend/requirements.txt --ignore-vuln CVE-2026-137940`
   - `pnpm audit --prod`
6. **Open a Pull Request** targeting `main`.
7. **Obtain CodeRabbit review:** Wait for `@coderabbitai` review summary and line comments on the PR.
8. **Resolve genuine findings:** Fix real issues cleanly and re-verify tests; document intentional exceptions. Never blindly apply automated fixes or allow automated merging.
9. **Confirm complete GitHub Actions CI passes:** All required checks in `LIFEFORM CI`, `CodeQL SAST`, and `Supply Chain, Secrets & Config Security` must be green.
10. **Human approval & merge:** Only a human maintainer merges the PR after review and green CI.

---

## 2. CodeRabbit Integration & Free Plan Scope

Configuration lives in [`.coderabbit.yaml`](../../.coderabbit.yaml).

### One-Time GitHub Authorization Step
1. Open **`https://github.com/apps/coderabbitai`** while signed in as `VinitSurve`.
2. Click **Configure / Install** and grant access to **`VinitSurve/LifeForm`**.
3. Open or push to any PR on `VinitSurve/LifeForm` to trigger automatic CodeRabbit reviews.

### Free Plan Capabilities vs GitHub Enforcement
- **What CodeRabbit Free provides:** Automatic PR summaries, sequence diagrams, and path-instructed AI review comments across public/private repos.
- **What CodeRabbit does NOT enforce:** CodeRabbit on the Free plan cannot be relied upon as an enforced merge-blocking gate, and `.coderabbit.yaml` explicitly keeps `request_changes_workflow: false` and **no auto-approve / auto-merge**.
- **Where merge blocking comes from:** **GitHub Branch Protection** + **Required GitHub Actions Status Checks**.

---

## 3. Recommended GitHub Repository & Branch Protection Settings (`main`)

In **GitHub -> Repository Settings -> Branches -> Add branch protection rule (`main`)**:
1. Enable **Require a pull request before merging** (`Required approvals: 1`, optional dismiss stale approvals).
2. Enable **Require status checks to pass before merging** (`Require branches to be up to date`) and select:
   - `Security & Secret Scan`
   - `Backend (Python + FastAPI + Pytest)`
   - `Web (React 19 + TypeScript + Vite + Vitest)`
   - `Android (Kotlin + Jetpack Compose)`
   - `iOS Swift Package (macOS SwiftPM)`
   - `CodeQL (python)`
   - `CodeQL (javascript-typescript)`
   - `CodeQL (java-kotlin Android)`
   - `CodeQL (swift iOS Package)`
   - `Gitleaks Secret History Scan`
   - `Trivy Vulnerability & Misconfig Scan`
   - `Dependency Audits (pip-audit & pnpm audit)`
3. **Avoid locking out the repository owner:** Keep **Do not allow bypassing** / **Include administrators** unchecked (or use Ruleset bypass for repo admin) until multi-maintainer review is set up, while blocking direct unreviewed pushes during day-to-day workflows.
4. Enable **Dependabot alerts** and **Dependabot security updates** in **Settings -> Code security and analysis** (currently disabled on GitHub UI even though `.github/dependabot.yml` is present in code).
