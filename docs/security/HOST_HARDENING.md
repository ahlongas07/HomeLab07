# Host Hardening

## Purpose

This document defines the expected configuration of the platform host and the
procedure that applies it. The repository is the source of truth: the host is
changed only through the steps below, and every step has its pre-checks,
verification and rollback.

The project owner applies each step as `root`. The agent prepares, rehearses
and verifies without holding `root`.

Placeholders used in this document:

| Placeholder | Meaning |
|---|---|
| `<nas>` | Host name or LAN address of the platform host |
| `<operator>` | Unprivileged operator account on the host |
| `<recovery-key>` | Path of the recovery private key on the device that holds it |
| `<paperless-root>` | Paperless data root (`PAPERLESS_ROOT`) |
| `<mariadb-root>` | MariaDB data folder under the platform data root |

Real names, addresses and keys stay in private configuration.

Related Sprint: [Sprint 021 — Host and Container Hardening](../../sprints/SPRINT-021.md).

## SSH (HH-R1)

### Expected State

- Public-key authentication only, for every user.
- `root` keeps SSH access for host administration, with a key only.
- Password and keyboard-interactive authentication are refused for every
  user, `root` included.
- `su -` from the operator session keeps working.
- The settings live in the HomeLab07 drop-in
  `/etc/ssh/sshd_config.d/10-homelab07.conf`; `sshd_config` is never edited.
  sshd keeps the first value it reads for each setting, so the drop-in sorts
  before the distribution drop-ins and must be included before any setting in
  `sshd_config`.

Drop-in content:

```text
# HomeLab07 — SSH authentication (Sprint 021, HH-R1)
# Source of truth: docs/security/HOST_HARDENING.md
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
```

### Pre-checks

Do not apply the change until every pre-check passes.

1. Operator key from each administration device:

   ```sh
   ssh -o PreferredAuthentications=publickey <operator>@<nas> true
   ```

   Returns without asking for a password.

2. `root` key from each administration device:

   ```sh
   ssh -o PreferredAuthentications=publickey root@<nas> true
   ```

   If it fails, install the device's public key for `root`. This is the last
   time the `root` password is used over SSH:

   ```sh
   ssh-copy-id -i ~/.ssh/<device-key>.pub root@<nas>
   ```

   Then repeat the check.

3. Recovery key. Create a second key with a passphrase. Store its private key
   outside the host and outside the daily devices, for example in the password
   manager. Install its public key for `root` and test it:

   ```sh
   ssh-keygen -t ed25519 -C homelab07-recovery -f <recovery-key>
   ssh-copy-id -i <recovery-key>.pub root@<nas>
   ssh -F /dev/null -i <recovery-key> -o IdentitiesOnly=yes \
     -o PreferredAuthentications=publickey root@<nas> true
   ```

   Before deleting the local copy, restore the key from where it is stored
   into a temporary file and repeat the test with it. Password managers can
   drop the final line break, which OpenSSH rejects with `invalid format`, so
   the restored file ends with a newline and has mode `600`, for example
   `{ pbpaste; echo; } > <file> && chmod 600 <file>` on macOS.

4. Physical console. The host runs without a screen or keyboard; confirm that
   a screen and a USB keyboard compatible with its video outputs are available
   to connect temporarily. A local `root` login there is the last resort if
   every key fails, and it still uses the `root` password, so the password
   stays strong and private. The management interface's web shell service
   uses the local login, not SSH, so it remains an emergency path: it stays
   disabled, is enabled from the management interface only to recover, and is
   disabled again afterwards.

