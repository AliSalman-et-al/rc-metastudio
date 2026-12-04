# Maintaining RC MetaStudio

This guide is the single operational reference for building, configuring, testing, and maintaining RC MetaStudio from source. Track active plans and unresolved work in [GitHub Issues](https://github.com/AliSalman-et-al/rc-metastudio/issues); release candidate building and promotion live in [Releasing RC MetaStudio](release.md).

## Set up the development environment

### Python and Qt 6 forms

RC MetaStudio uses **Python 3.14** and [uv](https://docs.astral.sh/uv/) (`pyproject.toml` and `uv.lock` are authoritative. Change dependencies in `pyproject.toml`, update `uv.lock`, and commit both together).

From the repository root:

```powershell
uv sync --locked
uv run python scripts/build_qt6.py generate --build-root build/qt6-verification
```

Point the runtime and test tools at the generated Qt modules:

```powershell
# PowerShell
$env:RCMS_QT6_BUILD_ROOT = (Resolve-Path build/qt6-verification).Path
```

```bash
# POSIX shell (macOS / Linux)
export RCMS_QT6_BUILD_ROOT="$PWD/build/qt6-verification"
```

Editable form sources live in `src/rc_metastudio/forms/*.ui`. Generated `ui_*.py` modules and compiled `.rcc` resources belong only under the selected build directory and must never be committed.

### Real R runtime and library (`4.6.2`)

Running the application or real-R verification requires **R 4.6.2** and the manifest-pinned packages in [`config/r-dependencies.json`](../config/r-dependencies.json) (`metafor 5.2-1`, `meta 8.5-0`, `mada 0.5.12`, `gsDesign 3.11.0`, and rendering/support packages). Production startup fails closed if R cannot start.

To create a persistent local development R library (do not install into your system R library):

```powershell
# PowerShell (adjust RCMS_R_HOME to your R 4.6.2 installation)
$env:RCMS_R_HOME = "C:\Program Files\R\R-4.6.2"
$env:RCMS_R_LIBS = (New-Item -ItemType Directory -Force "build/dev-r-lib").FullName
$env:R_LIBS_USER = $env:RCMS_R_LIBS

& "$env:RCMS_R_HOME\bin\Rscript.exe" --vanilla scripts/install-r-deps.R
& "$env:RCMS_R_HOME\bin\Rscript.exe" --vanilla scripts/install-rcmetar-source.R r/RCMetaR $env:RCMS_R_LIBS
```

```bash
# POSIX shell (macOS / Linux; adjust RCMS_R_HOME to your R 4.6.2 home)
export RCMS_R_HOME="$(R RHOME)"
export RCMS_R_LIBS="$PWD/build/dev-r-lib"
mkdir -p "$RCMS_R_LIBS"
export R_LIBS_USER="$RCMS_R_LIBS"

"$RCMS_R_HOME/bin/Rscript" --vanilla scripts/install-r-deps.R
"$RCMS_R_HOME/bin/Rscript" --vanilla scripts/install-rcmetar-source.R r/RCMetaR "$RCMS_R_LIBS"
```

Verify the installed package versions and runtime readiness:

```powershell
uv run python scripts/validate_rcmetar_r_manifests.py --report-installed-versions --rscript "$env:RCMS_R_HOME/bin/Rscript.exe"
uv run python scripts/verify_rcms.py doctor
```

Whenever you edit code under `r/RCMetaR`, reinstall it into `$RCMS_R_LIBS` with `scripts/install-rcmetar-source.R` before running warm desktop checks (`doctor` checks version equality, not whether installed files match dirty source).

### Launch from source

With `RCMS_QT6_BUILD_ROOT`, `RCMS_R_HOME`, and `RCMS_R_LIBS` set:

```powershell
uv run python -m rc_metastudio
```

Without `RCMS_QT6_BUILD_ROOT`, the application looks for generated forms under `build/qt6`.

## Pull request verification

GitHub Actions gates pull requests. The quick stage runs deterministic code health
on Ubuntu and generates Qt forms, runs strict win32 typing, collects pytest,
and runs the fast Python, packaging contract, and JavaScript release tests on
Windows. The full R-stack job provides the installed RCMetaR library for tests
marked `r_packages`. The [path map](../scripts/package_input_policy.py) selects heavy
checks that run alongside the quick stage, including calculator and import desktop scenarios
for narrowly mapped changes. Draft PRs use Windows for heavy checks. Marking a
PR ready for review starts a fresh run on every selected platform. Master pushes
use the pushed diff and the nightly run qualifies every lane on its supported
platforms. Documentation-only changes finish with the quick stage and the
Qt6 Integration Verification Gate.

Run the optional `ready` command in the locked Python environment before opening
a PR. It uses the merge base with `origin/master` and includes uncommitted
changes and nonignored new files in test selection. Code health evaluates the
committed `HEAD`, so commit the changes to include them in that check. Install
Node.js, [pinned R](../config/r-dependencies.json), and the selected lane's native
tools. The locked development environment supplies PyMuPDF for desktop PDF verification.

```powershell
git fetch origin master
uv run --locked python scripts/verify.py ready --dry-run
uv run --locked python scripts/verify.py ready
```

The command prints each lane and why it was selected, then runs the quick checks
and selected checks available for the host. Desktop shards check the shared
per-scenario evidence against the installed R runtime and dependencies. Local
R-stack runs and `ready` use the same RCMetaR installation cache under
`artifacts/r-library-cache/` by default. The cache binds the source, R runtime,
dependency library contents, and R build settings. Packages with native sources
or build hooks use a fresh build. `R CMD check` installs separately in its check
directory. Other lanes reuse passed receipts in
`artifacts/verification/ready/` when the inputs and toolchain match. Use
`ready --full` to run every local lane with fresh lane receipts, or combine it
with `--dry-run` to inspect the full plan. GitHub Actions supplies the other
platforms and remains the merge gate.

When CI catches a regression that a quick check could have caught, add a fast
test to the quick stage. The old Windows pre-push hook has been removed. If you
configured `.githooks` solely for that hook, clear the setting with
`git config --unset core.hooksPath`.

## Verification lanes and test suites

### Unified runner (`scripts/verify.py`)

```powershell
# Representative fast/format/Qt resource smoke
uv run python scripts/verify.py smoke

# Fast Python tests, golden analysis tests, and default R evidence
uv run python scripts/verify.py fast

# Full RCMetaR check, golden compatibility, and desktop E2E
uv run python scripts/verify.py r-stack
```

Useful flags: `--sync` (re-sync `uv.lock`), `--require-r-evidence` / `--skip-r-evidence`, `--rscript <path>`, `--desktop-shard {1,2,3}`, `--skip-desktop`. Note that `verify.py r-stack` installs dependencies and current `r/RCMetaR` source into a temporary owned library that is cleaned up on exit; keep a persistent `RCMS_R_LIBS` for warm local `verify_rcms.py` drives.

### Required gate after `r/RCMetaR` changes

Any change under `r/RCMetaR` (including plot layout and rendering) requires running the full R-stack verifier against the pinned R `4.6.2` runtime and retaining its transcript:

```powershell
uv run --no-sync python scripts/verify_rcmetar_r_stack.py `
  --rscript "$env:RCMS_R_HOME/bin/Rscript.exe" `
  --r-library-cache-root artifacts/r-library-cache `
  --desktop-workers 1
```

(On POSIX, use `"$RCMS_R_HOME/bin/Rscript"`.) Afterwards, reinstall `r/RCMetaR` into your persistent `$RCMS_R_LIBS`.

### Formal statistical checks

Use the Lean version in [lean-toolchain](../tests/formal/rcmetar/lean-toolchain) and the pinned R runtime. Either command accepts `--mutations`.

```powershell
Rscript --vanilla tests/formal/rcmetar/check.R
uv run python tests/formal/rcmetar/check_algebra.py
```

### Native and typing commands

`ty` uses Astral's default rules with warnings treated as errors (`pyproject.toml`: `error-on-warning = true`; do not enable `all = "error"`). It checks `src/rc_metastudio`, `scripts`, `tests`, `.agents/skills/verify-rcms/scripts`, and `r/RCMetaR/inst/qa` against the generated Qt build root and `--python-platform win32`. Run the repository-wide check before GUI qualification. Each invocation retains its command, win32 target, exit code and transcripts under `artifacts/verification/typing/`. On other hosts keep the generated-module paths and win32 target for Windows qualification. Record typing and GUI results separately.

On Windows, run the native Qt 6 lane (form generation, strict `ty`, GUI tests, and native `qwindows` shell/calculator/analysis/Results/remaining-surfaces smoke):

```powershell
.\scripts\verify-qt6.ps1
# Or individual CI sections:
.\scripts\verify-qt6.ps1 -Section Core
.\scripts\verify-qt6.ps1 -Section RemainingSurfaces
```

### Real Qt/R desktop workflows and evidence (`verify_rcms.py`)

For targeted real-application proofs with retained screenshots, transcripts, manifests, and exported files under `artifacts/verification/rcms/`:

```powershell
uv run python scripts/verify_rcms.py doctor
uv run python scripts/verify_rcms.py amino          # offscreen Qt
uv run python scripts/verify_rcms.py amino --native # host-platform Qt
uv run python -m pytest tests/e2e -n auto -k '<selection>'
```

List current scenarios with `uv run python scripts/verify_rcms.py --help`. The [desktop registry](../tests/e2e/desktop_scenarios.py) supplies the scenario selection to CI. The [matrix runner](../.agents/skills/verify-rcms/scripts/verify_all.py) supports `--full --fresh` for package and statistical checks.

- **Strict collection check** after test configuration edits: `uv run pytest --strict-markers tests --collect-only -q`.

### Test suite organization and policy

| Suite | Scope |
| --- | --- |
| `tests/e2e` | Real Qt 6 and R worker desktop workflows with numerical, geometry and persistence checks |
| `tests/python/fast` | Archive corruption, atomic durability, rollback, concurrency, boundary validation |
| `tests/python/gui` | Layout, keyboard focus, dialog edge cases, and failure recovery outside E2E |
| `tests/analysis_regression/golden` | Frozen numerical and presentation regression contracts (see [baseline provenance](../tests/analysis_regression/baseline/presentation-review/README.md)) |
| `tests/r_stack` | Public `mada` Reitsma comparisons |
| `tests/packaging/contract` | Frozen bundle integrity, relocation, tampering, and release-set validation |
| `r/RCMetaR/tests/testthat` | R package statistical and rendering unit/authority checks |

**Coverage rules:** Prefer real desktop E2E assertions over mocks. Keep smaller tests only for concrete failures that ordinary E2E workflows cannot easily trigger (malformed archives, I/O durability errors, invalid inputs, rollback, concurrency, pixel-level alpha compositing, or package tampering). Never assert against a mock's own return value, check source-code strings as proof, or refresh a golden oracle to make a failure pass.

### Desktop selection

The [desktop registry](../tests/e2e/desktop_scenarios.py) owns producer reuse and scenario selection. Use the native lane for OS window management and scaling. Real Qt/R drives cover source behavior. Frozen results and independent package comparisons establish numerical claims.

The [golden records](../tests/analysis_regression/baseline/presentation-review/README.md) document the source of the numerical baselines.

## Code health and unused code

### Source comment lint

Run `uv run python scripts/check_comments.py --base HEAD` for working-tree edits, or pass the target branch revision to include commits. CI enforces the same check.

### Complexity, coupling, and churn (`scripts/code_health.py`)

```powershell
uv run python scripts/code_health.py --base (git merge-base origin/master HEAD)
```

Code health compares the committed revisions. The same gate runs in `verify.py ready`. CI also supplies a historical trend baseline. For a local trend comparison, pass a previously generated evidence JSON with `--baseline`.

### Unused Python code (`vulture`)

```powershell
uv run vulture
```

Review every finding against callers before deleting: Qt overrides, Designer custom widgets, pytest hooks/fixtures, schema declarations, and subprocess entry points may be invoked implicitly. Exit code `3` means findings remain. Re-run after removing confirmed dead code to catch newly orphaned helpers; avoid blanket whitelists.

## Build the Linux package

For bootstrap changes, verify the packaged Linux executable with a fresh HOME, no XDG_DATA_HOME, German locale and native xcb at 1.25, 1.50 and 1.75 scale. Retain the commands, environment, surface records and bounded exit.

Release packages target **Ubuntu 24.04 x86_64**:

```bash
sudo apt-get update
sudo apt-get install -y xvfb libegl1 libx11-xcb1 libxcb-cursor0 libxcb-icccm4 libxcb-keysyms1 libxcb-randr0 libxcb-shape0 libxcb-util1 libxcb-xkb1 libxkbcommon-x11-0 librsvg2-2 libdeflate-dev libzstd-dev libtirpc-dev liblzma-dev libbz2-dev libblas-dev liblapack-dev libgfortran5 libgomp1 libtk8.6
bash scripts/package-linux.sh
```

This writes `artifacts/RCMetaStudio-linux-x64.tar.gz` (application, private R runtime, and `LaunchRCMetaStudio.sh`) and its qualification evidence. For version bumping (`scripts/bump_version.py`), hosted Windows/macOS/Linux candidate builds, signing/notarization, and promotion, see [Releasing RC MetaStudio](release.md).

## License headers

New maintained source files use:

```text
SPDX-FileCopyrightText: 2026 Ali Salman and RC MetaStudio contributors
SPDX-License-Identifier: GPL-3.0-or-later
```

Preserve original copyright notices in derived files and never label third-party code or assets as RC MetaStudio-owned. Before releasing, verify bundled components and add `THIRD_PARTY_NOTICES.md` only if required beyond included package metadata.
