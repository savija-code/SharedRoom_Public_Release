# Cross-device acceptance checklist

Automated local checks cannot establish router reachability or phone browser behavior.
Use non-sensitive sample files on a trusted private network. On an already installed
host, start with `start_room.bat`; rerun setup only when installation is needed.

- [ ] On a new Windows installation, run `setup_windows.bat`, then `start_room.bat`.
- [ ] Verify the printed effective storage root matches your configured choice (default: %LOCALAPPDATA%\SharedRoom\data on Windows).
- [ ] Open the host UI through `http://127.0.0.1:8765/`; sign in separately with the terminal admin token.
- [ ] Verify actual adapter URLs, room code, data path, file count, space, and recent-session count.
- [ ] Laptop B opens the selected host LAN IPv4 URL and joins using the current code.
- [ ] Android Chrome / iPhone Safari scans the host QR or types the URL and joins.
- [ ] Confirm the QR contains only the invite URL; share the room code separately.
- [ ] On a multi-adapter host, confirm each discovered current IPv4 is shown as a guest URL (Wi-Fi, Ethernet, hotspot or virtual adapter as available). `--advertise-ip CURRENT_IPV4` changes invite order, not the listener; QR and copy field must match the selected URL.
- [ ] Open Recently active ? Connected Sessions on the Host. Check that the Host is included and that a joined phone appears with approximate category/browser labels.
- [ ] Confirm guests cannot open the roster. Equal names must not merge independent logins; tabs sharing one cookie count once.
- [ ] Background the phone for over 60 seconds without other requests; its row should age out. Return/use the room and check that the existing poll makes it recent again. Mobile background behavior can vary.
- [ ] Close the roster with Escape, close button, and backdrop; verify focus returns to the trigger. Check keyboard containment and readable mobile layouts.
- [ ] Each device uploads a photo and a document; multi-select works on the phone.
- [ ] Watch a sufficiently large upload: real progress → saving → server-confirmed success.
- [ ] Cancel an unfinished transfer, refresh the list, and explicitly retry if necessary.
- [ ] Download on a different device; compare bytes or SHA-256 with the original.
- [ ] Downloaded HTML/SVG is an attachment, never an embedded preview.
- [ ] Try a wrong code, an expired code, and an over-limit file; verify readable inline errors.
- [ ] Search, refresh, show-more pagination, light/dark toggle, Leave, and help work.
- [ ] Inspect at 320/360/390/768/1024/1440 CSS pixels and with the phone keyboard open.
- [ ] Check keyboard tab order, visible focus, dialog cancellation, and reduced-motion preference.
- [ ] Check no horizontal scroll, clipped actions, unreadable metadata, or inaccessible touch targets.
- [ ] Guest views expose no host code, QR, admin actions, paths, or stored-file deletion.
- [ ] Confirm a host deletion names the file, cancel it once, then delete; guests refresh and see removal.
- [ ] Rotate code: existing guests lose access, the new code works, host remains signed in.
- [ ] Stop the host: guests show disconnected state. Restart: old sessions fail, existing files remain.
- [ ] Transfer once with the router's Internet connection unavailable; LAN functionality remains.
- [ ] Have the device owner review effective Windows Firewall rules; do not add a broad allow, port forward, or tunnel.
- [ ] Keep local backups, logs, screenshots, and terminal credentials private; verify backups contain the intended files.

Large 512 MiB transfers and low-disk behavior should also be checked on the actual
host and Wi-Fi. The automated suite uses smaller limits to make failure tests fast
and safe; it does not claim a particular Wi-Fi speed or unlimited capacity.

## Network hardening verification (owner, real Windows network)

These are pending manual checks, not automated results. Use a trusted network and
non-sensitive sample data. The app does not change Windows network profiles or
firewall rules.

1. Start the existing BAT/shortcut normally. Run
   `Get-NetTCPConnection -State Listen -LocalPort 8765`: expect `0.0.0.0` for the
   default listener. Open the host UI through loopback; host admin must still be
   available only when the server sees an actual loopback peer.
2. Compare the console guest URLs with current addresses from
   `Get-NetIPConfiguration -All`. They must be real assigned IPv4 addresses, never
   `0.0.0.0` or `127.0.0.1`. Adapter profile/type must not suppress a local address.
3. Open each reachable invite from Android Chrome and a second Windows browser.
   Guests should see no host controls. The host's LAN URL must also stay guest-only.
   QR must contain the same URL as Copy link and no room/admin credentials.
4. Stop, change Wi-Fi/IP, then restart. Confirm invitations use the newly assigned
   address. A stale explicit `--host` or `--advertise-ip` must fail clearly. Confirm
   hotspot and virtual-interface links when those interfaces are active.
5. Have the device owner review effective Windows Firewall rules, including existing
   Python rules that may apply to this process. Do not add a broad allow or test from
   an untrusted/public network. The wildcard listener is not itself a firewall rule;
   router isolation and firewall policy can still block or permit connections.
6. With a non-sensitive test file, upload/download between clients. Compare the SHA-256
   from `Get-FileHash -Algorithm SHA256` on the Windows original and downloaded copy.
   Exercise deletion/rotation only on disposable test files. Check ordinary simultaneous
   transfers and foreground polling remain smooth.

## Trusted HTTPS verification (after prerequisites and approval)

No certificate was created and no TLS handshake or real phone trust was tested.

1. Choose an owned domain with DNS-01/public trust, or an explicitly approved private
   CA enrollment plan. Check certificate SAN, validity dates, full chain and protected
   key permissions; arrange expiry monitoring and renewal/restart. Never enroll another
   device's root trust automatically or use a certificate warning bypass.
2. Set hostname resolution: loopback on the Windows host, selected private IP on guests.
   Verify both normal and configured Private DNS/Secure DNS settings on Android Chrome.
   Reserve the LAN DHCP address if practical; otherwise update LAN DNS after changes.
3. Enable the documented `--https` options using the real hostname, chain and key.
   Open the printed HTTPS host URL. Confirm Host Dashboard and Connected Sessions work.
   HTTPS QR/copy links must match; a raw IP URL is not a substitute for the certified name.
4. On Android Chrome and another Windows laptop browser, open the invitation with no
   certificate warning. Inspect certificate name, issuer, dates and trust. Confirm the
   browser treats the origin as secure. Record actual OS/browser versions and results.
5. Join with a room code; inspect Secure/HttpOnly/SameSite cookie attributes where
   developer tools permit. Repeat upload/download/hash, logout, rotation, themes and
   mobile layout checks. Guests and spoofed forwarded headers must never gain host roles.
6. Using disposable configuration, remove a cert path or select a malformed file.
   Startup must fail clearly, with no plaintext fallback or new LAN listener. Restore
   approved paths. Check an untrusted/mismatched/expired certificate is rejected by
   browsers; never bypass the rejection.
7. Test renewal/reload on disposable data first, then the approved operational process.
   Confirm private keys remain protected and the renewed chain is accepted by both
   client families. Only then record trusted HTTPS as verified.