5. As `root`, confirm the include order and look for settings that would win
   over the drop-in:

   ```sh
   grep -n -E '^[[:space:]]*(Include|Match|AllowUsers|AllowGroups|DenyUsers|DenyGroups|PermitRootLogin|PasswordAuthentication|KbdInteractiveAuthentication|ChallengeResponseAuthentication|AuthenticationMethods|PubkeyAuthentication)' /etc/ssh/sshd_config
   grep -H -E -i '^[[:space:]]*(PermitRootLogin|PasswordAuthentication|KbdInteractiveAuthentication|AuthenticationMethods)' /etc/ssh/sshd_config.d/*.conf
   ```

   - The first matching line of `sshd_config` is
     `Include /etc/ssh/sshd_config.d/*.conf`.
   - No distribution drop-in sets an authentication setting.
   - Any `AllowUsers` or `AllowGroups` line still admits `root` and
     `<operator>`.
   - Any `Match` block that sets `PasswordAuthentication yes` stops the
     procedure. Report it before going on.

### Apply

Keep one `root` session open until the verification passes. Run as `root`:

```sh
install -m 600 -o root -g root /dev/stdin /etc/ssh/sshd_config.d/10-homelab07.conf <<'EOF'
# HomeLab07 — SSH authentication (Sprint 021, HH-R1)
# Source of truth: docs/security/HOST_HARDENING.md
PubkeyAuthentication yes
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin prohibit-password
EOF
sshd -t && sshd -T | grep -E '^(pubkeyauthentication|passwordauthentication|kbdinteractiveauthentication|permitrootlogin) '
```

Expected `sshd -T` values:

- `pubkeyauthentication yes`
- `passwordauthentication no`
- `kbdinteractiveauthentication no`
- `permitrootlogin without-password` (the name `sshd -T` prints for
  `prohibit-password`)

If `sshd_config` has `Match` blocks, check the effective values for `root`
and `<operator>` as well:

```sh
sshd -T -C user=root,host=<nas>,addr=127.0.0.1 | grep -E '^(passwordauthentication|permitrootlogin) '
```

Only when every value is as expected:

```sh
systemctl reload sshd
```

A reload keeps the open sessions.

### Verification

Run from a new terminal while the `root` session stays open.

| Check | Command | Expected |
|---|---|---|
| HH-01 operator | `ssh -o PreferredAuthentications=publickey <operator>@<nas> true` from each device | Returns without a password prompt |
| HH-01 `root` | `ssh -o PreferredAuthentications=publickey root@<nas> true` from each device | Returns without a password prompt |
| Recovery key | `ssh -i <recovery-key> -o IdentitiesOnly=yes root@<nas> true` | Returns after the key passphrase only |
| HH-02 `root` | `ssh -o PreferredAuthentications=password,keyboard-interactive -o PubkeyAuthentication=no root@<nas>` | `Permission denied (publickey)` with no password prompt |
| HH-02 operator | Same command with `<operator>@<nas>` | `Permission denied (publickey)` with no password prompt |
| Offered methods | `ssh -o PreferredAuthentications=none root@<nas>` | The server lists `publickey` only |
| Privilege change | `su -` from the operator session | Works as before |

Close the open `root` session only after every check passes.

### Rollback

From the open `root` session, or from the physical console:

```sh
rm /etc/ssh/sshd_config.d/10-homelab07.conf
systemctl reload sshd
```

The host returns to its previous authentication behavior. `sshd_config` was
not changed, so nothing else needs to be restored.

## Host Firewall (HH-R2)

### Expected State

- `firewalld` runs on every boot and starts before Docker, so Docker registers
  its bridges with it. The NAS management layer stops and disables
  `firewalld` from its own boot script (`rockstor-pre.service`), so enabling
  `firewalld` has no lasting effect. The HomeLab07 unit
  `homelab07-firewall.service` starts it after that script and before Docker.
- The default zone is `homelab07-lan`. The LAN interface uses it without an
  explicit binding, so the zone also applies if the network manager
  re-registers the interface.
- `homelab07-lan` offers only the host services the LAN uses:

  | Entry | Use |
  |---|---|
  | `ssh` | Administration (key only, see SSH) |
  | `samba` | File sharing, including NetBIOS name service |
  | `mdns` | Service discovery, including HomeKit |
  | `8443/tcp` | NAS management interface |
  | Homebridge UI port | Homebridge UI |
  | Homebridge main bridge port | HomeKit main bridge |
  | Homebridge child bridge port | HomeKit camera child bridge |
  | `52100-52150/tcp` | Homebridge external accessories (cameras), fixed by the `ports` range of the Homebridge configuration |

  Everything else that listens on every interface, such as the management
  layer's internal port `8001` and `rpcbind`, is refused from the LAN.
