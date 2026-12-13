# SPDX-License-Identifier: GPL-3.0-or-later
"""Optional KDE Wayland window-state provider.

No audio capture, external network access, KWin scripts
or helper subprocesses are initiated by this module.
"""

import os
import re
import time
import uuid

from concurrent.futures import ThreadPoolExecutor

try:
    import dbus
except ImportError:
    dbus = None


SERVICE = "org.kde.KWin"

UUID_PATTERN = re.compile(
    r"[0-9a-fA-F]{8}-"
    r"[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{4}-"
    r"[0-9a-fA-F]{12}"
)


def kde_wayland():
    desktop = os.environ.get(
        "XDG_CURRENT_DESKTOP", ""
    ).upper().split(":")

    return (
        os.environ.get(
            "XDG_SESSION_TYPE", ""
        ).lower() == "wayland"
        and (
            "KDE" in desktop
            or "PLASMA" in desktop
            or os.environ.get(
                "KDE_FULL_SESSION", ""
            ).lower() == "true"
        )
    )


def strings(value):

    if isinstance(value, str):
        yield value

    elif isinstance(value, dict):
        for item in value.values():
            yield from strings(item)

    elif isinstance(value, (tuple, list)):
        for item in value:
            yield from strings(item)


class KWinWorker:

    def __init__(self, pid, title):
        self.pid = pid
        self.title = title
        self.bus = None
        self.identifier = None

    def connect(self):

        if dbus is None:
            raise RuntimeError(
                "Optional python-dbus unavailable"
            )

        if self.bus is None:
            self.bus = dbus.SessionBus(private=True)

    def call(self, path, interface, method, *args):

        self.connect()

        obj = self.bus.get_object(
            SERVICE,
            path,
            introspect=False
        )

        return getattr(obj, method)(
            *args,
            dbus_interface=interface,
            timeout=0.75
        )

    def information(self, identifier):

        return self.call(
            "/KWin",
            SERVICE,
            "getWindowInfo",
            identifier
        )

    def valid(self, data, identifier):

        try:

            return (
                int(data.get("pid", -1)) == self.pid
                and str(data.get("caption", ""))
                    == self.title
                and int(data.get("type", -1)) == 0
                and isinstance(
                    data.get("hasTransientParent"),
                    dbus.Boolean
                )
                and not bool(
                    data["hasTransientParent"]
                )
                and isinstance(
                    data.get("minimized"),
                    dbus.Boolean
                )
                and str(
                    data.get("uuid", "")
                ).strip("{}").lower()
                    == identifier.strip("{}").lower()
            )

        except (TypeError, ValueError, AttributeError):
            return False

    def discover(self):

        matches = self.call(
            "/WindowsRunner",
            "org.kde.krunner1",
            "Match",
            self.title
        )

        candidates = set()

        for value in strings(matches):

            for match in UUID_PATTERN.findall(value):

                candidates.add(
                    "{" + str(uuid.UUID(match)) + "}"
                )

        if not candidates:
            raise RuntimeError(
                "No matching compositor window"
            )

        if len(candidates) > 4:
            raise RuntimeError(
                "Ambiguous compositor window candidates"
            )

        verified = {}

        for identifier in sorted(candidates):

            try:
                data = self.information(identifier)

                if self.valid(data, identifier):
                    verified[identifier] = data

            except dbus.DBusException:
                continue

        if len(verified) != 1:
            raise RuntimeError(
                "Window identity not uniquely verified"
            )

        self.identifier = next(iter(verified))

        return verified[self.identifier]

    def sample(self, reset=False):

        if reset:
            self.identifier = None

        try:

            data = None

            if self.identifier:

                try:
                    candidate = self.information(
                        self.identifier
                    )

                    if self.valid(
                        candidate,
                        self.identifier
                    ):
                        data = candidate

                except dbus.DBusException:
                    pass

            if data is None:

                self.identifier = None
                data = self.discover()

            return {
                "minimized": bool(data["minimized"]),
                "uuid": self.identifier,
                "sampled": time.monotonic()
            }

        except Exception:

            self.close()
            raise

    def close(self):

        self.identifier = None

        if self.bus is not None:

            bus = self.bus
            self.bus = None

            try:
                bus.close()
            except Exception:
                pass


class WindowState:

    INTERVAL = 1.0
    EXPIRY = 2.5
    RETRY = 5.0

    def __init__(self, title, pid=None):

        self.required = kde_wayland()
        self.available = dbus is not None

        self.worker = KWinWorker(
            os.getpid() if pid is None else pid,
            title
        )

        self.pool = None
        self.future = None

        self.generation = 0
        self.request_generation = None

        self.state = None
        self.sampled = 0.0
        self.next_query = 0.0

        self.active = False
        self.reset_pending = True
        self.closed = False
        self.identifier = None

        self.error = (
            "Optional python-dbus unavailable"
            if self.required and not self.available
            else ""
        )

    def invalidate(self):

        self.generation += 1
        self.state = None
        self.sampled = 0.0
        self.identifier = None
        self.reset_pending = True
        self.next_query = 0.0

    def collect(self, now):

        if self.future is None:
            return

        if not self.future.done():
            return

        future = self.future
        generation = self.request_generation

        self.future = None

        try:

            result = future.result()

            if generation != self.generation:
                return

            if not self.active:
                return

            if type(result["minimized"]) is not bool:
                raise ValueError(
                    "Invalid minimized state"
                )

            self.state = result["minimized"]
            self.sampled = result["sampled"]
            self.identifier = result["uuid"]
            self.error = ""

        except Exception as exc:

            if generation != self.generation:
                return

            self.state = None
            self.sampled = 0.0
            self.identifier = None
            self.reset_pending = True

            self.error = (
                type(exc).__name__ + ": " + str(exc)
            )[:300]

            self.next_query = now + self.RETRY

    def permits(self, requested, visible, qt_minimized):

        now = time.monotonic()

        if self.closed:
            return False

        eligible = bool(requested and visible)

        if not eligible:

            if self.active:
                self.active = False
                self.invalidate()

            self.collect(now)
            return False

        if not self.required:
            return not qt_minimized

        if not self.available:
            return False

        if not self.active:

            self.active = True
            self.invalidate()

        self.collect(now)

        if (
            self.future is None
            and now >= self.next_query
        ):

            if self.pool is None:

                self.pool = ThreadPoolExecutor(
                    max_workers=1,
                    thread_name_prefix="SC-KWin"
                )

            self.request_generation = self.generation

            self.future = self.pool.submit(
                self.worker.sample,
                self.reset_pending
            )

            self.reset_pending = False
            self.next_query = now + self.INTERVAL

        if qt_minimized:
            return False

        return (
            self.state is False
            and 0 <= now - self.sampled <= self.EXPIRY
        )

    def status(self):

        age = (
            round(
                time.monotonic() - self.sampled,
                3
            )
            if self.sampled
            else None
        )

        return {
            "provider": (
                "KWin D-Bus"
                if self.required
                else "Native Qt"
            ),
            "dependency_available": self.available,
            "active": self.active,
            "minimized": self.state,
            "sample_age_seconds": age,
            "request_pending": self.future is not None,
            "uuid": self.identifier,
            "error": self.error
        }

    def close(self):

        if self.closed:
            return

        self.closed = True
        self.active = False
        self.invalidate()

        if self.pool is not None:

            try:

                self.pool.submit(
                    self.worker.close
                ).result()

            finally:

                self.pool.shutdown(
                    wait=True,
                    cancel_futures=True
                )

                self.pool = None
                self.future = None
