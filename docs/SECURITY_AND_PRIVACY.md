# Security and privacy

Use SharedRoom on a **trusted reachable LAN**. HTTP is plaintext. Native TLS is
available as explicit configuration groundwork, but trusted HTTPS has not been
deployed or verified on the owner's clients. No domain, certificate or client-trust
setup is available yet. SharedRoom does not provide end-to-end encryption,
authenticated real-world identities, or malware scanning. A room code does not
protect plaintext traffic from a hostile router or network observer.

## Access boundaries

- Eight-character codes use `secrets`, exclude confusing characters, and change at
  every process start. Host admin tokens are separate 32-byte random URL-safe values.
  Comparisons use constant-time fixed-size hashes. Initial private terminal display
  is intentional; tokens/codes are never written to logs/config/URLs/QR/source.
- Five failed credential attempts per address in a 60-second window cause 429.
  The bounded limiter keeps at most 2048 address entries. This is modest protection,
  not a distributed attack defense; LAN peers may share an address behind a proxy.
- Cookie IDs are random, server-revocable, HttpOnly, SameSite=Lax, Path=/, with a
  bounded lifetime. Secure is set only for an actual HTTPS request. Normal HTTP
  cookies can be observed on an untrusted network. Inactivity expiry is two hours;
  cookie lifetime also limits each login to that interval. Polling is session activity.
- At most 1000 sessions are kept in memory. Restart forgets all sessions. Rotation
  revokes guests and changes the code; host sessions remain.
  There is no scheduled rotation or separate absolute server-session lifetime.
  A download already streaming is not interrupted by rotation; later requests fail.
- Every host operation requires a host session **and actual loopback peer address**.
  Host login also requires the terminal token. LAN users cannot become host using
  the guest code. Uvicorn proxy-header handling is disabled; forwarded-for spoofing
  does not grant loopback authority. Always use the supplied CLI, not a reverse proxy.
- State changes require a custom same-origin request marker and, after login, CSRF.
  Origin and Fetch Metadata checks reject browser cross-site mutations. No CORS
  permissions are enabled. The custom marker also protects credential-entry endpoints
  against ordinary cross-site form posts when Origin is absent.
- The Host allowlist includes loopback, the invited local IPv4 addresses, and the configured
  TLS hostname. Extra legitimate local hostnames can be configured explicitly. It rejects arbitrary
  domains to reduce DNS rebinding. Address changes require restart.

## File and browser safety

Opaque IDs select files; client names never form storage paths. Uploaded content
is never exposed through StaticFiles. Downloads force attachment, octet-stream,
and nosniff, including HTML/SVG/script files. UI names/labels use textContent.
The same-origin CSP disallows external scripts/styles, frames, objects, and base
injection. No remote fonts, analytics, telemetry, or runtime external requests exist.
The app still cannot promise that a user-selected downloaded file is safe to open.

Incoming body count, per-file count, storage byte/count quotas, finite concurrent
uploads, disk headroom, bounded sessions, and paginated lists limit resource use.
The multipart spool is bounded by the ingress cap before parsing can fill disk.
Cancellation/disconnect closes spool handles, removes unfinished atomic writes,
and releases slots. If cancellation happens after commit, the completed file may
remain; the interface says to check the list before retrying.

Additional default limits use bounded in-memory token buckets: successful joins
30/minute/address with burst 10; file lists 600/minute/session with burst 120;
download starts 60/minute/session with burst 20. These allow the existing 8-second
poll even when all 1000 files are shown. Downloads have 16 global slots and 4 per
session; leases release after completion, disconnect or response-header failure.
Upload body messages have a 120-second inactivity deadline, with no fixed total
transfer duration. Timeout closes the multipart spool and releases its slot.
Revocation is rechecked while receiving multipart data and before commit.
All values have environment overrides in `.env.example`. These controls reduce
resource use; they are not a distributed denial-of-service defense or bandwidth cap.

The OS/data-directory owner is trusted. Do not share that directory with untrusted
local accounts or expose it as a separate web folder. OS permissions, backups,
antivirus, and a trusted network remain the host's responsibility. A sudden power
loss can exceed ordinary rename/fsync guarantees; keep backups of important files.

## Local data and backup privacy

