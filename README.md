# Dual Audio Mirror

Dual Audio Mirror is a lightweight Windows 10/11 (64-bit) desktop app that captures a Windows **WASAPI loopback** audio stream and mirrors it to **two playback outputs** simultaneously—for example, wired headphones and Bluetooth headphones—with independent controls:

- Independent **Volume** and **Mute** per output
- Live **Sync delay (`0–500 ms`)** slider and `-10` / `+10` ms buttons to align wired headphones with Bluetooth latency
- **Adaptive clock-drift control** and prefill hysteresis to prevent long-term buffering/stuttering
- **Live buffer telemetry** (`Buffer`, `Drift`, `Underruns`, `Drops`) while running
- **Test tone** button for each output (440 Hz / 660 Hz)
- **Saved settings** (devices, volume, mute, Sync delay) stored automatically in `%LOCALAPPDATA%\DualAudioMirror\settings.json`
- **Custom app icon** and automatic **Start Menu & Desktop shortcuts** (no console window) created by `setup.bat`

```text
Windows applications
        |
        v
CABLE Input (virtual playback endpoint, recommended)
   -- or Speaker (Realtek(R) Audio) --
        |
        | matching WASAPI [Loopback] input (PyAudioWPatch)
        v
Fast PCM pipeline + adaptive drift resampler + bounded jitter buffers
        |
        +----> Output 1 WASAPI stream (volume / mute / sync delay / test tone)
        +----> Output 2 WASAPI stream (volume / mute / sync delay / test tone)
```

---

## Requirements

