# Keycloak / Nextcloud OIDC PoC Runbook

## Preconditions

1. Create and restore-test a current recovery point.
2. Confirm the existing Nextcloud administrator can log in locally.
3. Deploy Keycloak and validate its health and discovery endpoint.
4. Create the `homelab07` realm and a named emergency administrator.

## Keycloak client

Create an OpenID Connect client for Nextcloud with:

- client authentication enabled;
- standard authorization-code flow enabled;
- direct access grants disabled;
- redirect URI `https://<collaboration-domain>/apps/user_oidc/code`;
- web origin restricted to the collaboration origin;
- scopes `openid`, `profile` and `email`.

Store the client secret only in private configuration. Use a dedicated PoC
group and users; do not attach global mandatory policies.

## Nextcloud consumer

Install and enable the supported `user_oidc` application with `occ`. Register
the provider using Keycloak's issuer:

```text
https://<identity-domain>/realms/homelab07
```

Keep password login enabled. Do not enable automatic account provisioning or
group synchronization until returned claims have been reviewed.

## Acceptance tests

1. Local Nextcloud administrator login still succeeds.
2. An authorized PoC user authenticates through Keycloak and returns safely.
3. Logout completes without a redirect loop.
4. An unauthorized user is rejected.
5. WebDAV/application-password behavior is recorded.
6. Disabling `user_oidc` restores local-only authentication.

## Rollback

Disable `user_oidc`, remove the Keycloak Proxy Host if necessary and stop
Keycloak. Preserve the database until evidence and rollback are accepted.

## Target-host acceptance

Acceptance completed on 2026-08-06 with sanitized evidence:

- `quay.io/keycloak/keycloak:26.7.0` was healthy with runtime image ID
  `sha256:60e153026e8f53ee2c3877b23aa664a6fb24ea99c57085b40cbb77ca2be01e3d`;
- the reproducible service definition now pins the reviewed OCI index digest
  `sha256:0f198be292568439d700cdbfb893e69a6009bb43a94a06a945b1d3d506c76b13`;
- `docker port homelab07-keycloak` returned no host mappings;
- realm discovery and Nextcloud OIDC login/logout succeeded;
- local emergency access remained available;
- Paperless-ngx authenticated through Keycloak with OTP and accepted
  just-in-time creation of non-administrator users;
- a consistent encrypted recovery point passed Restic integrity checks;
- a disposable restore recovered 75,891 entries (2.171 GiB), validated two
  artifacts and one database dump, and did not start services or modify
  production paths.

Jellyfin remains locally authenticated. A third-party SSO plugin was reviewed
and rejected because its support, client coverage and account-permission risks
were not justified by the platform requirement.

## Security Update 26.7.0 → 26.7.5

Approved on 2026-10-22 as a patch update within the 26.7 minor line; no
configuration change.

| | Previous | Target |
|---|---|---|
| Tag | `quay.io/keycloak/keycloak:26.7.0` | `quay.io/keycloak/keycloak:26.7.5` |
| Index digest | `sha256:0f198be292568439d700cdbfb893e69a6009bb43a94a06a945b1d3d506c76b13` | `sha256:37dbaf6f0722c9ec246335f36e1ef8b2e6cb960f7c27e0d8c615121a3d475a85` |
| amd64 manifest | — | `sha256:6529db34610ce6328824218dce3bbe55c4ba4757bc5c8a09b5a4c746e28b6e9d` |
| arm64 manifest | — | `sha256:e301e41716af5db8261488ae16c4ef77bb5e9bcdcf981685570929e0cb8f3905` |
| Upstream release | 2026-07-09 | 2026-09-30, latest 26.7 patch |

Digests were read from Quay on 2026-10-22.

