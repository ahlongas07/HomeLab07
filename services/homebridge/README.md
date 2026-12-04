# Homebridge

## Purpose

Homebridge provides the Sprint 008 LAN-only HomeKit integration service while
preserving the existing bridge identity, child bridges, accessories, camera
integrations and representative automations.

## Responsibilities

- Advertise the approved HomeKit bridges through mDNS and HAP.
- Preserve pairing identity and cached accessory state under `/homebridge`.
- Run the Homebridge UI, plugins and packaged FFmpeg runtime.
- Consume approved local camera streams and snapshot endpoints.

Homebridge does not own cameras, LAN infrastructure, Rockstor, public DNS,
reverse proxy publication or the platform lifecycle.

## Technology

| Capability | Selection |
|---|---|
| Application | Official `homebridge/homebridge` image by sha256 digest |
| Network | Host networking, limited architectural exception |
| State | One NAS-backed `/homebridge` persistent root |
| Lifecycle | HomeLab07 Operation Layer |
| Publication | Approved LANs only; no public publication |

The exact image digest and complete component inventory must be captured from
the validated target runtime before cutover.

## Directory Structure

```text
services/homebridge/
├── .env.example
├── IMPLEMENTATION_NOTES.md
├── README.md
└── compose.yaml
```

Private state is mounted as one recovery boundary:

```text
${HOMEBRIDGE_DATA_ROOT} -> /homebridge
```

At minimum it contains `config.json`, `persist/`, `accessories/`, UI state and
plugin state. Its contents are sensitive and must never enter Git or captured
validation evidence.

## Configuration

Create the private environment file on the target host:

```bash
cp services/homebridge/.env.example \
  ../HomeLab07.private/env/homebridge.env
```

Set `HOMEBRIDGE_IMAGE` to the official target-architecture repository digest
of the currently validated runtime. Set the canonical NAS-backed state path
and actual UI port privately. Mutable tags and placeholder digests are
rejected by the storage checker.

Do not edit `config.json`, install plugins or reset pairing state as part of
repository adoption.

The Homebridge configuration fixes the ports of external accessories, such as
the cameras published by the camera child bridge, to the range
`52100-52150` (`"ports": { "start": 52100, "end": 52150 }` at the top level).
The host firewall opens only that range, the UI port, the main bridge port and
the child bridge port; see `docs/security/HOST_HARDENING.md`. A new child
bridge or external accessory takes its port from the range.

## Deployment

Before cutover:

1. Freeze image and plugin changes.
2. Inventory Homebridge, UI, Node.js, FFmpeg and every plugin version.
3. Record the current image ID, digest, mounts, effective user and listeners.
4. Stop Homebridge and create a consistent storage recovery point.
5. Restart the baseline and validate it before proceeding.
6. Stop the baseline and confirm that its container no longer owns the state
   path or advertises the HomeKit identity.
7. Run `./operation/homebridge-storage-check.sh`.
8. Render Compose without starting another instance.

The storage checker validates write access with a short-lived, networkless
container using the approved image's effective runtime user. It does not start
Homebridge or advertise a HomeKit identity. The shell operator does not need
direct write access to application state. A stopped legacy container may
retain the same mount for rollback; only running containers are treated as
conflicting writers and advertisers.

Controlled cutover:

```bash
./operation/compose.sh homebridge config
./operation/compose.sh homebridge config --images
./operation/start.sh homebridge
```

Never start the HomeLab07 definition while another runtime advertises the same
HomeKit identity. Do not use `pull` during cutover; the approved digest must
already be available and rollback-capable.

## Validation

```bash
./operation/compose.sh homebridge ps
./operation/compose.sh homebridge logs --tail=150
docker port homelab07-homebridge
docker inspect homelab07-homebridge \
  --format '{{.HostConfig.NetworkMode}} {{.HostConfig.Privileged}} {{.Config.User}}'
docker inspect homelab07-homebridge \
  --format '{{range .Mounts}}{{println .Destination .RW}}{{end}}'
```

Acceptance requires:

1. The UI works from every approved LAN.
2. UI access is denied from guest, visitor and unapproved IoT networks.
3. Controllers and home hubs discover and control representative accessories.
4. The primary bridge and camera child bridge retain their identities.
5. Snapshots, live view and two representative concurrent streams work.
6. Representative automations continue without re-pairing.
7. No proxy host, public DNS, tunnel, UPnP or router forwarding exists.
8. Direct external access to UI and HAP endpoints fails.
9. Container recreation preserves complete state with the same image.
10. A disposable restore reproduces the same runtime without simultaneous
    advertisement of the production identity.

## Backup

Stop Homebridge cleanly before creating a storage-level recovery point of the
complete persistent root. Protect the matching repository revision, private
configuration, image digest and version inventory with the state backup.

Container recreation alone is not a backup or disaster-recovery test.

Sprint 010 captures the complete stopped-state root through
`./operation/backup.sh`. A disposable restore must remain isolated from the
production HomeKit network.

## Restore

1. Keep production Homebridge stopped.
2. Restore the matching repository revision and private configuration.
3. Restore the complete persistent root, including plugin and UI state.
4. Confirm that no runtime advertises the same bridge identity.
5. Start the approved immutable image through the operation layer.
6. Validate identities, accessories, cameras and automations without
   re-pairing.
7. Stop the restored runtime before returning production to service.

A new Homebridge identity is not an acceptable restore.

## Security

- Host networking is approved only for this Homebridge container.
- Docker cannot enforce the LAN boundary; host, router, VLAN and firewall
  policies must deny unapproved networks.
- The host firewall zone for the LAN allows only the Homebridge UI, main
  bridge, child bridge and external accessory ports (Sprint 021).
- No Compose ports, Docker networks, Docker socket or privileged mode exist.
- The UI remains authenticated and LAN-only.
- Camera endpoints, credentials, HomeKit PINs and state remain private.
- Plugin installation, removal and upgrades are reviewed maintenance changes.
- Remote Apple Home control through a home hub is not direct Homebridge
  publication.

Container baseline (Sprint 021):

- The image runs its init and Homebridge as root (`--allow-root`) and every
  file under the state path is owned by root, so the container stays root
  but with `cap_drop: ALL`, no `cap_add` and `no-new-privileges`. Root without
  capabilities cannot bypass file permissions, load modules or change host
  networking; this is recorded with `EXC-HB-HOST`.
- `ENABLE_AVAHI: "0"`: the image's own `avahi-daemon` and `dbus-daemon` do not
  start. HomeKit advertising uses the `bonjour-hap` advertiser inside
  Homebridge, and the host already runs its own mDNS responder. With avahi
  enabled, `dbus-daemon` cannot create its socket without further
  capabilities. At start the image setup still tries to change the owner of
  the unused avahi and dbus runtime directories and logs `Operation not
  permitted`, which is expected.
- `mem_limit: 1536m` and `pids_limit: 512`. Observed usage on the target host
  is about `200 MiB` and `46` processes and threads at idle; each live camera
  view adds an `ffmpeg` process.

## Related Sprint

See `sprints/SPRINT-008.md` and `sprints/SPRINT-021.md`.
