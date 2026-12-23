# Contributing to SharedRoom

Thank you for considering a contribution to SharedRoom. This is a local,
trusted-LAN file-sharing tool built with Python and FastAPI. Keep changes
focused, minimal, and aligned with the project's simplicity.

## How to contribute

1. Fork the repository (when published on GitHub).
2. Create a feature branch from `main`.
3. Make your changes.
4. Run the checks described below.
5. Open a pull request against `main`.

## Development setup

Install Python 3.11 through 3.14 from [python.org](https://www.python.org/).

From the project folder:

```powershell
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
```

## Code quality checks

Run these before submitting a pull request:

```powershell
.\.venv\Scripts\python.exe -m pytest -q
.\.venv\Scripts\python.exe -m ruff check src tests
.\.venv\Scripts\python.exe -m ruff format --check src tests
```

JavaScript syntax checks (Node.js required):

```powershell
Get-ChildItem .\src\sharedroom\static\js\*.js | ForEach-Object {
    node --check $_.FullName
}
```

## Testing

- All tests use isolated temporary directories; none access `D:\SharedRoomData`
  or any other real user storage location.
- Browser (Playwright) tests are optional and require additional setup.
- Do not add tests that depend on real phones, second laptops, or network
  reachability beyond localhost.

## Style

- Follow the existing code style (ruff with 100-character line length).
- Docstrings on public functions and modules.
- Type hints on function signatures.
- No hardcoded personal paths, secrets, or credentials.

## Pull request guidelines

- One logical change per pull request.
- Include tests for new behavior.
- Update documentation if user-facing behavior changes.
- Do not add cloud services, tunnels, external APIs, or port-forwarding
  features. SharedRoom stays local-only.

## License

MIT Licensed. See [LICENSE](LICENSE).
