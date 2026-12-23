# Windows troubleshooting

## Setup or launch

- Install Python 3.11–3.14. `setup_windows.bat` checks versioned `py` interpreters,
  then `py -3` and `python`; it stops if no supported interpreter exists.
- Run setup from the project folder. A failed pip install usually needs an Internet
  connection or correct proxy/package-index configuration. Read the original pip
  error above the launcher's failure message. The room needs no Internet after setup.
- If a virtualenv was copied from another machine or its interpreter was removed,
  rename that `.venv` yourself and run setup again. Do not copy transferred files
  into `.venv`, `src`, or the project folder.
- Launch by double-clicking `start_room.bat`. To pass arguments, use PowerShell:

  ```powershell
  .\start_room.bat --port 8766 --data-dir "%LOCALAPPDATA%\SharedRoom\data"
  ```

- If 8765 is occupied, stop the old server or explicitly choose 8766. The app never
  changes to an undisclosed random port. Use the new port on every guest URL too.
- A data-directory-lock error means another process owns that directory. Stop it
  cleanly before restarting; don't delete the lock file while a server runs.
- Windows registry MIME settings sometimes label `.js` as text/plain. The app
  explicitly serves local JavaScript as text/javascript so browser modules still load.

## Storage errors

Startup prints the absolute active path and available space. The automatic
default on Windows is %LOCALAPPDATA%\SharedRoom\data. Without that variable,
a NOTICE explicitly names
the fallback. `--data-dir` takes priority over `SHAREDROOM_DATA_DIR` and never silently
falls back on error. A nonexistent root can be created if the parent drive is available
and permissions allow it. A selected disconnected drive or file-as-directory fails.

Uploads require room quota **and** enough disk for multipart spooling, atomic copy,
other active transfers, and 32 MiB headroom. Free up space or reduce the configured
size/concurrency settings if necessary. Delete ordinary room files from host controls.
An active download or another Windows program may lock a file: wait/close it and retry.
Stop and back up storage before fixing corrupt metadata or manually deleting pairs.

## Guest cannot connect

1. On the host, confirm `http://127.0.0.1:8765/api/health` responds. If it doesn't,
   check that the console is still running and the configured port matches.
2. Find the current LAN IPv4 in the console or authenticated interface selector.
   Never type `0.0.0.0` into a guest browser. `localhost` on a phone is the phone.
3. Both devices need reachable local addresses. A matching Wi-Fi name alone does
   not prove reachability. Check guest-network/client/AP isolation, different VLANs,
   router restrictions, and VPN software. The app does not scan your network.
4. In Windows Security → Firewall & network protection → Allow an app through
   firewall, have the laptop owner review Python access. SharedRoom never edits the
   firewall or network profile. Do not enable broad Public access or change a managed
   network profile to work around a connection problem.
5. By default the server listens on `0.0.0.0` (all IPv4 interfaces) and prints each
   discovered local IPv4 as a guest URL. Wi-Fi, Ethernet, hotspot and virtual adapter
   addresses are not filtered by physical status or Private/Public profile. Never
   type `0.0.0.0` into a guest browser. `--advertise-ip YOUR_LOCAL_IPV4` moves a URL
   to the top without changing the listener. `--host YOUR_LOCAL_IPV4` restricts the
   listener and invite to that address. `--host 127.0.0.1` is host-only.
6. If no guest URLs appear, check `Get-NetIPConfiguration -All` for assigned IPv4
   addresses and restart SharedRoom after connecting the adapter. Adapter labels and
   route metadata are optional. Firewall rules, guest Wi-Fi/client isolation, VPNs,
   subnet/VLAN boundaries and router settings can still prevent a phone from reaching
   an address. Ask the device owner to review policy; do not bypass it.
7. Stop before switching networks; restart after DHCP/address changes. Binding is
   selected at startup, not continuously updated. A stale explicit IP fails with a
   readable error.

Host login is available **only from loopback** on the hosting machine. Opening its
LAN IP from that same machine is a guest experience. Wrong/old codes need the
current code from the host; five failed attempts require a one-minute wait.

Keep the laptop awake and plugged in for long transfers. Closing its lid, stopping
Python, switching Wi-Fi, or sleeping interrupts access. A browser may send the whole
file before cancellation; refresh before retrying to avoid a duplicate. Stored files
survive stopping SharedRoom and restarting Windows.

Keep SharedRoom on the trusted LAN; never configure a port forward, public tunnel, or external website.

## HTTPS configuration groundwork

Trusted HTTPS has not been deployed: no certificate/domain/trust setup is available.
`--https` requires `--tls-hostname`, `--tls-certfile` (PEM full chain), and `--tls-keyfile`.
Missing/malformed files or mismatched keys stop startup; no HTTP listener is used as
a fallback. Keep keys outside uploads/meta/temp/static/templates and protect their
Windows ACLs. The app does not generate certificates or install trust.

With native TLS, `http://127.0.0.1:8765/` is no longer the host URL. Use the configured
HTTPS hostname and arrange owner-approved resolution to **127.0.0.1 on the host**,
and the selected LAN IP on guests. This preserves the existing actual-loopback
admin check. Host login at a LAN address remains prohibited, including on the host.
QR and copy links use the configured HTTPS hostname. Test Android Private DNS and
browser Secure DNS resolution, certificate SAN/expiry/chain and client trust. A
certificate warning requires fixing the configuration, never choosing Proceed.

See [security/trust/renewal details](SECURITY_AND_PRIVACY.md#trusted-https-prerequisites-and-configuration).
