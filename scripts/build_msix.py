#!/usr/bin/env python3
"""Stage and package Dual Audio Mirror as an x64 MSIX for Microsoft Store submission."""

from __future__ import annotations

import argparse
import os
import re
import shutil
import subprocess
import sys
import xml.etree.ElementTree as ET
import zipfile
from pathlib import Path
from typing import Optional
from xml.sax.saxutils import escape


ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

MSIX_ASSETS = (
    "StoreLogo.png",
    "Square44x44Logo.png",
    "Square150x150Logo.png",
    "Wide310x150Logo.png",
    "SplashScreen.png",
)
EXCLUDED_BUNDLE_FILES = {"bundle-report.txt"}


def _default_version() -> str:
    try:
        from dual_audio_mirror import __version__

        return __version__
    except Exception:
        return "0.1.0"


def normalize_msix_version(version: str) -> str:
    """Convert a 3- or 4-part version string to Store-compatible X.Y.Z.0."""
    cleaned = version.strip()
    if cleaned.startswith(("v", "V")):
        cleaned = cleaned[1:]
    match = re.fullmatch(r"(\d+)\.(\d+)\.(\d+)(?:\.(\d+))?", cleaned)
    if not match:
        raise ValueError(
            f"Invalid version {version!r}; expected X.Y.Z or X.Y.Z.0 numeric format."
        )
    parts = [int(match.group(1)), int(match.group(2)), int(match.group(3))]
    for part in parts:
        if not (0 <= part <= 65535):
            raise ValueError(f"Version component out of MSIX range (0-65535): {part}")
    # Microsoft Store requires the 4th (revision) component to be 0.
    return f"{parts[0]}.{parts[1]}.{parts[2]}.0"


def render_manifest(
    template_text: str,
    identity_name: str,
    publisher: str,
    publisher_display_name: str,
    version: str,
) -> str:
    """Fill AppxManifest.xml placeholders with XML-escaped values and validate XML."""
    normalized_version = normalize_msix_version(version)
    replacements = {
        "{{IDENTITY_NAME}}": escape(identity_name.strip(), {'"': "&quot;"}),
        "{{PUBLISHER}}": escape(publisher.strip(), {'"': "&quot;"}),
        "{{PUBLISHER_DISPLAY_NAME}}": escape(
            publisher_display_name.strip(), {'"': "&quot;"}
        ),
        "{{VERSION}}": normalized_version,
    }
    rendered = template_text
    for placeholder, value in replacements.items():
        if placeholder not in rendered:
            raise ValueError(f"Manifest template is missing placeholder {placeholder}")
        rendered = rendered.replace(placeholder, value)

    # Validate well-formed XML before writing to disk.
    ET.fromstring(rendered.encode("utf-8"))
    return rendered


def stage_msix(
    bundle_dir: Path,
    assets_dir: Path,
    template_path: Path,
    staging_dir: Path,
    identity_name: str,
    publisher: str,
    publisher_display_name: str,
    version: str,
) -> Path:
    """Copy the frozen bundle, MSIX assets, and rendered AppxManifest.xml into staging_dir."""
    if not bundle_dir.is_dir():
        raise FileNotFoundError(f"Bundle directory does not exist: {bundle_dir}")
    if not (bundle_dir / "DualAudioMirror.exe").is_file():
        raise FileNotFoundError(
            f"Missing DualAudioMirror.exe in bundle directory: {bundle_dir}"
        )
    if not template_path.is_file():
        raise FileNotFoundError(f"Manifest template not found: {template_path}")

    for asset in MSIX_ASSETS:
        asset_path = assets_dir / asset
        if not asset_path.is_file():
            raise FileNotFoundError(f"Missing MSIX visual asset: {asset_path}")

    rendered_manifest = render_manifest(
        template_path.read_text(encoding="utf-8"),
        identity_name=identity_name,
        publisher=publisher,
        publisher_display_name=publisher_display_name,
        version=version,
    )

    if staging_dir.exists():
        shutil.rmtree(staging_dir)
    staging_dir.mkdir(parents=True, exist_ok=True)

    for src in bundle_dir.rglob("*"):
        rel = src.relative_to(bundle_dir)
        if src.is_dir():
            (staging_dir / rel).mkdir(parents=True, exist_ok=True)
            continue
        if rel.name.casefold() in EXCLUDED_BUNDLE_FILES and len(rel.parts) == 1:
            continue
        dst = staging_dir / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)

    staged_assets = staging_dir / "Assets"
    staged_assets.mkdir(parents=True, exist_ok=True)
    for asset in MSIX_ASSETS:
        shutil.copy2(assets_dir / asset, staged_assets / asset)

    manifest_path = staging_dir / "AppxManifest.xml"
    manifest_path.write_text(rendered_manifest, encoding="utf-8")

    if not (staging_dir / "DualAudioMirror.exe").is_file():
        raise RuntimeError("Staging verification failed: DualAudioMirror.exe missing.")
    for asset in MSIX_ASSETS:
        if not (staged_assets / asset).is_file():
            raise RuntimeError(f"Staging verification failed: Assets\\{asset} missing.")

    return manifest_path