- Docker bridges (`docker0` and every `br-*`) belong to the shipped `docker`
  zone, which keeps target `ACCEPT` so Docker forwarding, published ports,
  outbound traffic and traffic between containers do not change. Docker adds
  the bridges and its `docker-forwarding` policy itself.
- The policy `hl07-docker-host` (ingress zone `docker`, egress zone
  `HOST`, target `REJECT`; firewalld limits policy names to 18 characters) refuses every connection from a container to the
  host, on the bridge gateway and on the LAN address. Replies to connections
  the host opens are not affected.
- Ports published by Docker are translated before the host input rules, so
  this firewall neither opens nor restricts them; their exposure stays
  governed by the address each one binds to.

Zone and policy files:

```xml
<!-- /etc/firewalld/zones/homelab07-lan.xml -->
<?xml version="1.0" encoding="utf-8"?>
<zone>
  <short>HomeLab07 LAN</short>
  <description>Host services offered to the LAN. Source of truth: docs/security/HOST_HARDENING.md</description>
  <service name="ssh"/>
  <service name="samba"/>
  <service name="mdns"/>
  <port protocol="tcp" port="8443"/>
  <port protocol="tcp" port="<homebridge-ui-port>"/>
  <port protocol="tcp" port="<homebridge-bridge-port>"/>
  <port protocol="tcp" port="<homebridge-child-bridge-port>"/>
  <port protocol="tcp" port="52100-52150"/>
</zone>
```

```xml
<!-- /etc/firewalld/policies/hl07-docker-host.xml -->
<?xml version="1.0" encoding="utf-8"?>
<policy target="REJECT">
  <short>HomeLab07 containers to host</short>
  <description>Containers on Docker bridges cannot open host services. Source of truth: docs/security/HOST_HARDENING.md</description>
  <ingress-zone name="docker"/>
  <egress-zone name="HOST"/>
</policy>
```

### Pre-checks

1. Homebridge port range. In the Homebridge UI JSON configuration editor,
   add at the top level of the configuration:

   ```json
   "ports": { "start": 52100, "end": 52150 }
   ```

   Save and restart Homebridge. Then confirm, as the operator, that every
   Homebridge listener on all interfaces is the UI port, the main bridge
   port, the child bridge port or a port in the range:

   ```sh
   docker exec homelab07-homebridge ss -ltnpH | grep -E 'homebridge|hb-service' | grep -v 127.0.0.1
   ```

   The accessories, the camera snapshots and the live view answer from the
   Home app as before.
2. Record the three Homebridge ports privately; they are the values of the
   zone file. The main bridge port is `bridge.port` and the child bridge port
   is `_bridge.port` of the camera platform in the Homebridge configuration;
   the UI port is the `port` of the `config` platform.
3. Baseline probe, as the operator, from the repository on the host. It
   runs a disposable container from the Caddy image already present, writes
   nothing and removes the container. Before the firewall, every port is
   `open`; that is the exposure this step removes.

   ```sh
   img=$(docker inspect -f '{{.Config.Image}}' homelab07-caddy)
   lan=$(ip -4 route get 1.1.1.1 | awk '{for (i=1;i<NF;i++) if ($i=="src") print $(i+1)}')
   for net in homelab07-proxy homelab07-internal; do
     gw=$(docker network inspect -f '{{(index .IPAM.Config 0).Gateway}}' "$net")
     docker run --rm --network "$net" --entrypoint sh "$img" -c "
       for h in $gw $lan; do for p in 22 139 445 8443 8001; do
         if nc -z -w 2 \$h \$p 2>/dev/null; then r=open; else r=refused; fi
         echo $net \$h \$p \$r
       done; done
       [ $net = homelab07-proxy ] || exit 0
       if nc -z -w 3 1.1.1.1 443; then echo $net outbound ok; else echo $net outbound FAIL; fi"
   done
   ```

   `homelab07-internal` is an internal Docker network: it has no outside
   route, so it never reaches the host LAN address and has no outbound
   check. Its bridge gateway is still reachable before the firewall.