Keep uploaded files separate from application source. Back up matching `uploads`
and `meta` directories together while the room is stopped, and protect those backups
as carefully as the originals. Project backups, logs, screenshots, and the running
host console may also contain private information; keep them local and private.
Browser checks use disposable files and mask room codes, host URLs/IPs, QR, and the
data path. Do not share screenshots of a real host console or private room.

Connected Sessions is available only to an authenticated Host on an actual loopback
connection. Its roster omits session IDs, credentials, CSRF tokens, IP addresses,
full User-Agent strings, MAC addresses, and fingerprints. Only coarse categories
are kept in memory; User-Agent hints are spoofable and cannot verify identity or
exact hardware. See [MDN's User-Agent guidance](https://developer.mozilla.org/en-US/docs/Web/HTTP/Guides/Browser_detection_using_the_user_agent).
Labels do not grant permissions. Names are rendered with `textContent`; a guest
calling themselves Host still has only the server-assigned Guest role.

Tests exercise these controls; see the [verification commands](../README.md#verify)
and [session behavior](ARCHITECTURE.md#connected-sessions).

## Network containment and owner approval

By default, startup binds one IPv4 socket to `0.0.0.0` and advertises discovered
local IPv4 addresses. Wi-Fi, Ethernet, hotspot and virtual-interface addresses are
not gated on adapter type, Private/Public profile, or optional metadata. Adapter
labels and route hints affect display only. `--advertise-ip` reorders an invite;
`--host` can restrict the listener to one assigned address. Host Admin still requires
an actual loopback peer. This binding does not configure Windows Firewall, router
rules or network profiles. Stop and restart after address changes. Managed network
restrictions must be handled by the network owner, never bypassed.

Read-only inspection on 2026-12-02 found two enabled inbound Allow rules named
`python.exe`, applying to **Public**, **Any port/source/interface**, one TCP and one
UDP. Their program is the active Python interpreter from the user's installation.
That is also the process image used by this virtual environment. All three Firewall
profiles were enabled with default inbound blocking. Reading the active network
category was denied. A later isolated CLI health check returned HTTP 200 through
loopback and every locally discovered IPv4; it did not test a phone, another LAN peer,
or a Public route.
Since the default listener accepts all IPv4 interfaces, those existing Public Python
rules may allow SharedRoom traffic where a Public route exists. This is a confirmed
rule scope, not proof that the app is reachable from the Internet; no such reachability
test was performed.

The device owner should review effective rules before use on an untrusted network.
Do not add broad Python exceptions or disable Firewall. If an owner chooses to change
policy, use a narrowly scoped rule for the intended port/interface/subnet and check
the effect on other Python apps and managed policy first. No Firewall changes were
made here.

The storage directory, `uploads`, `meta` and `temp` currently grant Authenticated Users
Modify and Users ReadAndExecute. **No ACLs were changed.** If other local accounts
are untrusted, separately approve a backed-up ACL plan granting the running owner
Modify and Administrators/SYSTEM Full Control, with reviewed child inheritance,
instead of broad Users/Authenticated Users access. Review existing explicit grants
before changing anything; do not move, delete or rewrite stored user files.

## Trusted HTTPS prerequisites and configuration

The preferred option for unmanaged student phones is a public certificate for a
domain the owner controls, obtained through **DNS-01**, with LAN DNS resolving that
hostname to the selected private IP. This needs no incoming Internet connection,
tunnel or port forwarding to SharedRoom. Issuance/renewal still need outbound CA/DNS
access and control of public DNS TXT records. Restrict DNS API credentials or delegate
only the validation zone. Public certificates publish hostname information in
Certificate Transparency; room content remains local.
See [Let's Encrypt DNS-01](https://letsencrypt.org/docs/challenge-types/).

An existing institution CA is another option when devices already trust it. A private
CA (for example Caddy local HTTPS or mkcert) works with explicit trust enrollment on
each unmanaged device. Installing a CA on the host does not install trust on phones.
Chrome supports locally managed trust for TCP TLS; this app does not use QUIC.
Never distribute the CA private key, auto-enroll other devices, or bypass browser
warnings. An untrusted self-signed leaf is not a completed solution.
See [Chrome trust](https://chromium.googlesource.com/chromium/src/+/main/net/data/ssl/chrome_root_store/faq.md),
[Caddy local HTTPS](https://caddyserver.com/docs/automatic-https), and
[mkcert mobile devices](https://github.com/FiloSottile/mkcert#mobile-devices).

Use a stable DNS hostname and preferably a router DHCP reservation. Update LAN DNS
when its address changes, and check Android Private DNS/Chrome Secure DNS resolution
on the actual devices. An IP change does not require reissuing a hostname certificate.
Public CAs cannot issue for private/reserved IPs or internal names such as `.local`.
For local Host Admin over the same certificate hostname, a **host-only** DNS/hosts
override must resolve that hostname to `127.0.0.1`; other clients resolve it to the
selected LAN IP. This system change requires owner/administrator approval. The UI
gets host-login availability from the actual peer check; hostnames never grant roles.

After domain/trust/DNS decisions and approval, the existing BAT entry point accepts:

```powershell
.\start_room.bat --host 0.0.0.0 --https --tls-hostname "room.your-domain.example" --tls-certfile "%LOCALAPPDATA%\SharedRoom\tls\fullchain.pem" --tls-keyfile "%LOCALAPPDATA%\SharedRoom\tls\private-key.pem"
```

This is a template, **not an issued certificate or a deployment performed here**.
Use the real certified hostname and an owner-protected directory outside room storage
and frontend assets. The private key must be a matching unencrypted PEM file with
restrictive Windows permissions. No key directory or certificate was created. Supply
the full certificate chain. TLS 1.2 is the minimum. Missing/unreadable/malformed files
or a mismatched key stop startup before storage initialization and before binding;
encrypted keys fail without an interactive password prompt. TLS options without
explicit HTTPS also fail. There is no automatic HTTP fallback.

PEM loading checks format and pairing; it does **not** prove certificate hostname,
expiry, chain trust, revocation status or browser acceptance. Verify these on every
supported client family before declaring HTTPS complete. Do not add HSTS/preload
until the final hostname and renewal process are working. Native TLS preserves
real peer addresses; a reverse proxy would require a separate secure forwarding
design for Origin, cookie scheme, rate limits and loopback Host Admin checks.

Renewal is not scheduled here. Before deployment, approve a Windows ACME DNS-01
renewal task or the private CA equivalent, key permissions, expiry alerts and a
controlled certificate reload/restart. Restart currently ends sessions but retains
stored files. Windows ACME tools can export PEM chains for Uvicorn; see
[win-acme DNS validation](https://www.win-acme.com/reference/plugins/validation/dns/) and
[PEM output](https://www.win-acme.com/reference/plugins/store/pemfiles).
Use the [real-device checklist](MANUAL_TEST_CHECKLIST.md); simulated HTTPS tests
do not establish an encrypted handshake or Android/Windows browser trust.

## Implementation verification checkpoint (2026-12-02)

- IMPLEMENTED: default listener binds all IPv4 interfaces; invite URLs use discovered
  local IPv4s. Wi-Fi, Ethernet, hotspot and virtual interfaces are not filtered by
  Private/Public profile or physical adapter status. Host Admin still requires an
  actual loopback peer. Authentication, storage, limits and TLS groundwork remain.
- TESTED: 123 full-suite tests and 35 focused network/TLS/launcher tests passed.
  Ruff lint/format and JavaScript syntax passed. A disposable real CLI answered health
  with HTTP 200 on loopback and all three locally discovered IPv4s, then stopped cleanly.
- NOT YET VERIFIED: Redmi/Android or other-client reachability, effective Firewall
  isolation, encrypted TLS handshake, browser trust and renewal. The local live check
  confirms this host can reach its own listener addresses; it does not test another
  device or establish Public-network/Internet reachability.
- No real D-drive room instance was started, no user files were moved or deleted,
  and no firewall/ACL/trust settings were modified. Launcher BAT files, shortcut,
  custom icon and dependency declarations remain unchanged.

The source backup is under `.qa/checkpoints/before-security-hardening-20261126-141052.zip`.
The exact changed-file inventory and verification status are recorded in
`.qa/security-hardening/verification.json`; these local QA artifacts contain no
room/admin credentials or uploaded user files. Actual-device checks remain unchecked
in the manual checklist until the owner performs them.
