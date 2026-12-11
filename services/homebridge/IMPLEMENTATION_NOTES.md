# Homebridge Implementation Notes

Record sanitized target-host evidence here during Sprint 008. Never record
real paths, addresses, names, HomeKit identities, pairing PINs, credentials,
camera URLs or backup contents.

## Required Evidence

- Current container image ID and target-architecture repository digest.
- Homebridge, Homebridge UI, Node.js and FFmpeg versions.
- Installed plugin versions, installation model and child-bridge inventory.
- Effective runtime user, storage ownership, mounts and listening ports.
- Host firewall, router, VLAN and mDNS boundary behavior.
- Approved-network access and unapproved-network denial.
- Preserved primary and child-bridge identities.
- Accessory, automation, snapshot and streaming validation.
- Container recreation, disposable restore and rollback validation.
- Confirmation that production and restored identities never advertised
  simultaneously.

## Image And Runtime Inventory

Target-host discovery and immutable image validation completed. The deployed
runtime uses Homebridge `2.2.1`; the exact target-architecture digest remains
in protected private configuration. Mutable tags are rejected by the storage
checker and are not used by the deployed Compose runtime.

## Plugin Recovery Model

The active camera runtime uses
`@homebridge-plugins/homebridge-camera-ffmpeg` `4.1.0` and the preserved camera
child bridge. Plugin state is protected with the complete `/homebridge`
recovery boundary. An incompatible unused camera plugin was removed through a
reviewed manual change after confirming that it did not provide the active
camera integrations. Automatic plugin changes remain prohibited.

## Security Boundary Evidence

Approved-LAN access and negative access tests from unapproved and external
networks completed successfully. No public DNS, reverse proxy, tunnel, UPnP or
router port forwarding exposes Homebridge.

## Recovery And Rollback Evidence

Container recreation, backup, disposable restore and rollback completed with
the same bridges, accessories, camera integrations and representative
automations. Production and restored instances did not advertise the same
HomeKit identity simultaneously.

## Target-Host Acceptance

Target-host acceptance completed on 2026-07-27.

- Homebridge and its camera child bridge started successfully.
- Existing accessories and representative automations remained operational.
- Camera snapshots and live streaming succeeded through the active Camera
  FFmpeg plugin.
- State survived container recreation and controlled restore.
- LAN isolation and absence of direct public exposure were validated.
- The previous container remained stopped and available for rollback during
  acceptance.

No sensitive or environment-specific value is retained in this evidence.

## Image Update Review (2026-10-22)

Reviewed with the other platform security updates; **deferred** by the
project owner until a stable image ships Node.js 24.22.1 or later.

- Running image: official stable `2026-07-20` (Ubuntu 24.04, Node.js 24.18.0,
  Homebridge UI 5.27.0). Homebridge core 2.2.1 and the camera plugin 4.1.0
  live in the persistent `/homebridge` root and do not change with the image.
- No upstream advisory exists for Homebridge, Homebridge UI, the Docker image
  or the camera plugin. The scan's critical findings are kernel headers
  (`linux-libc-dev`), not applicable to a container.
- The relevant risk is Node.js: the July 2026 security release (24.18.1) and
  the October 2026 security release (24.22.1, published 2026-10-20) are not in
  the running image. Homebridge is LAN-only, which limits exposure.
- Latest stable image `2026-10-16`
  (`sha256:d2370beb6a0208d3f20f869288bc070b5cc34d86b52a5872311ce2bcff02a670`)
  ships Node.js 24.22.0, Homebridge UI 5.29.0 and FFmpeg for Homebridge
  v2.2.2: it covers the July release but not the October one, and adds
  `python3-pip`, whose vendored libraries are flagged but unused at runtime.
  Updating twice in a short period was judged worse than waiting for one
  update.

Resume when a stable `homebridge/homebridge` date tag lists NodeJS 24.22.1 or
later in its release notes. The digest is set privately in `HOMEBRIDGE_IMAGE`;
pre-pull the image, create the recovery point with Homebridge stopped, then
recreate it and validate bridges, cameras and automations as described in the
README. Updating Homebridge core (2.2.1 → 2.3.x) in the persistent root is a
separate reviewed change.

## Image Update (2026-11-09)

The resume condition is met: the stable `2026-11-02` image ships Node.js
24.22.2. Approved by the project owner as an image update only.

| | Current | Target |
|---|---|---|
| Stable tag | `2026-07-20` | `2026-11-02` |
| amd64 digest | `sha256:c5f3c164d528b797e8855bf5511b594f56a6bda7d2d198c69a4cfab6ffa08e31` | `sha256:4bf8e33221bb143de2e1c9e9c42762dc4b465c286425bd3e77f8df82bfd35fcd` |
| Base | Ubuntu 24.04.4 | Ubuntu 24.04.5 |
| Node.js | 24.18.0 | 24.22.2 |
| Homebridge UI | 5.27.0 | 5.30.0 |
| FFmpeg for Homebridge | 8.0 | 8.0 |

The camera plugin 4.1.0 stays in the persistent `/homebridge` root.
Homebridge core is not frozen by the persistent root: on first start of a new
image date tag, the image entrypoint rewrites the `homebridge` dependency in
`/homebridge/package.json` to the version bundled with that image and
reinstalls it. This update therefore also moved Homebridge core from 2.2.1 to
2.5.0 (HAP 2.3.0).

Candidate scan with the pinned scanner: fixable findings move from 0 critical
and 7 high to 0 critical and 9 high. The OpenSSL (`3.0.13-0ubuntu3.16`) and
brotli fixes are included; the four added high findings are the libraries
vendored by `pip` in the pipx shared environment, unused at runtime, as
anticipated in the 2026-10-22 review. Detailed results stay in the private
review.