4. Maintenance window: the step may restart Docker, which stops every
   container for one to three minutes.
5. A `root` session stays open during the whole step.

### Stage the Configuration

`firewalld` is still stopped, so these commands change nothing in the running
host. As `root`, with the three Homebridge ports from the pre-checks:

```sh
HB_UI_PORT=<homebridge-ui-port>
HB_BRIDGE_PORT=<homebridge-bridge-port>
HB_CHILD_PORT=<homebridge-child-bridge-port>
install -d -m 750 -o root -g root /etc/firewalld/zones /etc/firewalld/policies
install -m 644 -o root -g root /dev/stdin /etc/firewalld/zones/homelab07-lan.xml <<EOF
<?xml version="1.0" encoding="utf-8"?>
<zone>
  <short>HomeLab07 LAN</short>
  <description>Host services offered to the LAN. Source of truth: docs/security/HOST_HARDENING.md</description>
  <service name="ssh"/>
  <service name="samba"/>
  <service name="mdns"/>
  <port protocol="tcp" port="8443"/>
  <port protocol="tcp" port="${HB_UI_PORT}"/>
  <port protocol="tcp" port="${HB_BRIDGE_PORT}"/>
  <port protocol="tcp" port="${HB_CHILD_PORT}"/>
  <port protocol="tcp" port="52100-52150"/>
</zone>
EOF
install -m 644 -o root -g root /dev/stdin /etc/firewalld/policies/hl07-docker-host.xml <<'EOF'
<?xml version="1.0" encoding="utf-8"?>
<policy target="REJECT">
  <short>HomeLab07 containers to host</short>
  <description>Containers on Docker bridges cannot open host services. Source of truth: docs/security/HOST_HARDENING.md</description>
  <ingress-zone name="docker"/>
  <egress-zone name="HOST"/>
</policy>
EOF
firewall-offline-cmd --set-default-zone=homelab07-lan
firewall-offline-cmd --check-config
firewall-offline-cmd --zone=homelab07-lan --list-all
firewall-offline-cmd --info-policy=hl07-docker-host
```

Expected: `--check-config` reports no error, the zone lists exactly the
services and ports above, and the policy shows ingress `docker`, egress
`HOST` and target `REJECT`.

### Rehearsal

The service is started but not enabled, so a reboot returns the host to its
previous state.

```sh
systemctl start firewalld
firewall-cmd --state
firewall-cmd --get-default-zone
firewall-cmd --get-active-zones
firewall-cmd --get-policies
```

Expected:

- `running` and default zone `homelab07-lan`.
- The LAN interface is in `homelab07-lan`.
- `docker0` and every `br-*` bridge are in `docker`.
- `docker-forwarding` and `hl07-docker-host` are among the policies.

Stop condition: if any Docker bridge appears in `homelab07-lan`, run
`systemctl stop firewalld` and report before going on. The network manager
also lists the Docker bridges as its own devices and can bind them to the
default zone.

If the bridges are in no zone or `docker-forwarding` is missing, Docker did
not register with `firewalld` while it was already running. This is the
expected result the first time, when Docker started before `firewalld`.
Restart Docker and check again:

```sh
systemctl restart docker
firewall-cmd --get-active-zones
firewall-cmd --get-policies
```

After a Docker restart, confirm that every platform container is running
again. Start any container that did not return, without changing it, with
`docker start <container>`; containers with restart policy `no` never return
on their own.

Run the verification below right away, before anything else. Published
ports and outbound traffic are checked first because Docker writes its
rules with the legacy `iptables` backend while `firewalld` uses `nftables`.

### Verification

