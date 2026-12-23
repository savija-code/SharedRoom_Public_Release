"""Exercise real cmd.exe path handling without touching the owner's storage."""

import os
import shutil
import socket
import subprocess
import sys
import time
import venv
from pathlib import Path

import httpx
import pytest


@pytest.mark.skipif(os.name != "nt", reason="Requires actual Windows cmd.exe")
def test_start_launcher_missing_environment_and_space_path(tmp_path):
    root = Path(__file__).resolve().parents[1]
    checkout = tmp_path / "project with spaces"
    checkout.mkdir()
    shutil.copyfile(root / "start_room.bat", checkout / "start_room.bat")
    environment = dict(os.environ, SHAREDROOM_NO_PAUSE="1")
    missing = subprocess.run(
        [os.environ["COMSPEC"], "/d", "/c", "start_room.bat", "--help"],
        cwd=checkout,
        env=environment,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert missing.returncode == 1
    assert "setup_windows.bat" in missing.stdout
    venv.EnvBuilder(system_site_packages=True, with_pip=False).create(checkout / ".venv")
    environment["PYTHONPATH"] = str(root / "src")
    venv_python = checkout / ".venv" / "Scripts" / "python.exe"
    check = subprocess.run(
        [str(venv_python), "-c", "import sharedroom, qrcode, fastapi, uvicorn"],
        env=environment,
        capture_output=True,
        text=True,
        timeout=15,
    )
    if check.returncode != 0:
        pytest.skip(
            "SharedRoom dependencies are not installed in this environment; "
            "cannot validate launcher with a fresh venv without internet access."
        )
    launched = subprocess.run(
        [os.environ["COMSPEC"], "/d", "/c", "start_room.bat", "--help"],
        cwd=checkout,
        env=environment,
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert launched.returncode == 0, launched.stdout + launched.stderr
    assert "--data-dir" in launched.stdout and "--advertise-ip" in launched.stdout
    assert not (checkout / "data").exists()


def test_ctrl_c_is_a_clean_cli_exit(tmp_path, monkeypatch, capsys):
    from sharedroom.__main__ import main
    from sharedroom.config import Settings
    from sharedroom.storage import Storage

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]

    def stop_server(server, sockets):
        raise KeyboardInterrupt

    monkeypatch.setattr("uvicorn.Server.run", stop_server)
    monkeypatch.setattr(
        sys,
        "argv",
        [
            "sharedroom",
            "--host",
            "127.0.0.1",
            "--port",
            str(port),
            "--data-dir",
            str(tmp_path / "room"),
        ],
    )
    main()
    # Do not echo captured credential output; only assert the shutdown message.
    assert "Room stopped. Your stored files remain" in capsys.readouterr().out
    reopened = Storage(Settings(data_dir=tmp_path / "room"))
    reopened.close()


def test_real_cli_health_and_graceful_shutdown(tmp_path):
    """Run the actual CLI on all IPv4 interfaces with disposable storage."""
    root = Path(__file__).resolve().parents[1]
    with socket.socket() as probe:
        probe.bind(("0.0.0.0", 0))
        port = probe.getsockname()[1]
    script = """
import sys, threading, uvicorn
from sharedroom.__main__ import main
original = uvicorn.Server.run
def controlled_run(server, sockets):
    def stop_after_request():
        sys.stdin.readline()
        server.should_exit = True
    threading.Thread(target=stop_after_request, daemon=True).start()
    return original(server, sockets=sockets)
uvicorn.Server.run = controlled_run
main()
"""
    args = [
        sys.executable,
        "-B",
        "-c",
        script,
        "--host",
        "0.0.0.0",
        "--port",
        str(port),
        "--data-dir",
        str(tmp_path / "room"),
    ]
    environment = dict(os.environ, PYTHONPATH=str(root / "src"), PYTHONDONTWRITEBYTECODE="1")
    process = subprocess.Popen(
        args,
        cwd=root,
        env=environment,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
    )
    try:
        deadline = time.monotonic() + 10
        with httpx.Client(trust_env=False, timeout=0.5) as client:
            while time.monotonic() < deadline and process.poll() is None:
                try:
                    if client.get(f"http://127.0.0.1:{port}/api/health").status_code == 200:
                        break
                except httpx.TransportError:
                    pass
                time.sleep(0.05)
            else:
                pytest.fail("Disposable loopback CLI did not become ready.")
        process.stdin.write("stop\n")
        process.stdin.flush()
        process.communicate(timeout=10)
        assert process.returncode == 0
    finally:
        if process.poll() is None:
            process.terminate()
            process.communicate(timeout=10)
    from sharedroom.config import Settings
    from sharedroom.storage import Storage

    reopened = Storage(Settings(data_dir=tmp_path / "room"))
    reopened.close()