Upstream advisories affecting 26.7.0 and fixed within 26.7:
GHSA-4gv3-mc9p-5wqc (critical, account takeover through the reset-credentials
flow; fixed in 26.7.2), GHSA-xpwp-2pcm-8xq3 (high, replay protection bypass;
26.7.4), and GHSA-2888-g6qc-w4mj, GHSA-95rm-h7g9-rhcf, GHSA-fgq2-hxm5-8xg2,
GHSA-f8m4-v488-rmrm, GHSA-95cx-vmr5-3cmr, GHSA-hmr6-pxx9-552p and
GHSA-3692-rrj9-24qw (26.7.1). 26.7.5 adds further fixes listed in its release
notes. Applicability on 2026-10-22: password reset and self-registration are
disabled in every realm and no external identity provider is configured, which
reduces the critical and SAML broker issues; the remaining issues were
treated as applicable. 26.8 adds no further security fix and was not chosen.

Recovery artifacts: the platform recovery point taken earlier the same day
(MariaDB dump including the Keycloak database) and a full realm export taken
immediately before the upgrade with a disposable 26.7.0 container
(`export --users realm_file --cache=local`) into the private evidence
location. The export contains users and client secrets and never enters Git.

Target result (2026-10-22, update at 20:42 UTC, about 40 seconds without
login). Detailed evidence remains in the private evidence location.

- [x] Runtime `quay.io/keycloak/keycloak:26.7.5@sha256:37dbaf6f…`, healthy,
      no restarts; Liquibase database update without errors. Startup
      warnings are the default deprecated-feature notice and an empty-query
      notice from the MariaDB driver.
- [x] Discovery answers for every realm, locally and through Cloudflare; the
      admin console answers.
- [x] The login page reached from Nextcloud serves the custom `homelab07`
      theme and the login form.
- [x] Nextcloud and Paperless-ngx redirect to Keycloak; the project owner
      completed a login with OTP. The application on the second realm also
      authenticates through Keycloak.
- [x] NPM access audit passes.
- [x] Security scan compared with the last 26.7.0 run on the private share:
      no new finding; the only remaining critical finding is in the base
      image CA bundle without a published fix. Accepted.

## Security Update 26.7.5 → 26.8.2

Approved on 2026-11-09 as a minor upgrade without configuration change. The
26.7 line ends at 26.7.5 (2026-09-30), so later security fixes are available
only in 26.8.

| | Previous | Target |
|---|---|---|
| Tag | `quay.io/keycloak/keycloak:26.7.5` | `quay.io/keycloak/keycloak:26.8.2` |
| Index digest | `sha256:37dbaf6f0722c9ec246335f36e1ef8b2e6cb960f7c27e0d8c615121a3d475a85` | `sha256:723b1d6e254c0fc96d5cffec860c7e0744d6a3277822b865bb538cf891575e41` |
| amd64 manifest | `sha256:6529db34610ce6328824218dce3bbe55c4ba4757bc5c8a09b5a4c746e28b6e9d` | `sha256:c126f032d43b941ed7c5ccca7d6571596d8eab84d748afd7c86989e48ef07b8f` |
| arm64 manifest | `sha256:e301e41716af5db8261488ae16c4ef77bb5e9bcdcf981685570929e0cb8f3905` | `sha256:22f1cf60e26bed1808e45b838ddeac962075818fe97e0858b542308d2b91e83e` |
| Upstream release | 2026-09-30 | 2026-11-05; image rebuilt 2026-11-09 (`26.8.2-1`) |
| Runtime | OpenJDK 21.0.12 | OpenJDK 21.0.13, Quarkus 3.40 |

Digests were read from Quay on 2026-11-09.

Security fixes since 26.7.5 that apply to this deployment include a 2FA setup
enforcement bypass (CVE-2026-94218), conditional OTP trusting skip headers
(CVE-2026-96445), a stored XSS on the login page (CVE-2026-107889), session
takeover through an injected `id_token_hint` (CVE-2026-107124), the
login-failure upsert on MariaDB (CVE-2026-112201), unauthenticated theme cache
disk exhaustion (CVE-2026-110932) and the bundled Brotli decoder
(CVE-2026-111497). Fixes for identity brokering, organizations, Kerberos,
SAML, CIBA, UMA and token exchange do not apply: no identity provider,
organization, SAML client or user federation is configured.

