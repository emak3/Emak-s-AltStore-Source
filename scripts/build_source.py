
#!/usr/bin/env python3
from __future__ import annotations

import datetime as dt
import json
import os
import plistlib
import re
import subprocess
import tempfile
import urllib.request
import zipfile
from pathlib import Path


CONFIG = json.loads(
    Path("apps-config.json").read_text(encoding="utf-8")
)

TOKEN = os.environ.get("GITHUB_TOKEN", "")


def get_json(url):
    headers = {
        "Accept": "application/vnd.github+json",
        "User-Agent": "personal-altstore-source-builder",
        "X-GitHub-Api-Version": "2022-11-28",
    }

    if TOKEN:
        headers["Authorization"] = f"Bearer {TOKEN}"

    req = urllib.request.Request(url, headers=headers)

    with urllib.request.urlopen(req, timeout=60) as r:
        return json.load(r)


def download(url, path):
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "personal-altstore-source-builder"
        }
    )

    with urllib.request.urlopen(req, timeout=180) as r:
        with path.open("wb") as f:
            while True:
                chunk = r.read(1024 * 1024)

                if not chunk:
                    break

                f.write(chunk)


def main_app_info(ipa_path):
    with zipfile.ZipFile(ipa_path) as z:
        plist_paths = [
            n for n in z.namelist()
            if re.fullmatch(
                r"Payload/[^/]+\.app/Info\.plist",
                n
            )
        ]

        if len(plist_paths) != 1:
            raise RuntimeError(
                f"Expected one main Info.plist, found {plist_paths}"
            )

        info = plistlib.loads(z.read(plist_paths[0]))

    return info, plist_paths[0]


def extract_app_icon(ipa_path, app_id):
    """
    Extract the largest available PNG app icon from an IPA.
    Save it to icons/ and return its raw GitHub URL.
    """

    with zipfile.ZipFile(ipa_path) as z:
        names = set(z.namelist())

        plist_paths = [
            n for n in names
            if re.fullmatch(
                r"Payload/[^/]+\.app/Info\.plist",
                n
            )
        ]

        if len(plist_paths) != 1:
            raise RuntimeError(
                f"{app_id}: could not locate main Info.plist"
            )

        plist_path = plist_paths[0]
        app_prefix = plist_path.rsplit("/", 1)[0] + "/"

        info = plistlib.loads(z.read(plist_path))

        icon_names = []

        # Modern iPhone / iPad icon definitions
        for key in ("CFBundleIcons", "CFBundleIcons~ipad"):
            icon_info = info.get(key, {})

            if not isinstance(icon_info, dict):
                continue

            primary = icon_info.get(
                "CFBundlePrimaryIcon",
                {}
            )

            if not isinstance(primary, dict):
                continue

            files = primary.get("CFBundleIconFiles", [])

            if isinstance(files, list):
                icon_names.extend(files)

        # Legacy icon definitions
        legacy_files = info.get("CFBundleIconFiles", [])

        if isinstance(legacy_files, list):
            icon_names.extend(legacy_files)

        legacy_file = info.get("CFBundleIconFile")

        if isinstance(legacy_file, str):
            icon_names.append(legacy_file)

        # Remove duplicates
        icon_names = list(dict.fromkeys(
            name for name in icon_names
            if isinstance(name, str) and name
        ))

        png_candidates = []
        checked_paths = set()

        for icon_name in icon_names:
            filenames = [icon_name]

            if not icon_name.lower().endswith(".png"):
                filenames.append(icon_name + ".png")

            for filename in filenames:
                path = app_prefix + filename

                if path in checked_paths:
                    continue

                checked_paths.add(path)

                if path not in names:
                    continue

                data = z.read(path)

                # Verify PNG signature
                if not data.startswith(b"\x89PNG\r\n\x1a\n"):
                    continue

                if len(data) < 24:
                    continue

                # PNG dimensions
                width = int.from_bytes(data[16:20], "big")
                height = int.from_bytes(data[20:24], "big")

                if width <= 0 or height <= 0:
                    continue

                png_candidates.append(
                    (width * height, data, filename)
                )

        if not png_candidates:
            raise RuntimeError(
                f"{app_id}: no standalone PNG icon found in IPA. "
                "The icon may exist only in Assets.car."
            )

        # Select the highest-resolution icon
        png_candidates.sort(
            key=lambda item: item[0],
            reverse=True
        )

        _, icon_data, selected_name = png_candidates[0]

    # Save icon
    icons_dir = Path("icons")
    icons_dir.mkdir(parents=True, exist_ok=True)

    safe_id = re.sub(
        r"[^a-zA-Z0-9_-]",
        "_",
        app_id
    )

    icon_path = icons_dir / f"{safe_id}.png"
    icon_path.write_bytes(icon_data)

    repository = os.environ.get(
        "GITHUB_REPOSITORY",
        ""
    )

    branch = os.environ.get(
        "GITHUB_REF_NAME",
        "main"
    )

    if not repository:
        raise RuntimeError(
            "GITHUB_REPOSITORY environment variable is missing"
        )

    icon_url = (
        "https://raw.githubusercontent.com/"
        f"{repository}/{branch}/icons/{safe_id}.png"
    )

    print(
        f"Extracted icon for {app_id}: "
        f"{selected_name}"
    )

    return icon_url