| Check | How | Expected |
|---|---|---|
| HH-04 published routes | Public routes through Cloudflare, the LAN administration site and Grafana from a LAN device | Answer as before |
| HH-05 outbound | The `outbound` line of the probe (`homelab07-proxy`) | `ok` |
| HH-03 isolation | The probe of the pre-checks: both networks, bridge gateway and host LAN address, ports `22`, `139`, `445`, `8443`, `8001` | Every port `refused` |
| HH-04 host services | NAS management interface (dashboard and live data), file sharing from a LAN device, Homebridge UI, accessories, camera snapshot and live view from the Home app | Work as before |
| HH-04 status | `./operation/status.sh` as the operator | Passes |
| HH-14 rollback | `systemctl stop firewalld`, then the HH-03 probe and `./operation/status.sh` | Probe connects again, status passes; then start the service again and repeat the checks above |

If the NAS management dashboard loses its live data, its browser connection
uses the internal port `8001`; stop the service and report before adding the
port.

### Make Permanent

Only when every rehearsal check passes. Install the boot unit as `root`:

```sh
install -m 644 -o root -g root /dev/stdin /etc/systemd/system/homelab07-firewall.service <<'EOF'
# HomeLab07 — host firewall at boot (Sprint 021, HH-R2)
# Source of truth: docs/security/HOST_HARDENING.md
# The NAS management layer stops and disables firewalld in its boot script,
# so this unit starts firewalld after that script and before Docker.
[Unit]
Description=HomeLab07 host firewall
After=rockstor-pre.service
Before=docker.service

[Service]
Type=oneshot
RemainAfterExit=yes
ExecStart=/usr/bin/systemctl start firewalld.service

[Install]
WantedBy=multi-user.target
EOF
systemctl daemon-reload
systemctl enable homelab07-firewall.service
systemctl is-enabled homelab07-firewall.service
```

`firewalld` itself stays disabled, because the management layer disables it
on every boot anyway.

Then HH-06:

1. `systemctl restart docker`, when `firewalld` is already running. The
   Docker bridges are in `docker` again, HH-03 still refuses and every
   service returns healthy.
2. Reboot the host. After the reboot:

   ```sh
   systemctl is-active homelab07-firewall.service firewalld
   firewall-cmd --get-active-zones
   firewall-cmd --get-policies
   ```

   Both units are `active`, the Docker bridges are in `docker`,
   `docker-forwarding` and `hl07-docker-host` are listed, and the
   verification above passes. Start any container with restart policy `no`
   again.

A rerun of the management layer's boot script, for example during its own
update, stops `firewalld` until the next boot. The host then behaves as
before this step, without an outage; the security audit reports it.

### Rollback

- During the rehearsal: `systemctl stop firewalld`. `firewalld` removes its
  own rule table and the host returns to its previous behavior; Docker's
  rules are not touched.
- After the boot unit is installed:

  ```sh
  systemctl disable homelab07-firewall.service
  systemctl stop firewalld
  rm /etc/systemd/system/homelab07-firewall.service
  systemctl daemon-reload
  ```
- To remove the configuration as well:

  ```sh
  firewall-offline-cmd --set-default-zone=public
  rm /etc/firewalld/zones/homelab07-lan.xml /etc/firewalld/policies/hl07-docker-host.xml
  ```

- The Homebridge `ports` range can stay; removing it returns the external
  accessories to random ports.

## AI Reader Egress (HH-R6)

Related Sprint: [Sprint 024 — Reviewed AI Reading for the Medical Archive](../../sprints/SPRINT-024.md), AR-15.

### Expected State

- The Paperless AI reader joins `homelab07-internal`, which has no route
  outside the NAS, and `homelab07-ai-egress`, a Docker network used only by
  it, with the fixed bridge `br-hl07-ai` and subnet `172.31.240.0/28`
  (`services/paperless-ai-reader/compose.yaml`).