Upgrading guide review for 26.8: the breaking changes concern identity
provider mappers and logout, X509 user authentication, Authorization Services
URI matching, view-only client secrets and disabled clients in the audience,
none of which this deployment uses. Notable changes that apply: login
failures are stored in the database by default, refresh token expiration is
capped by the user session idle timeout, the offline session table gains a
column and rebuilt indexes, and the SCIM API and client secret rotation are
enabled by default.

Candidate checks before the pin reaches the NAS:

- Scan with the pinned scanner: critical findings with an available fix drop
  from 1 to 0 and high findings with a fix from 9 to 1 (`guava`, fixed
  upstream after this image). Detailed results stay in the private review.
- Rehearsal on an isolated internal network with a disposable MariaDB loaded
  from a single-transaction dump of the production Keycloak database: the
  26.8.2 container migrated the model to 26.8.0 without errors and became
  ready; the new offline session column exists; discovery answers for all
  three realms; the `homelab07` login page renders with its theme stylesheet
  and login form, as it does on 26.7.5; the SCIM endpoint returns `404`
  without credentials. JGroups join attempts to the production node recorded
  in the copied database timed out as intended, because the network is
  internal. The dump, containers and network were removed afterwards.

The schema migration is not reversible by changing the pin: rollback restores
the Keycloak database from the pre-upgrade recovery point before starting
26.7.5 again.

Recovery artifact: a single-transaction dump of the Keycloak database taken
immediately before the upgrade into the private backup boundary (mode
`0600`), chosen by the project owner instead of a full platform backup. It
contains users and client secrets and never enters Git.

Target result (2026-11-09, update at 16:10 UTC, about 45 seconds without
login). Detailed evidence remains in the private evidence location.

- [x] Runtime `quay.io/keycloak/keycloak:26.8.2@sha256:723b1d6e…`, healthy,
      no restarts, no host port; the model migrated to 26.8.0 and 26.8.2 with
      no error in the log.
- [x] Discovery answers for every realm through Cloudflare with the expected
      issuer; the admin console answers; plain HTTP redirects with `308`.
- [x] The `homelab07` login page serves the custom theme and the login form.
- [x] The SCIM endpoint returns `404` without credentials.
- [x] Nextcloud redirects its OIDC login to Keycloak.
- [x] Security audit without required-control failures; platform status
      passes.
- [x] Owner checks confirmed by the project owner on 2026-11-09: login with
      OTP to Nextcloud and Paperless-ngx, and the application on the second
      realm.

## Security Update 26.8.2 image rebuild (Java4Shell)

Approved on 2026-11-19 as a digest-only update: the Keycloak version stays at
26.8.2, so no model migration runs and no configuration changes.

| | Previous | Target |
|---|---|---|
| Tag | `26.8.2` (rebuild `26.8.2-1`, 2026-11-09) | `26.8.2` (rebuild `26.8.2-3`, 2026-11-19) |
| Index digest | `sha256:723b1d6e254c0fc96d5cffec860c7e0744d6a3277822b865bb538cf891575e41` | `sha256:7e66a96e4739239070aeaf72e4c5decf0f7f682cfc725b9f7ea2b336eaba38b3` |
| amd64 manifest | `sha256:c126f032d43b941ed7c5ccca7d6571596d8eab84d748afd7c86989e48ef07b8f` | `sha256:75b5c435a83b530caba5923922f93d47b2e3f8b4ad9e79200581122996653e55` |
| arm64 manifest | `sha256:22f1cf60e26bed1808e45b838ddeac962075818fe97e0858b542308d2b91e83e` | `sha256:694f168ad7d7e4f6bfd95b228d14dcd5d0a8300b2aba8a6d95dcfc848c8aa92b` |
| Runtime | Red Hat OpenJDK 21.0.13+9 (`java-21-openjdk-21.0.13.0.9-1.2.el9`) | Red Hat OpenJDK 21.0.13.1+2 (`java-21-openjdk-21.0.13.1.2-1.2.el9`) |