def entitlements_for(app_path):
    p = subprocess.run(
        [
            "codesign",
            "-d",
            "--entitlements",
            ":-",
            str(app_path)
        ],
        capture_output=True,
        check=False
    )

    raw = p.stdout + b"\n" + p.stderr

    starts = [
        i for i in (
            raw.find(b"<?xml"),
            raw.find(b"bplist00")
        )
        if i >= 0
    ]

    if not starts:
        return {}

    raw = raw[min(starts):]

    if raw.startswith(b"<?xml"):
        end = raw.find(b"</plist>")

        if end >= 0:
            raw = raw[:end + len(b"</plist>")]

    try:
        value = plistlib.loads(raw)

        return value if isinstance(value, dict) else {}

    except Exception:
        return {}


def collect_permissions(ipa_path):
    entitlements = set()
    privacy = {}

    with tempfile.TemporaryDirectory() as td:
        with zipfile.ZipFile(ipa_path) as z:
            z.extractall(td)

        payload = Path(td) / "Payload"
        apps = list(payload.glob("*.app"))

        if len(apps) != 1:
            raise RuntimeError(
                "Could not locate a unique app bundle in IPA"
            )

        main = apps[0]

        bundles = (
            [main]
            + list(main.rglob("*.appex"))
            + [
                p for p in main.rglob("*.app")
                if p != main
            ]
        )

        for bundle in bundles:
            info_path = bundle / "Info.plist"

            if info_path.exists():
                try:
                    info = plistlib.loads(
                        info_path.read_bytes()
                    )

                    for k, v in info.items():
                        if (
                            isinstance(k, str)
                            and k.startswith("NS")
                            and k.endswith("UsageDescription")
                            and isinstance(v, str)
                        ):
                            privacy[k] = v

                except Exception:
                    pass

            entitlements.update(
                entitlements_for(bundle).keys()
            )

    entitlements.discard("application-identifier")
    entitlements.discard(
        "com.apple.developer.team-identifier"
    )

    return {
        "entitlements": sorted(entitlements),
        "privacy": dict(sorted(privacy.items()))
    }