- The policy `hl07-ai-egress` (ingress zone `docker`, egress zone `ANY`,
  priority `-100`, target `CONTINUE`) allows from that subnet only TCP 443 to
  the IPv4 ranges of `services/paperless-ai-reader/provider-ranges.env`, and
  rejects every other destination from it. Its allow rules carry a negative
  rule priority and its reject rule a positive one, because `firewalld`
  otherwise evaluates reject rules before allow rules. Other subnets are not
  matched and continue to the shipped `docker` zone.
- `hl07-docker-host` still rejects connections from the subnet to the host.
- Name resolution goes through Docker's embedded DNS, which the Docker daemon
  forwards from the host: the policy does not restrict it. The owner accepted
  that outbound path as low risk (Sprint 024).

Policy file:

```xml
<!-- /etc/firewalld/policies/hl07-ai-egress.xml -->
<?xml version="1.0" encoding="utf-8"?>
<policy target="CONTINUE" priority="-100">
  <short>HomeLab07 AI reader egress</short>
  <description>The AI reader subnet reaches only the provider API on 443. Source of truth: docs/security/HOST_HARDENING.md</description>
  <ingress-zone name="docker"/>
  <egress-zone name="ANY"/>
  <rule family="ipv4" priority="-10">
    <source address="172.31.240.0/28"/>
    <destination address="160.79.104.0/23"/>
    <port protocol="tcp" port="443"/>
    <accept/>
  </rule>
  <rule family="ipv4" priority="-10">
    <source address="172.31.240.0/28"/>
    <destination address="153.61.224.0/22"/>
    <port protocol="tcp" port="443"/>
    <accept/>
  </rule>
  <rule family="ipv4" priority="10">
    <source address="172.31.240.0/28"/>
    <reject/>
  </rule>
</policy>
```

### Apply

As `root`, before the AI reader starts for the first time. The policy matches
only its subnet, so no running container is affected:

```sh
install -m 644 -o root -g root /dev/stdin /etc/firewalld/policies/hl07-ai-egress.xml <<'EOF'
<?xml version="1.0" encoding="utf-8"?>
<policy target="CONTINUE" priority="-100">
  <short>HomeLab07 AI reader egress</short>
  <description>The AI reader subnet reaches only the provider API on 443. Source of truth: docs/security/HOST_HARDENING.md</description>
  <ingress-zone name="docker"/>
  <egress-zone name="ANY"/>
  <rule family="ipv4" priority="-10">
    <source address="172.31.240.0/28"/>
    <destination address="160.79.104.0/23"/>
    <port protocol="tcp" port="443"/>
    <accept/>
  </rule>
  <rule family="ipv4" priority="-10">
    <source address="172.31.240.0/28"/>
    <destination address="153.61.224.0/22"/>
    <port protocol="tcp" port="443"/>
    <accept/>
  </rule>
  <rule family="ipv4" priority="10">
    <source address="172.31.240.0/28"/>
    <reject/>
  </rule>
</policy>
EOF
firewall-cmd --check-config
firewall-cmd --reload
firewall-cmd --info-policy=hl07-ai-egress
```

Expected: `--check-config` reports no error, and the policy shows ingress
`docker`, egress `ANY`, priority `-100`, target `CONTINUE` and the three
rules above.

### Verification

As the operator, after the AI reader network exists:

```sh
./operation/ai-provider-ranges-check.sh
```

Expected: the API host resolves inside the versioned ranges, and from
`homelab07-ai-egress` the API answers on 443 while another Internet address
is blocked. The security audit runs the same check.

### Rollback

```sh
rm /etc/firewalld/policies/hl07-ai-egress.xml
firewall-cmd --reload
```

Stop the AI reader first: without the policy, its network reaches every
Internet address.

## Host Services and Docker Daemon (HH-R3)

### Expected State

- `rpcbind.socket` and `rpcbind.service` are disabled and inactive; port
  `111` is closed on every interface. The NFS server stays disabled; if it is
  enabled later, it starts `rpcbind` on its own.
