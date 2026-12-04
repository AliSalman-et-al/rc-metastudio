# Releasing RC MetaStudio

Release targets and trust profiles are defined by the [candidate workflow](../.github/workflows/candidate.yml).

## Prepare the source

1. Run `uv run python scripts/bump_version.py X.Y.Z`. This updates the Python and RCMetaR versions, lockfile, citation metadata and changelog.
2. Complete the matching `CHANGELOG.md` section.
3. Run the fast, full R, Qt, and packaging checks affected by the release.
4. Merge the release commit to protected `master` and record its full commit SHA.
5. Confirm the `Qt6 Integration Verification` workflow succeeds for that SHA.

## Build a candidate

The candidate build's target is under 15 minutes per platform. macOS uses a
source-built Qt SDK and PyQt wheel to support macOS 14.0. When those dependencies
are missing, run `Package native macOS applications` on `master` with
`prepare_dependencies_only` enabled. That run compiles and caches the dependencies
without building a candidate. After it succeeds, dispatch the candidate from the
same source. An app version bump alone does not invalidate these caches.

Run the `Build Immutable Candidate` workflow with:

- `version`: the full RC version, such as `0.7.0-rc.1`. Its base must match the repository version
- `source_sha`: the full commit SHA on `master`
- `trust_profile`: `macos-trusted` for the normal signed macOS release path, or `unsigned-community` for an explicitly unsigned candidate

The workflow builds all three supported native targets and uploads a release-set manifest with the artifacts. Record the successful workflow run ID.

## Publish a release candidate

For the normal release path, run `Publish macOS-Trusted Release Candidate` with the candidate run ID, the same RC version, and the same source SHA. This workflow signs and notarizes the macOS application, creates its DMG, verifies the mounted application, checks Gatekeeper acceptance, qualifies the unchanged unsigned Windows and Linux artifacts, and publishes an immutable prerelease.

Use `Publish Unsigned Community Release Candidate` when all three artifacts are intentionally unsigned.

Dispatch publication from a branch or tag pointing to the selected source SHA.

Inspect the prerelease assets and checksums. Do not replace assets on an existing RC tag; build a new candidate and RC instead.

## Promote without rebuilding

Run `Promote Release Candidate` with the trusted RC tag and stable version.

After promotion, confirm that the stable release contains:

- `RCMetaStudio-windows-x64.zip`
- `RCMetaStudio-macos-arm64.dmg`
- `RCMetaStudio-linux-x64.tar.gz`
- `SHA256SUMS`
- one SBOM for each platform
- `release-set-stable.json`

If a published release must be withdrawn, use the `Withdraw Release` workflow. It marks the release as a prerelease and records the superseding tag; it does not rewrite tags or delete historical artifacts.

Select a different, published stable replacement. To resume a partial withdrawal, rerun with the same tag, replacement, and reason.