Target result (2026-11-09, recreated at 15:29 UTC, about one minute of
downtime):

- [x] Recovery point: the platform backup of 2026-11-05, chosen by the
      project owner instead of a new one.
- [x] Baseline inventory recorded before the stop; the private image pin was
      changed with a dated copy of the previous file.
- [x] `operation/homebridge-storage-check.sh` passes with the new image.
- [x] Runtime `homebridge/homebridge@sha256:4bf8e332…`, healthy, no restarts;
      host network, not privileged, only `/homebridge` writable.
- [x] Node.js 24.22.2, Homebridge UI 5.30.0, Homebridge core 2.5.0; the
      primary bridge and the camera child bridge start with their existing
      identities and every camera accessory is published.
- [x] Owner checks confirmed by the project owner on 2026-11-09: controllers
      discover and control representative accessories, snapshots and live
      view work, and automations continue without re-pairing.

## Image Update (2026-12-02)

Approved by the project owner as an image update only, after the platform
scan of 2026-12-02. The stable `2026-11-30` image moves Node.js to the 26
line; the `legacy` variant keeps Node.js 24 but bundles Homebridge core
1.11.4, a downgrade from 2.5.0, so it was not considered.

| | Current | Target |
|---|---|---|
| Stable tag | `2026-11-02` | `2026-11-30` |
| amd64 digest | `sha256:4bf8e33221bb143de2e1c9e9c42762dc4b465c286425bd3e77f8df82bfd35fcd` | `sha256:8cbf22277c112db7cd761ca31b3a936413c482bd7d81ecfdf026120f59c0dc0b` |
| Base | Ubuntu 24.04.5 | Ubuntu 24.04.5 |
| Node.js | 24.22.2 | 26.13.1 |
| Homebridge UI | 5.30.0 | 5.30.2 |
| Homebridge core | 2.5.0 | 2.5.1 (HAP 2.3.1) |
| FFmpeg for Homebridge | 2.2.2 | 2.2.2 |

The image manifest was read on 2026-12-02. As in the previous update, the
entrypoint rewrites the `homebridge` dependency in `/homebridge/package.json`
to the bundled core on first start of the new date tag.

Candidate scan with the pinned scanner: fixable findings move from 39
critical and 672 high to 0 critical and 1 high (`setuptools` in the pipx
shared environment, unused at runtime). Detailed results stay in the private
review.

Compatibility: Homebridge core 2.5 declares Node.js `^22.12.0 || ^24 || ^26`.
The camera plugin 4.1.0 declares `^20 || ^22 || ^24` and has no native
modules. Rehearsal on 2026-12-02 with a copy of the persistent root on an
isolated Docker network: the plugin loaded with Homebridge's engine warning,
the primary bridge and the camera child bridge started with their existing
identities and every camera accessory was published; no errors or restarts,
UI `200`. The copy, container and network were removed afterwards. The
engine warning is expected until the plugin declares Node.js 26.

Rollback restores the previous private image pin; the persistent root keeps
working with core 2.5.0, which the entrypoint reinstalls for the older date
tag.

Target result (2026-12-02, recreated at 14:58 UTC, about 30 seconds of
downtime). Detailed evidence remains in the private evidence location.

- [x] Recovery point: platform backup completed successfully at 14:43 UTC.
- [x] Baseline inventory recorded before the change; the private image pin
      was changed with a dated copy of the previous file.
- [x] `operation/homebridge-storage-check.sh` passes with the new image.
- [x] Runtime `homebridge/homebridge@sha256:8cbf2227…`, healthy, no
      restarts; host network, not privileged.
- [x] Node.js 26.13.1, Homebridge core 2.5.1; the camera plugin loads with
      the expected engine warning, the primary bridge and the camera child
      bridge start with their existing identities and every camera accessory
      is published; platform status passes.
- [x] Owner checks confirmed by the project owner on 2026-12-02: the
      accessories work from the Home app without re-pairing; the mDNS
      coexistence warning has no visible effect.

## Image Update (2026-12-11)

Reviewed on 2026-12-11 as an image update only. The stable `2026-12-11` image
changes Node.js and the Ubuntu packages; Homebridge core, the UI and FFmpeg
are unchanged, so the persistent root is not rewritten.

| | Current | Target |
|---|---|---|
| Stable tag | `2026-11-30` | `2026-12-11` |
| amd64 digest | `sha256:8cbf22277c112db7cd761ca31b3a936413c482bd7d81ecfdf026120f59c0dc0b` | `sha256:d5174f8854ba3fc086ba04f6d51febb229626e874c1be9122bcc01e2b066aa0b` |
| Node.js | 26.13.1 | 26.15.0 |
| Homebridge core, UI, FFmpeg | 2.5.1, 5.30.2, 2.2.2 | 2.5.1, 5.30.2, 2.2.2 |

Fixable high findings move from 15 to 0 (`glibc`, `dbus` and `locales`). The
image pin is private: the project owner changes `HOMEBRIDGE_IMAGE` with a
dated copy of the previous file, and rollback restores it.

Target result (2026-12-11, recreated at 15:34 UTC):

- [x] Recovery point: platform backup completed successfully at 15:19 UTC.
- [x] The private image pin was changed with a dated copy of the previous
      file; `operation/homebridge-storage-check.sh` passes with the new image.
- [x] Runtime `homebridge/homebridge@sha256:d5174f88…`, healthy, no
      restarts; host network, not privileged; Node.js 26.15.0.
- [x] The entrypoint kept Homebridge core 2.5.1 in the persistent root; the
      primary bridge and the camera child bridge start on their previous
      ports and every camera is published in `52100-52150`.
- [x] Owner check confirmed by the project owner on 2026-12-11: the
      accessories work from the Home app.
