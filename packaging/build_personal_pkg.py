#!/usr/bin/env python3
"""Build the private, self-contained macOS Span Relay installer.

The personal installer embeds a version-pinned third-party VPN core. Do not
publish the resulting package or commit the extracted core without the
required distribution permission.
"""

from __future__ import annotations

import argparse
import hashlib
import os
import plistlib
import shutil
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
VENDOR_VERSION = "1.6.5"
EXPECTED_CORE_SHA256 = (
    "92cab2d91bc6539007252ac5db14b8368d8a48c03d33bd740acf6e704c45622d"
)
HELPER_LABEL = "com.spanrelay.vpn.helper"


def run(*command: str) -> str:
    completed = subprocess.run(
        command,
        check=True,
        capture_output=True,
        text=True,
    )
    return completed.stdout.strip()


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def app_version(app: Path) -> str:
    with (app / "Contents" / "Info.plist").open("rb") as handle:
        return str(plistlib.load(handle).get("CFBundleShortVersionString") or "")


def main() -> int:
    parser = argparse.ArgumentParser()
    vendor_source = parser.add_mutually_exclusive_group(required=True)
    vendor_source.add_argument(
        "--vendor-pkg",
        type=Path,
        help="Official 蓝海加速 1.6.5 macOS package",
    )
    vendor_source.add_argument(
        "--core",
        type=Path,
        help="Already extracted pinned LanHaiJiaSu-core binary",
    )
    parser.add_argument(
        "--app",
        default=ROOT / "dist" / "Span Relay.app",
        type=Path,
        help="Signed Span Relay.app produced by PyInstaller",
    )
    parser.add_argument(
        "--output",
        type=Path,
        help="Destination personal PKG",
    )
    args = parser.parse_args()

    project_version = str(
        (ROOT / "codex_model_manager" / "__init__.py")
        .read_text(encoding="utf-8")
        .split('__version__ = "', 1)[1]
        .split('"', 1)[0]
    )
    app = args.app.resolve()
    vendor_pkg = (
        args.vendor_pkg.expanduser().resolve()
        if args.vendor_pkg is not None
        else None
    )
    output = (
        args.output
        if args.output is not None
        else ROOT
        / "dist"
        / f"Span Relay-{project_version}-personal-macOS-arm64.pkg"
    ).resolve()
    if app_version(app) != project_version:
        raise SystemExit("Span Relay.app version does not match project version")
    if vendor_pkg is not None and not vendor_pkg.is_file():
        raise SystemExit("Official vendor package not found")
    if output.exists():
        raise SystemExit(f"Refusing to overwrite existing package: {output}")
    invite_code = os.environ.get(
        "SPAN_RELAY_LANHAI_INVITE_CODE", ""
    ).strip()
    if not invite_code or len(invite_code) > 80 or any(
        not (character.isalnum() or character in "_-")
        for character in invite_code
    ):
        raise SystemExit(
            "Set SPAN_RELAY_LANHAI_INVITE_CODE for the private build"
        )

    with tempfile.TemporaryDirectory(prefix="span-relay-personal-") as temp:
        temp_root = Path(temp)
        if args.core is not None:
            core = args.core.expanduser().resolve()
            vendor_app = None
        else:
            expanded = temp_root / "vendor"
            run("pkgutil", "--expand-full", str(vendor_pkg), str(expanded))
            vendor_app = (
                expanded
                / "com.sivro.mac.sf023af80.pkg.pkg"
                / "Payload"
                / "Applications"
                / "蓝海加速.app"
            )
            core = vendor_app / "Contents" / "MacOS" / "LanHaiJiaSu-core"
        if vendor_app is not None and app_version(vendor_app) != VENDOR_VERSION:
            raise SystemExit("Vendor package is not the pinned 1.6.5 build")
        if sha256(core) != EXPECTED_CORE_SHA256:
            raise SystemExit("Vendor core hash does not match the pinned build")
        run("codesign", "--verify", "--strict", str(core))

        payload = temp_root / "root"
        installed_app = payload / "Applications" / "Span Relay.app"
        installed_app.parent.mkdir(parents=True)
        run(
            "ditto",
            "--norsrc",
            str(app),
            str(installed_app),
        )
        helper_dir = (
            payload
            / "Library"
            / "Application Support"
            / "Span Relay"
            / "VPN"
        )
        helper_dir.mkdir(parents=True)
        shutil.copyfile(core, helper_dir / core.name)
        (helper_dir / "VERSION").write_text(
            VENDOR_VERSION + "\n", encoding="utf-8"
        )
        (helper_dir / "invite-code.txt").write_text(
            invite_code + "\n", encoding="utf-8"
        )
        daemon_dir = payload / "Library" / "LaunchDaemons"
        daemon_dir.mkdir(parents=True)
        shutil.copyfile(
            ROOT
            / "packaging"
            / "personal_vpn"
            / f"{HELPER_LABEL}.plist",
            daemon_dir / f"{HELPER_LABEL}.plist",
        )
        (helper_dir / core.name).chmod(0o755)
        (helper_dir / "VERSION").chmod(0o644)
        (helper_dir / "invite-code.txt").chmod(0o644)
        (daemon_dir / f"{HELPER_LABEL}.plist").chmod(0o644)
        run("codesign", "--verify", "--deep", "--strict", str(installed_app))

        output.parent.mkdir(parents=True, exist_ok=True)
        run(
            "pkgbuild",
            "--root",
            str(payload),
            "--scripts",
            str(ROOT / "packaging" / "personal_vpn" / "scripts"),
            "--identifier",
            "com.spanrelay.desktop.personal",
            "--version",
            project_version,
            "--install-location",
            "/",
            str(output),
        )

    print(output)
    print(f"sha256={sha256(output)}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