def _version_tuple(name: str) -> tuple[int, ...]:
    nums = re.findall(r"\d+", name)
    return tuple(int(n) for n in nums)


def find_makeappx() -> Optional[Path]:
    """Locate MakeAppx.exe from PATH or Windows 10/11 SDK installations."""
    on_path = shutil.which("MakeAppx.exe") or shutil.which("makeappx")
    if on_path:
        return Path(on_path)

    candidates: list[Path] = []
    for root_str in (
        os.environ.get("ProgramFiles(x86)", r"C:\Program Files (x86)"),
        os.environ.get("ProgramFiles", r"C:\Program Files"),
    ):
        kits_bin = Path(root_str) / "Windows Kits" / "10" / "bin"
        if not kits_bin.is_dir():
            continue
        for entry in kits_bin.iterdir():
            if not entry.is_dir() or not entry.name.startswith("10.0."):
                continue
            tool = entry / "x64" / "MakeAppx.exe"
            if tool.is_file():
                candidates.append(tool)
    if not candidates:
        return None
    candidates.sort(key=lambda p: _version_tuple(p.parents[1].name), reverse=True)
    return candidates[0]


def verify_msix(msix_path: Path) -> None:
    """Verify the generated MSIX archive integrity and required entries."""
    with zipfile.ZipFile(msix_path, "r") as archive:
        bad = archive.testzip()
        if bad:
            raise RuntimeError(f"MSIX ZIP integrity check failed at {bad}")
        names = {name.replace("\\", "/") for name in archive.namelist()}
    for required in ("AppxManifest.xml", "DualAudioMirror.exe"):
        if required not in names:
            raise RuntimeError(f"MSIX archive is missing required entry: {required}")


def main(argv: Optional[list[str]] = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--bundle",
        type=Path,
        default=ROOT / "dist" / "DualAudioMirror",
        help="PyInstaller onedir bundle directory",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "dist" / "DualAudioMirror-win-x64.msix",
        help="Output MSIX path",
    )
    parser.add_argument(
        "--staging",
        type=Path,
        default=ROOT / "build" / "msix-staging",
        help="Temporary MSIX staging directory",
    )
    parser.add_argument(
        "--assets",
        type=Path,
        default=ROOT / "assets" / "msix",
        help="Directory containing MSIX visual asset PNGs",
    )
    parser.add_argument(
        "--template",
        type=Path,
        default=ROOT / "msix" / "AppxManifest.xml.template",
        help="Path to AppxManifest.xml.template",
    )
    parser.add_argument(
        "--identity-name",
        default=os.environ.get("MSIX_IDENTITY_NAME") or "ThejithaMinindu.DualAudioMirror",
        help="Microsoft Partner Center Package/Identity/Name",
    )
    parser.add_argument(
        "--publisher",
        default=os.environ.get("MSIX_PUBLISHER") or "CN=DualAudioMirror",
        help="Microsoft Partner Center Package/Identity/Publisher",
    )
    parser.add_argument(
        "--publisher-display-name",
        default=os.environ.get("MSIX_PUBLISHER_DISPLAY_NAME") or "Thejitha Wijayanayake",
        help="Microsoft Partner Center Package/Properties/PublisherDisplayName",
    )
    parser.add_argument(
        "--version",
        default=_default_version(),
        help="Application version (converted to X.Y.Z.0)",
    )
    parser.add_argument(
        "--stage-only",
        action="store_true",
        help="Stage and validate AppxManifest.xml without running MakeAppx.exe",
    )
    args = parser.parse_args(argv)

    manifest_path = stage_msix(
        bundle_dir=args.bundle,
        assets_dir=args.assets,
        template_path=args.template,
        staging_dir=args.staging,
        identity_name=args.identity_name,
        publisher=args.publisher,
        publisher_display_name=args.publisher_display_name,
        version=args.version,
    )
    print(f"Staged MSIX layout at {args.staging} (manifest: {manifest_path.name})")

    if args.stage_only:
        return 0

    makeappx = find_makeappx()
    if makeappx is None:
        print(
            "[ERROR] MakeAppx.exe was not found.\n"
            "Install the Windows 10/11 SDK (winget install Microsoft.WindowsSDK.10.0.26100)\n"
            "or run with --stage-only to validate staging without packaging.",
            file=sys.stderr,
        )
        return 1

    args.output.parent.mkdir(parents=True, exist_ok=True)
    cmd = [
        str(makeappx),
        "pack",
        "/o",
        "/d",
        str(args.staging),
        "/p",
        str(args.output),
    ]
    print(f"Running: {' '.join(cmd)}")
    completed = subprocess.run(cmd, check=False)
    if completed.returncode != 0:
        print(
            f"[ERROR] MakeAppx.exe failed with exit code {completed.returncode}.",
            file=sys.stderr,
        )
        return completed.returncode

    verify_msix(args.output)
    print(f"Created and verified MSIX package: {args.output}")
    print(
        "NOTE: Upload this unsigned MSIX directly to Microsoft Partner Center. "
        "Do NOT self-sign it for Microsoft Store submission; Microsoft signs it during certification."
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