Digests were read from Quay and the runtime from `java -version` and the JDK
`release` file inside each image on 2026-11-19.

The rebuild carries the Red Hat OpenJDK update for CVE-2026-114938
(Java4Shell, remote code execution through the Base64 intrinsic) published in
RHSA-2026:100567 (RHEL 8 and 9) and RHSA-2026:100568 (RHEL 10). The platform
host CPU has no AVX-512, which the flaw requires, so the previous image was
not exploitable here; the update removes the dependency on that hardware
condition.

Candidate scan with the pinned scanner: findings are identical between both
images. The scanner database still reports the JDK CVEs without a fix because
it had not yet ingested the Red Hat advisories on 2026-11-19; the installed
package is the fixed build. The high finding with an available fix remains
`guava` (unchanged since 26.8.2), and the remaining high findings without a
fix are in the base image `sqlite-libs`.

Rollback restores the previous digest; no database recovery is required
because the Keycloak version is unchanged.

Target result (2026-11-19, update at 13:55 UTC, about 30 seconds without
login). Detailed evidence remains in the private evidence location.

- [x] Runtime `quay.io/keycloak/keycloak:26.8.2@sha256:7e66a96e…`, healthy,
      no restarts; `java -version` reports 21.0.13.1; Keycloak started in
      6.6 s with no model migration and every readiness check `UP`.
- [x] Discovery answers for the `homelab07` and `master` realms; the
      `homelab07` login page serves the theme stylesheets; `/admin` on the
      public route answers `403`.
- [x] Nextcloud redirects its OIDC login to Keycloak (`303`).
- [x] Security audit without required-control failures; platform status
      passes.

## Image Rebuild 26.8.2-4 (2026-12-11)

Reviewed on 2026-12-11 as a digest-only update: the Keycloak version stays at
26.8.2, so no model migration runs and no configuration changes.

| | Current | Target |
|---|---|---|
| Tag | `26.8.2` (rebuild `26.8.2-3`, 2026-11-19) | `26.8.2` (rebuild `26.8.2-4`, 2026-12-07) |
| Index digest | `sha256:7e66a96e4739239070aeaf72e4c5decf0f7f682cfc725b9f7ea2b336eaba38b3` | `sha256:b12c63c23040beff917078db3d32acfefae21383dc96362cd4b47dd7a9e3ec43` |
| amd64 manifest | `sha256:75b5c435…` | `sha256:410dba713cf9941eb26caf66ab3e382d7a5600b478906f476345503432cfaa51` |
| Runtime | OpenJDK 21.0.13.1 | OpenJDK 21.0.13.1 |

Fixable high findings move from 7 to 4: the base image `sqlite-libs` is
fixed; `guava` and `glibc` remain. The Keycloak library set (351 JARs) is the
same. Rollback restores the previous digest without database recovery.

Target result (2026-12-11, recreated at 15:14 UTC):

- [x] Runtime `quay.io/keycloak/keycloak:26.8.2@sha256:b12c63c2…`, healthy,
      no restarts; Keycloak started in 7.1 s without a model migration.
- [x] Discovery answers for the `homelab07` and `master` realms; Nextcloud
      redirects its OIDC login to Keycloak (`303`).
- [x] Security audit without required-control failures; platform status
      passes.

## Security Update 26.8.2 → 26.8.3 (2026-12-15)

Reviewed on 2026-12-15 after the image review of that day, as a patch
release without configuration change.

