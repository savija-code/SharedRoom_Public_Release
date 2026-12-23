# SharedRoom

A private Windows file-sharing room for nearby laptops and phones.
One Windows laptop runs Python. Other devices open its local URL, enter a temporary
code, and upload or download files. The same FastAPI process serves the responsive
dark/light interface and API. There are no accounts, database services, or frontend build tools.

```text
Laptop / phone browser ── trusted Wi-Fi/LAN, HTTP ── Host laptop
                                                   FastAPI :8765
                                                   ├─ browser UI + /api/*
                                                   └─ <your-local-storage-dir>
```

**Trusted LAN only — HTTP is not encrypted.** Room codes restrict access but do not
protect against people inspecting or modifying your network traffic. Use a private
home network with people you trust. Keep the host awake and the console running.
This version has no Internet transfers, external hosting, cloud sync, previews,
folder uploads, resumable transfers, or automatic file deletion. No file is executed automatically.

The UI and API share one local IP and port on your laptop. No external hosting,
tunnel, CORS workaround, or runtime CDN is used.

## First setup on Windows

Install Python **3.11–3.14** from [python.org](https://www.python.org/downloads/windows/).
Python 3.12.9 is the interpreter verified during implementation. Enable the Python
launcher or PATH option during installation.

1. Keep this source folder separate from transferred files.
2. Double-click `setup_windows.bat`. It creates `.venv` and installs the package and
   test tools. Internet access is needed for this installation, not everyday use.
3. Double-click `start_room.bat`. The console prints the storage path, free space,
   host URL, available LAN IPv4 URLs, guest code, and separate host admin token.

Equivalent PowerShell commands, from this folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
.\.venv\Scripts\python.exe -m sharedroom --port 8765
```

The launchers support paths containing spaces and do not require VS Code. Keep
the console private. **Ctrl+C stops the room**; files remain on disk. Every new
server process generates fresh guest and host credentials and forgets all sessions.
Do not start multiple workers or point two servers at the same data directory;
an OS directory lock rejects a second process using the same storage.

## Join and share

- On the host, open `http://127.0.0.1:8765/`.
- On another laptop or phone, open a **LAN URL printed by the host**, or scan the
  QR shown after host login. Both devices must be on a reachable trusted LAN.
  `localhost` on the guest means the guest itself, so use the host's LAN IPv4.
- Enter the current eight-character room code and an optional display name.
  Choose several files or drag them into the desktop drop area. Real upload
  progress comes from the browser; success appears only after the server saves.
- Download uses the browser's normal attachment download, without loading the
  whole file into JavaScript memory. Only download files from sources you trust.
- On the host's **loopback URL**, choose **Open host login** and paste the admin
  token from the console. The Host Dashboard shows real file, storage, and recent
  activity metrics. Choose **Invite devices** / **Show QR** for the selected local
  link, QR, and separate room code. **Other network interfaces** keeps every
  candidate available, including virtual adapters. A physical Wi-Fi/Ethernet
  interface with a default route is recommended when Windows metadata is available;
  otherwise choose the appropriate address manually. An explicit `--advertise-ip`
  selection takes precedence. **Room management** contains storage location and rotation.
  Choose **Recently active** to open **Connected Sessions**. The past-minute count
  includes the Host. Tabs sharing a login cookie count once; separate logins can count
  separately. Activity means recent requests, not live physical-device presence.
  Device/browser labels are approximate and do not verify identities.
- Host deletion and code rotation require confirmation. Rotation signs guests
  out; the host session remains. QR includes the selected URL only, never a code.

File names and sender labels are visible to everyone who joins. Names are labels,
not verified identities. Guests cannot delete files or read host controls.

## Storage, retention, and limits

The default Windows storage location is **%LOCALAPPDATA%\SharedRoom\data** (for example,
C:\Users\<you>\AppData\Local\SharedRoom\data).

```text
uploads/   opaque randomly named file bytes
meta/      one validated, atomically replaced JSON record per file
temp/      bounded multipart spools and incomplete atomic writes
```

There is no database. Files persist through server and Windows restarts. Zero-byte
files are allowed. Duplicate display names receive different IDs and never overwrite
one another. SHA-256 is calculated while saving. Invalid records and missing files
are excluded from lists; see the [recovery policy](docs/ARCHITECTURE.md).

If the Windows user-data variable is unavailable, startup uses this project's
local `data/` directory and prints a clear notice. An explicitly selected
invalid/unwritable directory stops startup; it never silently switches
storage locations.

```powershell
.\.venv\Scripts\python.exe -m sharedroom --data-dir "%LOCALAPPDATA%\SharedRoom\data"
.\.venv\Scripts\python.exe -m sharedroom --port 8766 --advertise-ip YOUR_LOCAL_IPV4
```

`--advertise-ip` must match a local adapter. The host UI also lets you select among
the detected IPv4 URLs. Restart after adapter/address changes. CLI options override
environment settings; `SHAREDROOM_DATA_DIR` overrides automatic storage selection.
The examples in `.env.example` are documentation: **`.env` is not automatically loaded**.

| Setting / environment variable | Default | CLI override |
| --- | --- | --- |
| `SHAREDROOM_HOST` | `0.0.0.0`: all IPv4 interfaces | `--host` |
| `SHAREDROOM_PORT` | `8765` | `--port` |
| `SHAREDROOM_DATA_DIR` | %LOCALAPPDATA%\SharedRoom\data on Windows; project-local data/ fallback | `--data-dir` |
| `SHAREDROOM_MAX_FILE_BYTES` | 536870912 (512 MiB) | `--max-file-bytes` |
| `SHAREDROOM_MAX_TOTAL_BYTES` | 2147483648 (2 GiB) | `--max-total-bytes` |
| `SHAREDROOM_MAX_FILES` | 1000 | `--max-files` |
| `SHAREDROOM_MAX_UPLOADS` | 2 | `--max-uploads` |
| `SHAREDROOM_SESSION_SECONDS` | 7200, inactivity | environment |
| `SHAREDROOM_ALLOWED_HOSTS` | extra explicit local hostnames, comma separated | environment |
| `SHAREDROOM_UPLOAD_IDLE_SECONDS` | 120 seconds between upload body messages | environment |
| `SHAREDROOM_MAX_DOWNLOADS` | 16 concurrent downloads | environment |
| `SHAREDROOM_MAX_DOWNLOADS_PER_SESSION` | 4 concurrent downloads | environment |
| `SHAREDROOM_LIST_REQUESTS_PER_MINUTE` | 600/session, burst 120 | environment |
| `SHAREDROOM_DOWNLOAD_REQUESTS_PER_MINUTE` | 60/session, burst 20 | environment |
| `SHAREDROOM_JOIN_REQUESTS_PER_MINUTE` | 30/address, burst 10 successful joins | environment |
| `SHAREDROOM_HTTPS` | `0`; opt-in TLS, no HTTP fallback | `--https` |
| `SHAREDROOM_TLS_HOSTNAME` | certificate DNS hostname, when HTTPS is enabled | `--tls-hostname` |
| `SHAREDROOM_TLS_CERTFILE` | PEM full chain, when HTTPS is enabled | `--tls-certfile` |
| `SHAREDROOM_TLS_KEYFILE` | matching protected PEM key, when HTTPS is enabled | `--tls-keyfile` |

Other defaults in `config.py`: 1 MiB application chunks, 30 files per page (max
100), 8-second visible-tab refresh, 32 MiB disk headroom, 1000 sessions. The browser
queues at most 100 local selections and sends at most two uploads concurrently.
Incoming file requests are capped at the per-file limit plus 64 KiB multipart
overhead **before parsing**, then the exact file limit is enforced while saving.
Quota is checked under a lock at commit. Available disk space must also cover
spooling/copying and active transfers; limits can reject a transfer before disk is full.

Use the authenticated host Delete control for ordinary cleanup. If cleaning by
hand, stop the server and back up the data directory first; keep matching bytes
and metadata together. Avoid editing active storage. Backup both `uploads` and
`meta`; the application has no recycle bin or antivirus guarantee.

## Verify

All automated tests use isolated temporary storage, never the real D-drive data.

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests
.\.venv\Scripts\python.exe -m ruff format --check src tests
```

JavaScript syntax checks use Node only as a verification tool:

```powershell
Get-ChildItem .\src\sharedroom\static\js\*.js | ForEach-Object {
    node --check $_.FullName
    if ($LASTEXITCODE -ne 0) { throw "JavaScript syntax check failed" }
}
```

Optional browser verification (not required to run SharedRoom):

```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[browser]"
.\.venv\Scripts\python.exe -m playwright install chromium
.\.venv\Scripts\python.exe tests/browser_smoke.py
.\.venv\Scripts\python.exe tests/browser_refinement.py
.\.venv\Scripts\python.exe tests/browser_host_sessions.py
```

The browser suites start/stop disposable loopback servers on ports 18766 (general),
18768 (refinement), and 18769 (Connected Sessions), with temporary file storage and
masked screenshots under `.qa/`. Shared server and layout helpers live in
`tests/browser_support.py`; each script retains its own scenarios and screenshot masks.
They cover real guest/host login, byte-identical native downloads, uploads,
cancel/retry, deletion/rotation, search, offline recovery, and both themes at mobile,
tablet, and desktop widths. Refinement checks use synthetic adapter metadata for
invitation selection, QR/link synchronization, clipboard fallback, keyboard dialogs,
reduced motion, and saved theme. Connected Sessions checks cover host-only access,
safe labels, live refresh, aging counts, loading/empty/error states, and focus return.
Backend tests cover authentication, storage, restart recovery, size/quotas,
CSRF/origin/Host checks, disconnects, Windows file locks, and atomic-write failure.
The full Python suite includes real Windows `cmd.exe` launcher checks in a path with
spaces, missing-environment handling, and clean Ctrl+C shutdown; it does not rerun
installation against your active virtual environment.
Real second-laptop/phone, router isolation, QR scanning, and Windows firewall
acceptance still require the [manual checklist](docs/MANUAL_TEST_CHECKLIST.md).

## Connection troubleshooting and security

The default listener is `0.0.0.0` (all IPv4 interfaces). SharedRoom discovers local
IPv4 addresses and prints those as guest URLs; `0.0.0.0` itself is never an invite.
Wi-Fi, Ethernet, hotspot and virtual-interface addresses are not filtered by adapter
type or Windows network profile. Adapter labels are optional hints. `--advertise-ip
YOUR_CURRENT_IPV4` moves that address to the top of the invite list; it does not
change the wildcard listener. `--host YOUR_CURRENT_IPV4` restricts listening and
invitations to that address, with loopback kept available for the host. Use
`--host 127.0.0.1` for host-only access.

The app does not change firewall rules or network profiles. Windows Firewall, router
isolation, client isolation, VPNs and VLANs still determine whether a guest can reach
the host. Review effective firewall rules before using an untrusted network; an
existing Python allow rule can apply to SharedRoom too. Do not create a broad rule,
port forward or public tunnel to make a connection work. Stop SharedRoom before
switching networks and restart after an address change so the printed invitations
match current addresses.

If a guest cannot connect, check the host's current IPv4, awake/running status,
Wi-Fi guest/client isolation, VPN, subnet/VLAN, and firewall. If 8765 is occupied,
stop the other process or explicitly select `--port 8766`. Transfer speed depends
on Wi-Fi/router and disk performance. Upload cancellation stops the browser request;
if all bytes were already committed, the file may remain. Check the list before retrying.

Read [Windows troubleshooting](docs/WINDOWS_TROUBLESHOOTING.md) and
[security and privacy](docs/SECURITY_AND_PRIVACY.md) for the practical boundaries.
Native TLS configuration is implemented, but **trusted HTTPS is not deployed**:
the owner has no domain/certificate/client-trust setup yet. See the security guide
for prerequisites, trust options, key handling, and renewal. HTTP remains unencrypted
until that separate deployment is completed and checked on actual clients.
[Architecture and recovery](docs/ARCHITECTURE.md) describes storage, invitation
selection, and Connected Sessions for maintenance.

## Learn the code

Start with `src/sharedroom/__main__.py` → `app.py` → `routes/files.py` →
`storage.py`. `config.py` centralizes choices; `auth.py` owns in-memory sessions;
`metadata.py` handles small atomic JSON records. The UI lives in `templates/` and
`static/`, with separate API, UI, and upload-queue JavaScript modules. Tests show
how to reproduce a real HTTP request without a second machine.

**සිංහල / English:** Host laptop එකේ Python server එක UI සහ API දෙකම serve කරනවා.
එකම Wi-Fi එකේ phone/laptop browser එක host IP එකට HTTP request යවනවා. Upload
කරන bytes කොටස් වශයෙන් කියවලා D drive එකට save කරනවා; JSON එකේ filename,
size සහ SHA-256 තියෙනවා. Download request එකේදී session එක පරීක්ෂා කරලා ඒ bytes
browser එකට නැවත stream කරනවා. ඊළඟ learning exercise එක: test file එකක SHA-256
එක Python `hashlib` වලින් ගණනය කරලා API value එක සමඟ සසඳන්න.

MIT licensed, copyright **2026 Savija Rumeth**. See [LICENSE](LICENSE).