def build_app(entry):
    repo = entry["repo"]

    release = get_json(
        f"https://api.github.com/repos/{repo}/releases/latest"
    )

    assets = release.get("assets", [])

    pattern = re.compile(entry["assetPattern"])

    candidates = [
        a for a in assets
        if pattern.fullmatch(a.get("name", ""))
    ]

    if len(candidates) != 1:
        names = [
            a.get("name", "")
            for a in assets
        ]

        raise RuntimeError(
            f'{entry["name"]}: expected exactly one IPA '
            f'matching {entry["assetPattern"]}; '
            f'found {[a.get("name") for a in candidates]}. '
            f"Release assets: {names}"
        )

    asset = candidates[0]

    with tempfile.TemporaryDirectory() as td:
        ipa_path = Path(td) / asset["name"]

        download(
            asset["browser_download_url"],
            ipa_path
        )

        info, _ = main_app_info(ipa_path)

        bundle_id = info.get("CFBundleIdentifier")
        expected = entry.get("bundleIdentifier")

        if expected and bundle_id != expected:
            raise RuntimeError(
                f'{entry["name"]}: IPA bundle ID '
                f'{bundle_id!r}, expected {expected!r}'
            )

        if not bundle_id:
            raise RuntimeError(
                f'{entry["name"]}: IPA has no CFBundleIdentifier'
            )

        version = str(
            info.get("CFBundleShortVersionString", "")
        ).strip()

        build = str(
            info.get("CFBundleVersion", "")
        ).strip()

        minimum_os = str(
            info.get("MinimumOSVersion")
            or entry["minOSVersion"]
        )

        if not version or not build:
            raise RuntimeError(
                f'{entry["name"]}: IPA is missing version/build metadata'
            )

        # Extract the actual app icon from the IPA
        icon_url = extract_app_icon(
            ipa_path,
            entry["id"]
        )

        # Read app permissions
        permissions = collect_permissions(ipa_path)

        published = (
            release.get("published_at")
            or release.get("created_at")
        )

        date = (
            dt.datetime.fromisoformat(
                published.replace("Z", "+00:00")
            ).date().isoformat()
            if published
            else dt.date.today().isoformat()
        )

        changelog = (
            release.get("body") or ""
        ).strip()

        if len(changelog) > 3500:
            changelog = changelog[:3497] + "..."

        return {
            "name": entry["name"],
            "iconURL": icon_url,
            "bundleIdentifier": bundle_id,
            "developerName": entry["developerName"],
            "subtitle": entry["subtitle"],
            "localizedDescription": entry["description"],
            "category": (
                "utilities"
                if entry["id"] == "regitela"
                else "entertainment"
            ),
            "versions": [
                {
                    "version": version,
                    "buildVersion": build,
                    "date": date,
                    "localizedDescription": (
                        changelog
                        or (
                            "Updated from official release "
                            f'{release.get("tag_name", "")}.'
                        )
                    ),
                    "downloadURL": asset["browser_download_url"],
                    "size": int(
                        asset.get(
                            "size",
                            ipa_path.stat().st_size
                        )
                    ),
                    "minOSVersion": minimum_os
                }
            ],
            "appPermissions": permissions
        }


def main():
    built = []
    errors = []

    for entry in CONFIG["apps"]:
        try:
            app = build_app(entry)

            built.append(app)

            print(
                f'OK: {entry["name"]} '
                f'{app["versions"][0]["version"]} '
                f'({app["bundleIdentifier"]})'
            )

        except Exception as e:
            errors.append(
                f'{entry["name"]}: {e}'
            )

            print(
                f'ERROR: {entry["name"]}: {e}'
            )

    # Do not overwrite the existing source if any app fails.
    if errors:
        raise SystemExit(
            "Source generation failed; "
            "existing apps.json was left unchanged:\n"
            + "\n".join(errors)
        )

    source = CONFIG["source"]

    result = {
        **source,
        "featuredApps": [
            a["bundleIdentifier"]
            for a in built
        ],
        "apps": built,
        "news": []
    }

    Path("apps.json").write_text(
        json.dumps(
            result,
            ensure_ascii=False,
            indent=2
        ) + "\n",
        encoding="utf-8"
    )

    print(
        f"Updated apps.json with {len(built)} apps."
    )


if __name__ == "__main__":
    main()