| | Current | Target |
|---|---|---|
| Tag | `26.8.2` (rebuild `26.8.2-4`, 2026-12-07) | `26.8.3` (`26.8.3-0`, 2026-12-15) |
| Index digest | `sha256:b12c63c23040beff917078db3d32acfefae21383dc96362cd4b47dd7a9e3ec43` | `sha256:d4b6ba7b426d96b94d4b47d631d6eaa435c86a4857785491522aec92c51bc222` |
| amd64 manifest | `sha256:410dba713cf9941eb26caf66ab3e382d7a5600b478906f476345503432cfaa51` | `sha256:95de2c5998d1992acdaea863aa4c71054cce7ee2e07db80936c8785564308c4e` |
| arm64 manifest | — | `sha256:9d684225c9a4be28edc14739cf6f087c447de8a731e7cf7b651829b7200a346b` |
| Runtime | OpenJDK 21.0.13.1, Quarkus 3.40 | OpenJDK 21.0.13.1, Quarkus 3.40.2 |

Security fixes that apply to this deployment include required OTP
enrollment bypassed by a locale update (CVE-2026-114438), one HOTP code
reused by concurrent logins (CVE-2026-118030), required actions bypassed
through `kc_action` (CVE-2026-118959), an essential `acr` bypassed on an
active session (CVE-2026-97176), the SCIM user listing without per-user view
authorization (CVE-2026-116470), a forged authorization code detaching
another client's session (CVE-2026-119605), and the MariaDB JDBC driver and
`asm` libraries. Fixes for SAML brokering, CIBA, UMA, fine-grained admin
permissions and JWT authorization grants do not apply: no identity provider,
SAML client or delegated administrator is configured.

Upgrading guide review for 26.8.3: the breaking changes limit the size of
pushed authorization, device authorization and CIBA parameters; no client of
this deployment uses them. The release has a model migration: every realm
moves to 26.8.3 and each `aes-generated` key provider gains the size of its
existing secret, so the keys are kept. The changes to the 26.8.0 database
changelog only adjust preconditions of index drops that already ran.

With the pinned scanner and the vulnerability database of 2026-12-15, high
findings move from 3 to 1: `glibc` and `guava` are fixed.

Rehearsed on 2026-12-15 on the target host, in a network without Internet
access, with a single-transaction dump of the production Keycloak database
in a disposable MariaDB of the production image:

- [x] Keycloak 26.8.3 started in 7.1 s, migrated `homelab07`, `juanchoai` and
      `master` from 26.8.2 to 26.8.3 and was ready after 36 s, with no error
      in the log.
- [x] The three `aes-generated` key providers gained their secret size.
- [x] Discovery answers for the three realms with the expected issuer; the
      `homelab07` login page renders with its theme and login form; the
      SCIM endpoint returns `404` without credentials.
- [x] Memory 629 MiB of 1.5 GiB after start.

The dump, containers, volume and network were removed afterwards.

The model migration is not reversible by changing the pin: rollback restores
the Keycloak database from a dump taken just before the update, then starts
26.8.2 again.

Target result (2026-12-15, recreated at 19:18 UTC, about 45 seconds without
login), after a single-transaction dump of the Keycloak database taken just
before the update into a private location (mode `0600`):

- [x] Runtime `quay.io/keycloak/keycloak:26.8.3@sha256:d4b6ba7b…`, healthy,
      no restarts; Keycloak started in 6.7 s and migrated `homelab07`,
      `juanchoai` and `master` to 26.8.3 with no error in the log; memory
      597 MiB of 1.5 GiB.
- [x] Discovery answers for the three realms through the public route with
      the expected issuer; the `homelab07` login page serves the theme and
      the login form; `/admin` on the public route answers `403`; plain HTTP
      redirects with `308`; the SCIM endpoint returns `404` without
      credentials.
- [x] Nextcloud redirects its OIDC login to Keycloak (`303`).
- [x] Security audit without required-control failures; platform status
      passes.
- [x] Owner checks confirmed by the project owner on 2026-12-15: login with
      OTP to Nextcloud and Paperless-ngx.