- **Windows 10 or Windows 11, 64-bit (x64)**
- **64-bit Python 3.12** from [python.org/downloads](https://www.python.org/downloads/) (with **Tcl/Tk** included—default in the official installer)
- Two separate audio output devices (e.g., wired headphones + Bluetooth headphones)

---

## Recommended Setup (Guaranteed to Work on Windows)

Running from source via `setup.bat` and `run.bat` is the **most reliable method** on every Windows 10/11 PC—it avoids unsigned-`.exe` blocks from Windows SmartScreen and **Smart App Control**.

### Step 1 — Install 64-bit Python 3.12 (once)
1. Download the **Windows installer (64-bit)** for **Python 3.12** from [python.org/downloads](https://www.python.org/downloads/).
2. On the first installer screen, check **"Add python.exe to PATH"**.
3. Keep default options (including **tcl/tk and IDLE**) and finish installing.
   *(Use a **normal** installer prompt; Admin is only needed if Windows asks to install Python for all users.)*

### Step 2 — Get the repository
Clone with Git or download/extract the ZIP anywhere you like:

```bat
git clone https://github.com/thejitha-minindu/DualAudioMirror.git
cd DualAudioMirror
```

### Step 3 — Run `setup.bat` (**Normal, non-admin** terminal or double-click)
Double-click `setup.bat` or run it in a **normal (non-admin)** Command Prompt / PowerShell:

```bat
.\setup.bat
```

This creates `.venv`, upgrades `pip`, installs `PyAudioWPatch==0.2.12.9` (binary wheel only), verifies `_portaudiowpatch` and `tkinter`, and creates **Start Menu** and **Desktop** shortcuts pointing to `pythonw.exe` (no console window).

### Step 4 — Launch Dual Audio Mirror (**Normal, non-admin**)
Open **Dual Audio Mirror** from your **Start Menu** or **Desktop** shortcut (no `.bat` file needed after setup), or launch from a terminal with:

```bat
.\run.bat
```

> **Note:** You do **not** need Administrator privileges to run `setup.bat`, `run.bat`, `test.bat`, or `build_windows.bat`.

---

## Audio Source Setup (Virtual Cable vs. No Driver)

A normal desktop app cannot register itself as a Windows playback device, so Dual Audio Mirror captures from an existing endpoint's `[Loopback]` input.

### Option A: VB-CABLE Virtual Cable (**Recommended**)
Using a virtual cable prevents Windows power-saving/muting quirks on physical speakers.

1. Download **VB-CABLE** from the official page: [vb-audio.com/Cable](https://vb-audio.com/Cable/).
2. Extract the download and run the x64 driver installer as **Administrator** *(this is the only step in the whole workflow that requires Admin)*. Reboot if prompted.
3. Open **VB-CABLE Control Panel** and confirm **Enable Loopback Streaming** is enabled (default is on).
4. In **Windows Settings → System → Sound → Output**, select **CABLE Input (VB-Audio Virtual Cable)**.
5. In Dual Audio Mirror, select **CABLE Input ... [Loopback]** as the source, choose your two outputs, and click **Start**.

### Option B: Built-in Speaker Loopback (**No extra driver**)
1. Keep Windows Sound output set to your normal speakers (e.g., `Speaker (Realtek(R) Audio)`).
2. In Dual Audio Mirror, select **Speaker (...) [Loopback]** as the source.
3. Choose two **different** physical outputs (e.g., wired headphones and Bluetooth headphones) and click **Start**.

*(Tip: avoid capturing a muted physical speaker endpoint if your audio driver pauses loopback on mute—use VB-CABLE or an unmuted virtual endpoint like Voicemeeter Input instead.)*

---

## Syncing Wired + Bluetooth Headphones

Bluetooth headphones naturally lag behind wired headphones because of codec, radio, and earbud buffering:

- **Standard Bluetooth (A2DP):** typically **~200–280 ms** behind wired.
- **Gaming / Low-Latency Mode** (if your earbuds support it, e.g., in the companion app): typically **~100–150 ms** behind wired.

To align both outputs:
1. Click **Start** with **Sync delay** at `0 ms` on both outputs.
2. Adjust **Sync delay** (live while playing) on the **faster (wired)** output using the slider or `-10` / `+10` buttons until both play together.
3. Watch the telemetry line under each output:
   ```text
   Buffer: 192 ms (target 190 ms) | Drift: +0 ppm | Underruns: 0 | Drops: 0
   ```
   - `Buffer` stays near `target` (`50 ms` base cushion + your `Sync delay`).
   - `Drift` gently nudges playback rate (in ppm) if independent device clocks drift apart over time.
   - `Underruns` and `Drops` should remain `0` during normal playback.

Background device scanning pauses automatically while audio is active so spawning probe subprocesses cannot cause dropouts.

---

## Scripts Reference

| Script | Terminal Mode | Purpose |
| :--- | :--- | :--- |
| `setup.bat` | **Normal** (non-admin) or double-click | One-time setup: verifies 64-bit Python 3.12 + Tk, creates `.venv`, installs `requirements.txt`, checks imports, and creates Start Menu & Desktop shortcuts |
| `run.bat` | **Normal** (non-admin) or double-click | Launches Dual Audio Mirror (prefers `.venv`, falls back to `.venv-build`) |
| `test.bat` | **Normal** (non-admin) or double-click | Runs the unit test suite (`unittest`) and source API checks (`scripts\check_source.py`) |
| `build_windows.bat` | **Normal** (non-admin) | Optional: builds a standalone Windows x64 folder + ZIP using PyInstaller in `.venv-build` |
| `build_installer.bat` | **Normal** (non-admin) | Optional: builds `dist\DualAudioMirror-Setup-win-x64.exe` using Inno Setup 6 (per-user install, shortcuts, uninstaller) |
| `build_msix.bat` | **Normal** (non-admin) | Optional: builds `dist\DualAudioMirror-win-x64.msix` for Microsoft Store submission using `MakeAppx.exe` |

*(Only installing a third-party virtual audio driver like VB-CABLE requires **Administrator**.)*

---

## Optional: Building a Portable Windows `.exe` ZIP

If you want to build a standalone executable (no Python required on the target PC), run in a **normal (non-admin)** terminal:

```bat
.\build_windows.bat
```

Outputs:
- `dist\DualAudioMirror\DualAudioMirror.exe`
- `dist\DualAudioMirror-win-x64.zip`

The build script runs static PE/bundle checks and a `--probe-devices` smoke test on the frozen executable before creating the ZIP.

### Building a Windows Installer (`DualAudioMirror-Setup-win-x64.exe`)
1. Install **Inno Setup 6**: `winget install JRSoftware.InnoSetup` (or from [jrsoftware.org/isdl.php](https://jrsoftware.org/isdl.php)).
2. Run in a **normal (non-admin)** terminal:
   ```bat
   .\build_installer.bat
   ```
   *(Pass `--skip-app-build` if `dist\DualAudioMirror\DualAudioMirror.exe` is already built.)*
3. Output: `dist\DualAudioMirror-Setup-win-x64.exe` (per-user install by default, no Admin required, Start Menu & optional Desktop shortcuts, clean Windows Uninstaller).

### Microsoft Store (MSIX) Packaging
Publishing through the **Microsoft Store** is the fastest free way to get **Windows 11 Smart App Control & SmartScreen approval** (Microsoft signs the MSIX package automatically during certification—no separate code-signing certificate needed).

1. Create an individual developer account on [Microsoft Partner Center](https://partner.microsoft.com/) and reserve your app name (`Dual Audio Mirror`).
2. Under **Product management → Product identity**, copy the three exact values into GitHub **Settings → Secrets and variables → Actions → Variables**:
   - `MSIX_IDENTITY_NAME` (Package/Identity/Name)
   - `MSIX_PUBLISHER` (Package/Identity/Publisher, e.g. `CN=XXXXXXXX-XXXX-...`)
   - `MSIX_PUBLISHER_DISPLAY_NAME` (Package/Properties/PublisherDisplayName)
3. Build locally (requires Windows 10/11 SDK `MakeAppx.exe`) or push a `v*` tag to let GitHub Actions build `dist\DualAudioMirror-win-x64.msix`:
   ```bat
   .\build_msix.bat
   ```
   *(Pass `--skip-app-build` if `dist\DualAudioMirror\DualAudioMirror.exe` is already built, or `--stage-only` to validate staging without `MakeAppx.exe`.)*
4. Upload **`DualAudioMirror-win-x64.msix`** directly to Partner Center—**do not self-sign it**, as Microsoft strips existing signatures and signs the package during Store certification.

### Automated GitHub Releases
Pushing a version tag triggers `.github/workflows/release.yml` on `windows-latest` to run tests, build the portable ZIP, source install ZIP, Inno Setup installer, Microsoft Store MSIX package, and `SHA256SUMS.txt`, and attach them to a GitHub Release:

```bat
git tag v0.1.0
git push origin v0.1.0
```

> **SmartScreen / Smart App Control warning:** Locally built `.exe` files are **unsigned**. Windows SmartScreen may show an unrecognized app warning (*More info → Run anyway*), and PCs with **Smart App Control** enabled may block unsigned `.exe` files completely. **Do not disable Smart App Control**—use the recommended `setup.bat` + `run.bat` source setup instead, or sign the `.exe` with a trusted code-signing certificate.

---

## Running Tests & Creating a Clean Source ZIP

- Run all unit tests and API checks:
  ```bat
  .\test.bat
  ```
- Create a clean source ZIP (excludes `.venv`, `.venv-build`, `build`, `dist`, `__pycache__`, and existing `.zip` files):
  ```bat
  .venv\Scripts\python.exe scripts\make_source_zip.py --output DualAudioMirror-install.zip --quickstart
  ```
  Adding `--quickstart` embeds a plain-text `HOW_TO_INSTALL.txt` guide inside the ZIP alongside `setup.bat` and `run.bat`.

---

## Troubleshooting

- **`Could not find 64-bit Python 3.12 with Tcl/Tk`:** Install the 64-bit Windows installer for Python 3.12 from [python.org/downloads](https://www.python.org/downloads/), check **Add python.exe to PATH**, and re-run `setup.bat`.
- **Feedback / echo / invalid route error:** You cannot pick the same playback endpoint as both the `[Loopback]` capture source and an output, nor select the same output device twice.
- **No sound when using VB-CABLE:** Make sure Windows Sound Output is set to **CABLE Input**, **Enable Loopback Streaming** is on in VB-CABLE Control Panel, and Dual Audio Mirror's source is **CABLE Input [Loopback]** (not `CABLE Output`).
- **One device lags behind the other:** Increase **Sync delay** on the faster (wired) output; enable Gaming / Low-Latency Mode on your Bluetooth earbuds if available.
- **Underruns or Drops climbing:** Try stopping and clicking **Start** again, closing heavy CPU background apps, or switching from a muted physical speaker loopback source to VB-CABLE.
- **Device added/removed while running:** Stop playback to let the device list refresh (auto-refresh runs every 5 seconds while idle, or click **Refresh devices**).
- **DRM-protected audio is silent:** Windows WASAPI loopback may exclude protected/DRM streams per [Microsoft's loopback recording docs](https://learn.microsoft.com/en-us/windows/win32/coreaudio/loopback-recording).

---

## Third-Party Notices

See [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md) for upstream credits and license details (`PyAudioWPatch`, `PortAudio`, `PyInstaller`, `pefile`, and `VB-CABLE`).

---

## Code Signing (SignPath Foundation)

> **Current status:** Direct GitHub `.exe` releases (`DualAudioMirror.exe` and `DualAudioMirror-Setup-win-x64.exe`) are currently **unsigned**—SignPath Foundation requires broader public visibility before approving free OSS certificates. The SignPath CI workflow is pre-configured for future re-application. For a signed Windows install trusted by Smart App Control today, use the **Microsoft Store (MSIX)** package above (signed by Microsoft during Store certification).

Free code signing provided by [SignPath.io](https://signpath.io/), certificate by [SignPath Foundation](https://signpath.org/) (once approved). See [CODE_SIGNING_POLICY.md](CODE_SIGNING_POLICY.md) for full details on publisher identity, signed vs. unsigned files, build provenance, and team roles.

### Verifying a Signed Release
```powershell
Get-AuthenticodeSignature .\DualAudioMirror-Setup-win-x64.exe
```
Signed releases report `Status : Valid` with publisher **SignPath Foundation**.

### Maintainer Setup (Enabling Signing in GitHub Actions)
`.github/workflows/release.yml` automatically produces unsigned releases **before** SignPath approval (to satisfy SignPath's "already released" eligibility requirement) and switches to **two-stage signing** (`DualAudioMirror.exe` → `DualAudioMirror-Setup-win-x64.exe`) automatically once these GitHub settings are configured—no workflow edits needed:

1. Push your commits and publish an initial release tag (e.g. `git tag v0.1.0 && git push origin v0.1.0`) so the repo has an existing release.
2. Enable **2FA** on your GitHub account and apply for the free OSS tier at [signpath.org/open-source](https://signpath.org/open-source).
3. Once approved, create a project + release signing policy in SignPath and link the GitHub Actions connector to `thejitha-minindu/DualAudioMirror`.
4. In GitHub **Settings → Secrets and variables → Actions**, add:
   - **Secret:** `SIGNPATH_API_TOKEN`
   - **Variables:** `SIGNPATH_ORGANIZATION_ID`, `SIGNPATH_PROJECT_SLUG`, `SIGNPATH_SIGNING_POLICY_SLUG`
5. Push your next `v*` tag to trigger automated signed builds and release publishing.
