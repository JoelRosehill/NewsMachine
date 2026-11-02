import asyncio
import socket
import sys
from pathlib import Path

import pytest

from newsmachine.fetch import tor as tor_module
from newsmachine.fetch.tor import TorManager


def _listen() -> socket.socket:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    s.listen()
    return s


def test_taken_ports_are_skipped(tmp_path: Path):
    held = _listen()
    try:
        port = held.getsockname()[1]
        manager = TorManager(tmp_path / "tor.exe", tmp_path, port)
        instance = manager._instance(None)
        manager._pick_ports(instance)
        assert instance.socks_port != port
        assert instance.control_port == instance.socks_port + 1
    finally:
        held.close()


def test_failed_start_fails_fast_and_is_not_retried_at_once(tmp_path: Path, monkeypatch):
    # A "tor" that exits immediately, like a real one whose port is taken.
    fake = tmp_path / "tor.cmd"
    fake.write_text("@echo [err] Could not bind to 127.0.0.1\r\n@exit /b 1\r\n" if sys.platform == "win32"
                    else "#!/bin/sh\necho '[err] Could not bind'\nexit 1\n")
    fake.chmod(0o755)
    monkeypatch.setattr(tor_module, "BOOTSTRAP_TIMEOUT", 60)
    manager = TorManager(fake, tmp_path / "data", 19650)
    starts = []
    real_start = manager._start
    monkeypatch.setattr(manager, "_start", lambda i: (starts.append(1), real_start(i)))

    async def go():
        with pytest.raises(RuntimeError, match="exited during startup"):
            await asyncio.wait_for(manager.proxy(), 15)  # well under BOOTSTRAP_TIMEOUT
        with pytest.raises(RuntimeError, match="unavailable"):
            await manager.proxy()

    asyncio.run(go())
    assert len(starts) == 1
