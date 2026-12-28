# RUN-05 Secret scan and dependency audit (SEC-09)

- Date and time (Istanbul): 26 Dec 2026, 11:17–11:20
- Who: Celil Aslan (with Claude)
- Build: v1.0.0 (8c2f17f)
- Environment: Windows 11 Pro; gitleaks 8.30.1 (Docker image `ghcr.io/gitleaks/gitleaks:v8.30.1`), pip-audit 2.10.1, npm 11.6.2; vulnerability data of that day.
- Command or procedure:
  1. gitleaks over the whole history of the tag: `gitleaks git /repo --redact --log-opts="v1.0.0"`
  2. `uv export --frozen --no-dev` and `uv export --frozen --all-groups`, each list checked with `pip-audit -r <list> --disable-pip --require-hashes`
  3. in `frontend/`: `npm audit --omit=dev` and `npm audit`
- Test IDs covered: SEC-09
- Result: **Passed**.
  - gitleaks: 698 commits (14.88 MB), no leaks.
  - Python: no known vulnerability in the 83 shipped packages, nor in all 90 with the development tools.
  - npm: 0 vulnerabilities in the shipped packages. In development-only packages: 2 high (`parse5` 7.0.0–8.1.0 through `jsdom`, GHSA-wp8c-jm64-5g84, denial of service). They parse only our own test pages and are in no build; the fix is jsdom 29.1.1, a breaking change.
- Evidence: `test-evidence-v1.0.0.zip`, folder `RUN-05/`. The gitleaks job of the [CI run of the tag](https://github.com/imSurme/rotala-blg411e/actions/runs/51665363559) passed too, but it scanned 0 commits, because the tag is a merge commit; so only the scan above is evidence.
