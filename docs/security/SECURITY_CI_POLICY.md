# LIFEFORM Automated Security CI Policy

## 1. Integrated Free Security Scanners

| Tool | Config / Workflow | Scope | Policy / Blocking Rule |
| :--- | :--- | :--- | :--- |
| **GitHub CodeQL** | [`.github/workflows/codeql.yml`](../../.github/workflows/codeql.yml) | Python, JavaScript/TypeScript, Java/Kotlin (`apps/android`), Swift (`apps/ios` on `macos-latest`) | Runs on PRs (`main`, `develop`), pushes to `main`, and weekly cron. Uses immutable SHA pinning for `codeql-action` (`v3`). |
| **Gitleaks** | [`.github/workflows/security-scan.yml`](../../.github/workflows/security-scan.yml) + [`.gitleaks.toml`](../../.gitleaks.toml) | Full repository working tree + git commit history (`--log-opts="--all"`) | Redacts matches (`--redact`) so secrets never appear in CI logs. Fails build (`exit 1`) on any leaked secret outside the 3 explicitly documented dummy PKCE test fixtures from commit `2c9694e`. |
| **Trivy** | [`.github/workflows/security-scan.yml`](../../.github/workflows/security-scan.yml) | Filesystem dependencies (`pip`, `npm`/`pnpm`, `gradle`, `swift`), Terraform/JSON/YAML IaC misconfigs | Fails build (`exit 1`) on **`CRITICAL` and `HIGH` vulnerabilities with upstream fixes** (`ignore-unfixed: true`). Skips `.venv`, `node_modules`, `.gradle`, `.build`, and staging anatomy zips. |
| **pip-audit & pnpm audit** | [`.github/workflows/security-scan.yml`](../../.github/workflows/security-scan.yml) | `backend/requirements.txt` and `pnpm-lock.yaml` (`--prod`) | Fails build on any known fixed dependency vulnerability. `CVE-2026-137940` (`pillow 13.0.0`, no upstream fix) is tracked below until patched. |
| **Dependabot** | [`.github/dependabot.yml`](../../.github/dependabot.yml) | `pip`, `npm` (root & `apps/web`), `gradle`, `swift`, `github-actions` | Weekly grouped updates with bounded open PR limits (`2–3` per ecosystem) to avoid noisy mass upgrades. |
| **Custom Regression & IAM Tests** | [`backend/tests/test_security_hardening.py`](../../backend/tests/test_security_hardening.py) & [`ci.yml`](../../.github/workflows/ci.yml) | Cognito JWT expiry/scope/ID-token checks, IDOR isolation, backup encryption, upload bounds, HTTP headers, CORS, IAM wildcard prevention | Runs on every PR and push in `Backend (Python + FastAPI + Pytest)`. |

---

## 2. Known Tracked Exceptions & Review Rules

1. **GitHub Actions Action Pinning:** Every workflow action in `.github/workflows/` is pinned to an immutable 40-character commit SHA.
2. **CodeQL Swift Coverage:** Supported via `swift build --target LifeFormCoreVerify` on `macos-latest` (covering `LifeFormCore`: PKCE OAuth, CryptoKit Keychain vault, analytics, and simulator models). Native iOS Xcode UI target schemes (`LifeFormIOS.xcodeproj`) still require Xcode build verification when UI targets change.
3. **Pillow `CVE-2026-137940` (Tracked Exception):**
   - `pip-audit` detected `pillow 13.0.0` (`CVE-2026-137940`: integer divide/modulo crash in `PIL.ImageMath` on crafted mode-`I` TIFFs; `fix_versions: []`).
   - Mitigation in place: LIFEFORM `ocr.py` never invokes `ImageMath` and caps decoded pixels at `Image.MAX_IMAGE_PIXELS = 25_000_000`. Remove `--ignore-vuln CVE-2026-137940` from `security-scan.yml` as soon as Pillow publishes a patched release.
4. **Gitleaks Allowlist Scope:** `.gitleaks.toml` scopes out ONLY dummy JWT test strings (`eyJhbGciOiJSUzI1NiJ9.eyJzdWIiOiJ(jb2ctdS0x|aW9zLXUx)...`) inside 3 unit test files from commit `2c9694e`. Never add broad directory or `.env` allowlists.
