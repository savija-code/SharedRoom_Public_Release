# Security Policy

## Supported Versions

| Version | Supported          |
|---------|--------------------|
| 1.0.0   | :white_check_mark: |

## Reporting a Vulnerability

SharedRoom is a local-network file-sharing tool intended for trusted LAN use.
It is not designed for exposure to the public internet.

If you discover a security issue, please report it privately through GitHub's
[private vulnerability reporting](https://github.com/features/security) feature
for this repository. Do not open a public issue for security concerns.

## What to expect

- Your report will be acknowledged within 5 business days.
- You will receive a status update at least every 7 days until the report is
  resolved or declined.
- If a fix is needed, you will be credited in the release notes (unless you
  request anonymity).

## Security considerations for users

- SharedRoom runs over HTTP by default. Traffic is not encrypted unless you
  explicitly configure native TLS with a certificate you control.
- Use SharedRoom only on a trusted local network with people you know.
- Do not port forward, tunnel, or expose the SharedRoom port to the internet.
- The room code limits access but does not protect against network traffic
  inspection on an untrusted LAN.
- Host Admin access is available only from the loopback address of the host
  machine and requires the admin token printed at startup.
- Uploaded files are stored on the host's local disk. Protect that directory
  with appropriate operating-system permissions.

## Scope

This security policy covers the SharedRoom application source code and its
documented configuration. It does not cover:

- Windows Firewall or network configuration
- Physical access to the host machine
- Client device compromise
- Use on untrusted or public networks