- The Docker daemon configuration is left as the NAS management layer
  produces it:

  | File | Owner | Role |
  |---|---|---|
  | `/opt/rockstor/conf/docker-daemon.json` | NAS management layer | The file `dockerd` loads (`--config-file` in `docker.service`) |
  | `/etc/docker/daemon.json` | Docker package | Template the management layer reads when Docker is configured from its interface; it overrides the data root, storage and log settings and keeps the rest |

  Neither file is edited by hand. The management layer rewrites the loaded
  file from the template, and a package update restores the template. A
  change to the daemon settings goes through the management interface.

### Pre-checks

- No enabled unit depends on `rpcbind`:

  ```sh
  systemctl list-dependencies --reverse rpcbind.socket
  systemctl is-enabled nfs-server.service ypbind.service
  ```

  Only `rpcbind.service` and the system targets are listed, and both services
  are `disabled`.
- The running daemon uses the management layer's file:

  ```sh
  ps -o args= -C dockerd
  ```

### Apply

As `root`:

```sh
systemctl disable --now rpcbind.socket rpcbind.service
```

### Verification

| Check | Command | Expected |
|---|---|---|
| HH-07 | `systemctl is-enabled rpcbind.socket rpcbind.service` and `systemctl is-active rpcbind.socket rpcbind.service` | `disabled` and `inactive` for both |
| HH-07 | `ss -tulpn \| grep -E ':111\b'` | No output |
| HH-07 | From another LAN device, a TCP connection to `<nas>` port `111` | Refused or timed out |
| Daemon | `ps -o args= -C dockerd` | `--config-file /opt/rockstor/conf/docker-daemon.json` |

### Rollback

```sh
systemctl enable --now rpcbind.socket rpcbind.service
```

The Docker daemon files are not changed by this step.

## Data Root Permissions (HH-R5)

### Expected State

| Path | Owner | Mode |
|---|---|---|
| `<paperless-root>` and its `consume`, `data`, `export` and `media` folders | The Paperless container user (`PAPERLESS_UID:PAPERLESS_GID`) | `750` |
| `<mariadb-root>` (the MariaDB data folder under the platform data root) | The MariaDB container user (UID `999`) | `750` |

Other host users can no longer list or enter these folders. The containers
keep full access as owners. The platform backup reads `<paperless-root>` as
the operator, which is the same UID as the Paperless container user on the
target host; it does not read `<mariadb-root>`, because MariaDB is backed up
through a logical dump. Only the folder modes change: files and subfolders
keep their modes and owners.

### Pre-checks

As `root`:

```sh
stat -c '%a %u:%g %n' <paperless-root> <paperless-root>/* <mariadb-root>
grep -nE 'path *=' /etc/samba/smb.conf
```

Every folder is owned by its container user, and no file share `path`
points at `<paperless-root>`, `<mariadb-root>` or a parent of them. A share
on one of them would lose access for other users; stop and decide before
continuing.

### Apply

As `root`:

```sh
chmod 750 <paperless-root> <paperless-root>/consume <paperless-root>/data \
  <paperless-root>/export <paperless-root>/media
chmod 750 <mariadb-root>
```

No container restart is needed.

### Verification

| Check | Command | Expected |
|---|---|---|
| HH-11 | `stat -c '%a %u:%g %n'` on the same folders | `750`, owners unchanged |
| HH-11 | Upload a document in Paperless and wait for its processing | The document is stored and searchable |
| HH-11 | `operation/status.sh`, then a recreate of MariaDB and Paperless | Both healthy; their consumers connect |
| HH-13 | `operation/backup-preflight.sh` as the operator | The document state tree is readable |
| Isolation | As a host user other than the owners: `ls <paperless-root> <mariadb-root>` | `Permission denied` |

The NAS management interface can rewrite a share's mode when its access
settings are edited there; after such an edit, repeat the `stat` check above.

### Rollback

```sh
chmod 755 <paperless-root> <paperless-root>/consume <paperless-root>/data \
  <paperless-root>/export <paperless-root>/media
chmod 755 <mariadb-root>
```
