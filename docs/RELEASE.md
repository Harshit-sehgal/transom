# Verifying a Transom release

Use this procedure for a tagged release built by the workflow that signs provenance. Earlier releases and preview artifacts have no such guarantee. The default installer checks SHA-256 digests, which detect corrupt downloads. Anyone who can replace both the archives and their checksum file can defeat that check.

## Install with provenance verification

Choose the version independently, for example from a reviewed release announcement. Use a current GitHub CLI with support for `gh attestation verify`, `--cert-identity`, `--source-ref` and `--deny-self-hosted-runners`. Authenticate to github.com and use a clean directory. Replace `X.Y.Z` below with the chosen version without the leading `v`.

Verify the installer **before running it**. A compromised installer could skip its own checks. If any step fails, stop.

```bash
set -e
export GH_HOST=github.com TRANSOM_REPO=Harshit-sehgal/transom
version=X.Y.Z
ref=refs/tags/v$version
gh release download "v$version" --repo "$TRANSOM_REPO" --pattern install.sh
gh attestation verify install.sh --repo "$TRANSOM_REPO" \
  --cert-identity "https://github.com/$TRANSOM_REPO/.github/workflows/release.yml@$ref" \
  --source-ref "$ref" --deny-self-hosted-runners
bash install.sh --verify --version "$version"
```

The installer verifies the downloaded `SHA256SUMS` against the same repository, exact release workflow identity and tag on GitHub-hosted runners. It requires a matching version for both archives and checks their digests and the digest of `BUILD-INFO` before unpacking. A missing attestation, unavailable GitHub API, unsupported CLI flag or mismatch stops installation. There is no fallback to checksum-only mode.

For previously downloaded files, add `--local DIR` to the last command. Verification still contacts GitHub. A normal `--local DIR` install without `--verify` works offline. A mirror may supply the bytes, but changing `TRANSOM_REPO` changes the trusted identity. Keep that value pinned to the project you trust.

Provenance links these bytes to a workflow run. Reviewers still need to trust the repository, its dependencies and the people who can change workflows or create tags. Version pinning does not protect against a trusted maintainer reusing a tag. Protect release tags against changes and deletion.

## Release workflow

* Pull requests and manual previews run with read-only repository permissions. They never sign or publish.
* Pushing a release tag such as `vX.Y.Z` runs the candidate workflow. It installs and tests the packaged files and returns the immutable GitHub artifact ID. The archive includes the test reports and final checksum manifest.
* An isolated job downloads that ID, checks the manifest and uses GitHub's OIDC identity to attest every asset in `dist/`. Only this job receives `id-token: write` and `attestations: write`. No signing key is stored in this repository. GitHub artifact attestations must be available for the repository and its plan.
* Only after signing succeeds does a separate job with `contents: write` download the same artifact ID, recheck the manifest and create a draft release. Neither privileged job checks out the repository or runs the packaged code. Review the evidence and verify the draft installer and manifest before manually publishing.

Run `python3 -I -m unittest discover -s tests -p test_release.py -v` to exercise the installer with disposable archives and a simulated GitHub CLI. The tests check identity arguments, failure handling, version matching and tamper detection offline. They cannot validate a real GitHub OIDC identity. That requires a tagged workflow run.

## 0.5 desktop preview checks

Pull requests that change the runtime build a test candidate named
`0.5.0-preview.RUN_ID`. Inspect the extracted-package logs for the frame pixel
check, 32-bit and 64-bit dialogs and COM registration (`tests/registration.py`),
graphics, recovery and Linux file operations.
Check the stable comparison, native startup and interactive reports separately.
The default interactive checks exercise Notepad++ and SumatraPDF.

For a broader rehearsal, dispatch the candidate workflow with `interactive`
and `compositors` enabled. Review all [interactive workflows](TESTING.md),
both desktop picker logs and the clipboard results. Use `expanded` for additional
X11 comparisons. Keep physical GPU, multi-monitor focus and shell placement
checks separate from nested compositor evidence. Only a tagged release goes
through the release signing and publication workflow.


The extracted candidate runs the [framework checks](FRAMEWORKS.md), a warm reopen,
automatic menu launches through GIO and portal file selection in real applications.
`tests/release_evidence.py` checks the expected workflows, stable migration and rollback,
the original and restored prefix digests, suite and build identities, all six framework
results and four [keyboard layout and focus cases](INPUT.md) before archiving checks.json.
The keyboard checks verify the text typed after switching back to the first window,
US Compose and German AltGr/dead-key output, queued X11 German AltGr input and Wayland
Compose scan codes in both key messages and Raw Input.
Inspect timing warnings in compatibility.json separately. Hardware remains untested in CI.
Before promoting a preview, review the [guided desktop results](DESKTOP.md) for each supported
GPU and desktop combination and record unresolved failures in the release notes.
