# Personal multi-app AltStore Classic source

This repository generates one AltStore Classic source from official GitHub releases.

## Included as installable apps

- YTKACE (`itzzace/YTKACE`): selects the iOS 17+ IPA asset, excluding the iOS 16 build.
- NeoFreeBird (`NeoFreeBird/app`): selects the sideloaded `.ipa` release asset.
- Regitela (`ichitaso/Regitela`): selects the official `Regitela_*.ipa` release asset.

The workflow downloads each IPA temporarily to read its real Info.plist version/build and signing entitlements, then publishes direct links to the upstream release assets. It does not repackage, sign, or mirror the IPA.

## RyukGram limitation

RyukGram (`faroukbmiled/RyukGram`) is deliberately not listed as a normal installable app in this combined source. Its releases provide tweak payloads (such as DEB/DYLIB/TrollFools files), not a standalone Instagram IPA. The project says Instagram itself cannot be bundled and requires the user to provide their own Instagram IPA, then run its Build sideloaded IPA GitHub Action. It also provides its own one-tap source setup for AltStore/SideStore/Feather/RyukSign.

Use the project's own instructions: https://github.com/faroukbmiled/RyukGram

## Setup

1. Create a **Public** GitHub repository, for example `my-altstore-source`.
2. Upload every file and folder from this template, including `.github/workflows/update-source.yml`.
3. In Settings → Actions → General, enable **Read and write permissions** for workflow permissions.
4. Open Actions → **Update AltStore Source** → **Run workflow** for the first run.
5. Confirm the workflow succeeds and `apps.json` contains the three apps.
6. Add this URL in AltStore Classic → Sources → `+`:

   `https://raw.githubusercontent.com/YOUR_GITHUB_USERNAME/my-altstore-source/main/apps.json`

## Automatic updates

GitHub Actions checks the latest release of each configured repository every six hours. When a new release is published, it downloads the IPA temporarily, reads the app metadata, and updates `apps.json`. The IPA download URLs still point to the original upstream GitHub release.

## Customization

Edit `apps-config.json` to add or remove repositories. Each entry needs:
- `repo`: GitHub owner/repository
- `assetPattern`: regular expression matching exactly one IPA asset in the latest release
- `bundleIdentifier`: expected bundle ID, or `null` to read it from the IPA
- app display metadata and minimum OS version

The workflow intentionally fails without replacing `apps.json` if any configured IPA cannot be found or parsed. This avoids silently publishing a partial or broken source.

## Important notes

- Public repository is required for AltStore to fetch the raw JSON.
- GitHub scheduled workflows can be delayed; run the workflow manually to refresh immediately.
- The `minOSVersion` values are conservative metadata defaults. Check each upstream README for actual feature/OS requirements.
- Regitela requires AltStore Classic or iLoader to preserve its App Group entitlement; its developer explicitly warns that Sideloadly will strip it. Read its README before installing.
- NeoFreeBird documents that Twitter/X attestation may prevent sign-in or posting in modified clients.
- This source only automates discovery and catalog metadata. It does not guarantee that upstream apps work with current services or that AltStore will preserve every entitlement.
