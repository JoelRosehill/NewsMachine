"""Runs and controls local Tor processes.

One default instance serves `route: tor`. Instances pinned to an exit country (`route: tor:ru`)
start lazily the first time they are needed, each with its own ports and data directory.
"""

from __future__ import annotations

import asyncio
import logging
import socket
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path

log = logging.getLogger("newsmachine.tor")

BOOTSTRAP_TIMEOUT = 180
# After a failed start, requests that need this instance fail at once for this long instead of each
# waiting out another bootstrap attempt.
RETRY_AFTER = 600


def _port_free(port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


class _ChildJob:
    """Windows job object that kills our Tor processes when this process dies, however it dies.

    Without it, a crashed or killed server leaves tor.exe running on its ports, and the next start can't bind them.
    """

    def __init__(self) -> None:
        self.handle = None
        try:
            import win32job

            self.handle = win32job.CreateJobObject(None, "")
            info = win32job.QueryInformationJobObject(self.handle, win32job.JobObjectExtendedLimitInformation)
            info["BasicLimitInformation"]["LimitFlags"] |= win32job.JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE
            win32job.SetInformationJobObject(self.handle, win32job.JobObjectExtendedLimitInformation, info)
        except Exception as exc:  # not Windows, or no pywin32: fall back to stop() on clean shutdown
            log.debug("no job object for child processes: %s", exc)
            self.handle = None

    def adopt(self, process: subprocess.Popen) -> None:
        if self.handle is None:
            return
        try:
            import win32api
            import win32con
            import win32job

            handle = win32api.OpenProcess(win32con.PROCESS_SET_QUOTA | win32con.PROCESS_TERMINATE, False, process.pid)
            win32job.AssignProcessToJobObject(self.handle, handle)
            win32api.CloseHandle(handle)
        except Exception as exc:
            log.warning("could not tie tor (pid %s) to this process: %s", process.pid, exc)


def _torrc_path(path: Path) -> str:
    # Quoted torrc strings treat backslashes as escapes; forward slashes work on Windows.
    return '"' + path.as_posix() + '"'


@dataclass
class TorInstance:
    name: str
    socks_port: int
    control_port: int
    data_dir: Path
    exit_country: str | None = None
    process: subprocess.Popen | None = None
    ready: threading.Event = field(default_factory=threading.Event)
    lock: asyncio.Lock = field(default_factory=asyncio.Lock)
    last_error: str | None = None
    failed_at: float | None = None

    @property
    def proxy_url(self) -> str:
        return f"socks5://127.0.0.1:{self.socks_port}"

    @property
    def running(self) -> bool:
        return self.process is not None and self.process.poll() is None and self.ready.is_set()


class TorManager:
    def __init__(self, tor_path: Path, data_dir: Path, base_port: int):
        self.tor_path = tor_path
        self.data_dir = data_dir
        self.base_port = base_port
        self._instances: dict[str, TorInstance] = {}
        self._job = _ChildJob()

    @property
    def available(self) -> bool:
        return self.tor_path.exists()

    def status(self) -> list[dict]:
        return [
            {"name": i.name, "exit_country": i.exit_country, "running": i.running,
             "socks_port": i.socks_port, "error": i.last_error}
            for i in self._instances.values()
        ]

    def _instance(self, exit_country: str | None) -> TorInstance:
        name = f"exit-{exit_country.lower()}" if exit_country else "default"
        if name not in self._instances:
            port = self.base_port + 2 * len(self._instances)
            self._instances[name] = TorInstance(
                name=name, socks_port=port, control_port=port + 1,
                data_dir=self.data_dir / name, exit_country=exit_country,
            )
        return self._instances[name]

    async def proxy(self, exit_country: str | None = None) -> str:
        """SOCKS proxy URL for a running instance, starting it if needed."""
        if not self.available:
            raise RuntimeError(f"Tor is not installed (looked for {self.tor_path})")
        instance = self._instance(exit_country)
        async with instance.lock:
            if not instance.running:
                if instance.failed_at is not None and time.monotonic() - instance.failed_at < RETRY_AFTER:
                    raise RuntimeError(f"Tor ({instance.name}) is unavailable: {instance.last_error}")
                try:
                    await asyncio.to_thread(self._start, instance)
                except Exception:
                    instance.failed_at = time.monotonic()
                    raise
                instance.failed_at = None
        return instance.proxy_url

    def _pick_ports(self, instance: TorInstance) -> None:
        """Move the instance to free ports if something else (e.g. a Tor left over from an older server) holds them."""
        taken = {i.socks_port for i in self._instances.values() if i is not instance}
        port = instance.socks_port
        for _ in range(50):
            if port not in taken and _port_free(port) and _port_free(port + 1):
                break
            port += 2
        else:
            raise RuntimeError(f"no free ports for Tor near {instance.socks_port}")
        if port != instance.socks_port:
            log.warning("tor ports %s-%s are in use; using %s-%s",
                        instance.socks_port, instance.control_port, port, port + 1)
            instance.socks_port, instance.control_port = port, port + 1

    def _start(self, instance: TorInstance) -> None:
        instance.ready.clear()
        instance.last_error = None
        self._pick_ports(instance)
        instance.data_dir.mkdir(parents=True, exist_ok=True)
        geoip_dir = self.tor_path.parent.parent / "data"
        lines = [
            f"SocksPort 127.0.0.1:{instance.socks_port}",
            f"ControlPort 127.0.0.1:{instance.control_port}",
            "CookieAuthentication 1",
            f"DataDirectory {_torrc_path(instance.data_dir)}",
            "Log notice stdout",
            "AvoidDiskWrites 1",
        ]
        if (geoip_dir / "geoip").exists():
            lines += [f"GeoIPFile {_torrc_path(geoip_dir / 'geoip')}",
                      f"GeoIPv6File {_torrc_path(geoip_dir / 'geoip6')}"]
        if instance.exit_country:
            lines += [f"ExitNodes {{{instance.exit_country.lower()}}}", "StrictNodes 1"]
        torrc = instance.data_dir / "torrc"
        torrc.write_text("\n".join(lines) + "\n", encoding="utf-8")

        log.info("starting tor instance %s on port %s", instance.name, instance.socks_port)
        instance.process = subprocess.Popen(
            [str(self.tor_path), "-f", str(torrc)],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8",
            errors="replace", creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
        self._job.adopt(instance.process)
        threading.Thread(target=self._pump, args=(instance,), daemon=True,
                         name=f"tor-{instance.name}").start()
        deadline = time.monotonic() + BOOTSTRAP_TIMEOUT
        while not instance.ready.wait(1):
            if instance.process.poll() is not None:  # Tor gave up (bad config, port taken): don't wait out the timeout
                instance.last_error = instance.last_error or f"exited with code {instance.process.returncode}"
                log.warning("tor instance %s exited during startup: %s", instance.name, instance.last_error)
                raise RuntimeError(f"Tor ({instance.name}) exited during startup: {instance.last_error}")
            if time.monotonic() > deadline:
                instance.last_error = instance.last_error or "did not bootstrap in time"
                self._kill(instance)
                log.warning("tor instance %s did not bootstrap within %ss", instance.name, BOOTSTRAP_TIMEOUT)
                raise RuntimeError(f"Tor ({instance.name}) did not bootstrap within {BOOTSTRAP_TIMEOUT}s")
        instance.last_error = None
        log.info("tor instance %s ready", instance.name)

    @staticmethod
    def _pump(instance: TorInstance) -> None:
        assert instance.process is not None and instance.process.stdout is not None
        for line in instance.process.stdout:
            if "Bootstrapped 100%" in line:
                instance.ready.set()
            elif "[err]" in line or "[warn]" in line:
                instance.last_error = line.strip()[-300:]
                log.debug("tor %s: %s", instance.name, line.strip())
        instance.ready.clear()

    async def new_identity(self, exit_country: str | None = None) -> None:
        """Ask for fresh circuits (new exit IP), e.g. after a site blocked the current exit."""
        instance = self._instances.get(f"exit-{exit_country.lower()}" if exit_country else "default")
        if instance is None or not instance.running:
            return

        def signal() -> None:
            from stem import Signal
            from stem.control import Controller

            with Controller.from_port(port=instance.control_port) as controller:
                controller.authenticate()
                controller.signal(Signal.NEWNYM)

        try:
            await asyncio.to_thread(signal)
        except Exception as exc:  # NEWNYM is best effort
            log.warning("tor NEWNYM failed: %s", exc)

    @staticmethod
    def _kill(instance: TorInstance) -> None:
        if instance.process and instance.process.poll() is None:
            instance.process.terminate()
            try:
                instance.process.wait(10)
            except subprocess.TimeoutExpired:
                instance.process.kill()
        instance.ready.clear()

    def stop(self) -> None:
        for instance in self._instances.values():
            self._kill(instance)
