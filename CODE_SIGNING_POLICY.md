# Code Signing Policy

> **Current status:** Direct GitHub `.exe` releases are currently **unsigned**. SignPath Foundation signing is pre-configured in `.github/workflows/release.yml` for future re-application once the project establishes broader public visibility. **Microsoft Store (MSIX)** packages are signed directly by Microsoft during Store certification.

Free code signing provided by [SignPath.io](https://signpath.io/), certificate by [SignPath Foundation](https://signpath.org/) (when approved).

## Publisher Identity

Official Windows releases of **Dual Audio Mirror** signed through SignPath carry a code-signing certificate issued to **SignPath Foundation**. Windows SmartScreen, UAC prompts, and `Get-AuthenticodeSignature` display **SignPath Foundation** as the verified publisher.

## Scope: Signed vs. Unsigned Files

Only first-party executables built directly from this repository are submitted for signing:

- **Signed artifacts:**
  - `DualAudioMirror.exe` — the frozen Windows x64 application executable
  - `DualAudioMirror-Setup-win-x64.exe` — the Inno Setup Windows x64 installer
- **Unsigned third-party runtimes and libraries:**
  - Bundled CPython, Tcl/Tk, VC runtime, and `PyAudioWPatch` / `PortAudio` native files installed verbatim from official Python and PyPI binary wheels are **not** re-signed under this project's certificate scope.
  - Third-party virtual audio drivers (such as VB-CABLE) are not bundled or redistributed by this project.

## Build Provenance

Signed binaries are produced exclusively on **GitHub-hosted `windows-latest` runners** from the public repository [`thejitha-minindu/DualAudioMirror`](https://github.com/thejitha-minindu/DualAudioMirror) via [`.github/workflows/release.yml`](.github/workflows/release.yml) when a version tag (`v*`) is pushed:

1. Unit tests (`unittest`) and source API checks (`scripts/check_source.py`) pass.
2. `build_windows.bat` builds the PyInstaller bundle, verifies PE architecture/imports (`scripts/verify_bundle.py`), and runs the frozen `--probe-devices` smoke test (`scripts/check_probe.py`).
3. `DualAudioMirror.exe` is uploaded as a GitHub Actions artifact, submitted to SignPath via `signpath/github-action-submit-signing-request@v3`, verified with `Get-AuthenticodeSignature`, and packaged into the portable ZIP and Inno Setup installer.
4. `DualAudioMirror-Setup-win-x64.exe` is uploaded, submitted to SignPath, and verified with `Get-AuthenticodeSignature`.
5. `SHA256SUMS.txt` is generated from the final signed release artifacts.

## Team Roles, 2FA, and Approvals

- **Committer & Reviewer:** `thejitha-minindu`
- **Approver (SignPath):** `thejitha-minindu`
- All project maintainers and SignPath approvers are required to enable **Two-Factor Authentication (2FA)** on both GitHub and SignPath.
- Release signing requests are reviewed and explicitly approved in SignPath before signatures are issued.

## Privacy and Telemetry

Dual Audio Mirror collects **zero telemetry**, performs **no analytics or tracking**, makes **no network connections**, and processes all audio strictly locally through Windows WASAPI. Settings are stored locally in `%LOCALAPPDATA%\DualAudioMirror\settings.json`.

## License

Dual Audio Mirror is licensed under the OSI-approved **MIT License** (see [`LICENSE`](LICENSE)). Upstream notices are documented in [`THIRD_PARTY_NOTICES.md`](THIRD_PARTY_NOTICES.md).

## Security and Issue Reporting

To report a bug or security concern, open an issue at [github.com/thejitha-minindu/DualAudioMirror/issues](https://github.com/thejitha-minindu/DualAudioMirror/issues) (or use GitHub Private Vulnerability Reporting if enabled on the repository).
