import sys
import threading
import time

IS_WINDOWS = sys.platform == "win32"
mouse_lock = threading.RLock()


def _interpolate_points(points, step_px: float = 4.0):
    out = [points[0]]
    for (x0, y0), (x1, y1) in zip(points[:-1], points[1:]):
        dist = ((x1 - x0) ** 2 + (y1 - y0) ** 2) ** 0.5
        steps = max(1, int(dist / step_px))
        for i in range(1, steps + 1):
            t = i / steps
            out.append((round(x0 + (x1 - x0) * t), round(y0 + (y1 - y0) * t)))
    return out


if IS_WINDOWS:
    import ctypes
    from ctypes import wintypes

    user32 = ctypes.WinDLL("user32", use_last_error=True)
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except Exception:
        user32.SetProcessDPIAware()

    class KEYBDINPUT(ctypes.Structure):
        _fields_ = [
            ("wVk", wintypes.WORD),
            ("wScan", wintypes.WORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class MOUSEINPUT(ctypes.Structure):
        _fields_ = [
            ("dx", wintypes.LONG),
            ("dy", wintypes.LONG),
            ("mouseData", wintypes.DWORD),
            ("dwFlags", wintypes.DWORD),
            ("time", wintypes.DWORD),
            ("dwExtraInfo", ctypes.c_size_t),
        ]

    class HARDWAREINPUT(ctypes.Structure):
        _fields_ = [
            ("uMsg", wintypes.DWORD),
            ("wParamL", wintypes.WORD),
            ("wParamH", wintypes.WORD),
        ]

    class INPUT_UNION(ctypes.Union):
        _fields_ = [
            ("ki", KEYBDINPUT),
            ("mi", MOUSEINPUT),
            ("hi", HARDWAREINPUT),
        ]

    class INPUT(ctypes.Structure):
        _anonymous_ = ("u",)
        _fields_ = [
            ("type", wintypes.DWORD),
            ("u", INPUT_UNION),
        ]

    user32.SendInput.argtypes = [wintypes.UINT, ctypes.POINTER(INPUT), ctypes.c_int]
    user32.SendInput.restype = wintypes.UINT
    user32.SetCursorPos.argtypes = [ctypes.c_int, ctypes.c_int]
    user32.SetCursorPos.restype = wintypes.BOOL
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetSystemMetrics.restype = ctypes.c_int
    user32.VkKeyScanW.argtypes = [wintypes.WCHAR]
    user32.VkKeyScanW.restype = ctypes.c_short
    user32.MapVirtualKeyW.argtypes = [wintypes.UINT, wintypes.UINT]
    user32.MapVirtualKeyW.restype = wintypes.UINT
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.OpenClipboard.restype = wintypes.BOOL
    user32.EmptyClipboard.argtypes = []
    user32.EmptyClipboard.restype = wintypes.BOOL
    user32.SetClipboardData.argtypes = [wintypes.UINT, wintypes.HANDLE]
    user32.SetClipboardData.restype = wintypes.HANDLE
    user32.CloseClipboard.argtypes = []
    user32.CloseClipboard.restype = wintypes.BOOL

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = wintypes.HGLOBAL
    kernel32.GlobalLock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [wintypes.HGLOBAL]
    kernel32.GlobalUnlock.restype = wintypes.BOOL

    class POINT(ctypes.Structure):
        _fields_ = [("x", ctypes.c_long), ("y", ctypes.c_long)]

    user32.GetCursorPos.argtypes = [ctypes.POINTER(POINT)]
    user32.GetCursorPos.restype = wintypes.BOOL

    def get_display_session() -> str:
        return "windows"

    def get_monitor_origin() -> tuple[int, int]:
        return (int(user32.GetSystemMetrics(76)), int(user32.GetSystemMetrics(77)))

    def get_cursor_position() -> tuple[int, int] | None:
        pt = POINT()
        if user32.GetCursorPos(ctypes.byref(pt)):
            return (int(pt.x), int(pt.y))
        return None

    def get_screen_size():
        return user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)

    def get_foreground_window_rect():
        """Return (x, y, w, h) of the active foreground window clamped to screen bounds, or None."""
        try:
            hwnd = user32.GetForegroundWindow()
            if not hwnd:
                return None
            rect = wintypes.RECT()
            if not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
                return None
            sw, sh = get_screen_size()
            x1 = max(0, min(sw, rect.left))
            y1 = max(0, min(sh, rect.top))
            x2 = max(0, min(sw, rect.right))
            y2 = max(0, min(sh, rect.bottom))
            if x2 <= x1 or y2 <= y1:
                return None
            return (int(x1), int(y1), int(x2 - x1), int(y2 - y1))
        except Exception:
            return None

    def click(x: int, y: int, button: str = "left", delay: float = 0.2):
        if button not in ("left", "right"):
            raise ValueError("Button must be left or right")
        if not isinstance(x, int) or not isinstance(y, int):
            raise TypeError("Coordinates must be integers")
        if delay < 0:
            raise ValueError("Delay cannot be negative")
        width, height = get_screen_size()
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("Coordinates outside screen")
        down, up = (0x0002, 0x0004) if button == "left" else (0x0008, 0x0010)
        with mouse_lock:
            if not user32.SetCursorPos(x, y):
                raise ctypes.WinError(ctypes.get_last_error())
            time.sleep(delay)
            user32.mouse_event(down, 0, 0, 0, 0)
            try:
                time.sleep(0.05)
            finally:
                user32.mouse_event(up, 0, 0, 0, 0)

    def move_cursor(x: int, y: int):
        width, height = get_screen_size()
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("Coordinates outside screen")
        with mouse_lock:
            if not user32.SetCursorPos(x, y):
                raise ctypes.WinError(ctypes.get_last_error())

    def press_key(key: int, delay: float = 0.05):
        with mouse_lock:
            user32.keybd_event(key, 0, 0, 0)
            try:
                time.sleep(delay)
            finally:
                user32.keybd_event(key, 0, 0x0002, 0)

    def press_keys(*keys: int, delay: float = 0.05):
        with mouse_lock:
            for key in keys:
                user32.keybd_event(key, 0, 0, 0)
            try:
                time.sleep(delay)
            finally:
                for key in reversed(keys):
                    user32.keybd_event(key, 0, 0x0002, 0)

    def long_press_key(key: int, duration: float = 2.0):
        with mouse_lock:
            user32.keybd_event(key, 0, 0, 0)
            try:
                time.sleep(duration)
            finally:
                user32.keybd_event(key, 0, 0x0002, 0)

    def _send_vk(vk: int, keyup: bool = False):
        scan = user32.MapVirtualKeyW(vk, 0)
        flags = 0x0002 if keyup else 0
        inp = INPUT(type=1, ki=KEYBDINPUT(vk, scan, flags, 0, 0))
        if user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT)) != 1:
            error = ctypes.get_last_error()
            raise RuntimeError(f"SendInput failed for vk={vk}: error={error}")

    def type_text(text: str, interval: float = 0.03):
        with mouse_lock:
            for char in text:
                if char == "\n":
                    _send_vk(0x0D, keyup=False)
                    time.sleep(0.01)
                    _send_vk(0x0D, keyup=True)
                    time.sleep(interval)
                    continue
                if char == "\t":
                    _send_vk(0x09, keyup=False)
                    time.sleep(0.01)
                    _send_vk(0x09, keyup=True)
                    time.sleep(interval)
                    continue
                if char == " ":
                    _send_vk(0x20, keyup=False)
                    time.sleep(0.01)
                    _send_vk(0x20, keyup=True)
                    time.sleep(interval)
                    continue
                if char == "\r":
                    continue
                code = ord(char)
                if code > 0xFFFF:
                    raise ValueError("Characters outside the BMP are not supported")

                vk_res = user32.VkKeyScanW(char)
                if vk_res != -1:
                    vk = vk_res & 0xFF
                    shift_state = (vk_res >> 8) & 0xFF
                    # Only use VK path when no AltGr/Ctrl modifier is required
                    if shift_state in (0, 1):
                        if shift_state == 1:
                            _send_vk(0x10, keyup=False)
                            time.sleep(0.008)
                        try:
                            _send_vk(vk, keyup=False)
                            time.sleep(0.012)
                            _send_vk(vk, keyup=True)
                        finally:
                            if shift_state == 1:
                                time.sleep(0.008)
                                _send_vk(0x10, keyup=True)
                        time.sleep(interval)
                        continue

                down = INPUT(type=1, ki=KEYBDINPUT(0, code, 0x0004, 0, 0))
                up = INPUT(type=1, ki=KEYBDINPUT(0, code, 0x0006, 0, 0))
                if user32.SendInput(1, ctypes.byref(down), ctypes.sizeof(INPUT)) != 1:
                    error = ctypes.get_last_error()
                    raise RuntimeError(f"SendInput keydown failed: error={error}")
                time.sleep(0.008)
                if user32.SendInput(1, ctypes.byref(up), ctypes.sizeof(INPUT)) != 1:
                    error = ctypes.get_last_error()
                    raise RuntimeError(f"SendInput keyup failed: error={error}")
                time.sleep(interval)

    def set_clipboard_text(text: str):
        normalized = text.replace("\r\n", "\n").replace("\r", "\n").replace("\n", "\r\n")
        data = normalized.encode("utf-16-le") + b"\x00\x00"
        hmem = kernel32.GlobalAlloc(0x0042, len(data))
        if not hmem:
            raise ctypes.WinError(ctypes.get_last_error())
        ptr = kernel32.GlobalLock(hmem)
        if not ptr:
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            ctypes.memmove(ptr, data, len(data))
        finally:
            kernel32.GlobalUnlock(hmem)
        if not user32.OpenClipboard(None):
            raise ctypes.WinError(ctypes.get_last_error())
        try:
            if not user32.EmptyClipboard():
                raise ctypes.WinError(ctypes.get_last_error())
            if not user32.SetClipboardData(13, hmem):
                raise ctypes.WinError(ctypes.get_last_error())
        finally:
            user32.CloseClipboard()

    def _send_mouse_input(x: int, y: int, flags: int):
        width, height = get_screen_size()
        abs_x = max(0, min(65535, int(round(x * 65535 / max(1, width - 1)))))
        abs_y = max(0, min(65535, int(round(y * 65535 / max(1, height - 1)))))
        inp = INPUT(
            type=0,
            mi=MOUSEINPUT(
                dx=abs_x,
                dy=abs_y,
                mouseData=0,
                dwFlags=flags | 0x8000,
                time=0,
                dwExtraInfo=0,
            ),
        )
        user32.SendInput(1, ctypes.byref(inp), ctypes.sizeof(INPUT))
    def drag(start_x: int, start_y: int, end_x: int, end_y: int, duration: float = 0.4, click_first: bool = True):
        if duration <= 0:
            raise ValueError("Duration must be positive")
        width, height = get_screen_size()
        if not (0 <= start_x < width and 0 <= start_y < height and 0 <= end_x < width and 0 <= end_y < height):
            raise ValueError("Coordinates outside screen")
        steps = max(2, int(duration * 60))
        with mouse_lock:
            _send_mouse_input(start_x, start_y, 0x0001)
            time.sleep(0.02)
            if click_first:
                _send_mouse_input(start_x, start_y, 0x0002)
                time.sleep(0.01)
                _send_mouse_input(start_x, start_y, 0x0004)
                time.sleep(0.04)
            _send_mouse_input(start_x, start_y, 0x0002)
            try:
                for i in range(1, steps + 1):
                    x = round(start_x + (end_x - start_x) * i / steps)
                    y = round(start_y + (end_y - start_y) * i / steps)
                    _send_mouse_input(x, y, 0x0001)
                    time.sleep(duration / steps)
            finally:
                _send_mouse_input(end_x, end_y, 0x0004)

    def paint_tool(points: list = None, start_x: int = None, start_y: int = None, end_x: int = None, end_y: int = None, duration: float = None):
        """Double-tap-and-drag using real SendInput absolute move events so Windows Paint draws reliably."""
        if not points and None not in (start_x, start_y, end_x, end_y):
            points = [[start_x, start_y], [end_x, end_y]]
        if not points or len(points) < 2:
            raise ValueError("paint_tool requires at least 2 points [[x1, y1], [x2, y2], ...]")

        width, height = get_screen_size()
        cleaned = [
            (max(0, min(width - 1, int(round(p[0])))), max(0, min(height - 1, int(round(p[1])))))
            for p in points
            if isinstance(p, (list, tuple)) and len(p) >= 2
        ]
        if len(cleaned) < 2:
            raise ValueError("paint_tool requires at least 2 valid [x, y] points")

        dense = _interpolate_points(cleaned, step_px=4.0)
        delay = max(0.002, duration / max(1, len(dense) - 1)) if duration and duration > 0 else 0.005

        with mouse_lock:
            sx, sy = dense[0]
            _send_mouse_input(sx, sy, 0x0001)
            time.sleep(0.08)
            _send_mouse_input(sx, sy, 0x0002)
            time.sleep(0.03)
            _send_mouse_input(sx, sy, 0x0004)
            time.sleep(0.06)
            _send_mouse_input(sx, sy, 0x0002)
            time.sleep(0.04)
            try:
                for x, y in dense[1:]:
                    _send_mouse_input(x, y, 0x0001)
                    time.sleep(delay)
            finally:
                ex, ey = dense[-1]
                time.sleep(0.04)
                _send_mouse_input(ex, ey, 0x0004)
        return cleaned

    def scroll(direction: str = "down", amount: int = 500, x: int | None = None, y: int | None = None):
        direction = direction.lower()
        if direction not in ("up", "down"):
            raise ValueError("Direction must be 'up' or 'down'")
        step = abs(int(amount))
        if step == 0:
            return
        delta = step if step >= 120 else step * 120
        if direction == "down":
            delta = -delta
        with mouse_lock:
            if x is not None and y is not None:
                move_cursor(int(x), int(y))
                time.sleep(0.05)
            user32.mouse_event(0x0800, 0, 0, delta & 0xFFFFFFFF, 0)

else:
    import os
    import shutil
    import subprocess
    import tempfile

    _pyautogui_mod = None
    _pyperclip_mod = None

    def _get_pyautogui():
        global _pyautogui_mod
        if _pyautogui_mod is None:
            import pyautogui as _pg
            _pyautogui_mod = _pg
        return _pyautogui_mod

    def _get_pyperclip():
        global _pyperclip_mod
        if _pyperclip_mod is None:
            import pyperclip as _pc
            _pyperclip_mod = _pc
        return _pyperclip_mod

    def _is_wayland() -> bool:
        return bool(os.environ.get("WAYLAND_DISPLAY")) or os.environ.get("XDG_SESSION_TYPE", "").lower() == "wayland"

    def _uri_to_local_path(uri: str) -> str:
        """Convert a file:// URI returned by XDG Portal to a decoded local filesystem path."""
        from urllib.parse import unquote, urlparse
        from urllib.request import url2pathname
        parsed = urlparse(uri)
        if parsed.scheme and parsed.scheme != "file":
            raise RuntimeError(f"Unsupported screenshot URI scheme: {parsed.scheme}")
        return url2pathname(unquote(parsed.path))

    def _image_file_to_png_bytes(path: str) -> bytes:
        """Read an image file returned by the portal and return valid PNG bytes."""
        import io
        from PIL import Image
        if not os.path.exists(path) or os.path.getsize(path) == 0:
            raise RuntimeError(f"Portal screenshot file missing or empty: {path}")
        with Image.open(path) as img:
            buf = io.BytesIO()
            img.convert("RGB").save(buf, format="PNG")
            return buf.getvalue()

    async def _xdg_portal_screenshot_async(timeout: float = 15.0, interactive: bool = False) -> bytes:
        """Capture full screen asynchronously via org.freedesktop.portal.Screenshot over D-Bus."""
        if not os.environ.get("DBUS_SESSION_BUS_ADDRESS"):
            # Some sessions still expose $XDG_RUNTIME_DIR/bus without the env var set
            runtime_dir = os.environ.get("XDG_RUNTIME_DIR", "")
            bus_path = os.path.join(runtime_dir, "bus") if runtime_dir else ""
            if not (bus_path and os.path.exists(bus_path)):
                raise RuntimeError("D-Bus session bus is unavailable (DBUS_SESSION_BUS_ADDRESS not set).")

        import asyncio
        import uuid
        try:
            from dbus_next import Message, MessageType, Variant
            from dbus_next.aio import MessageBus
        except ImportError as exc:
            raise RuntimeError("dbus-next is not installed (optional dependency for XDG Desktop Portal).") from exc

        bus = await MessageBus().connect()
        try:
            unique_name = bus.unique_name.lstrip(":").replace(".", "_")
            token = f"livin_{uuid.uuid4().hex}"
            expected_handle = f"/org/freedesktop/portal/desktop/request/{unique_name}/{token}"
            active_handles = {expected_handle}

            loop = asyncio.get_running_loop()
            response_future: asyncio.Future = loop.create_future()

            def _on_signal(msg):
                if (
                    msg.message_type == MessageType.SIGNAL
                    and msg.interface == "org.freedesktop.portal.Request"
                    and msg.member == "Response"
                    and msg.path in active_handles
                    and not response_future.done()
                ):
                    response_future.set_result(msg.body)
                return False

            bus.add_message_handler(_on_signal)

            # Subscribe to Request.Response BEFORE calling Screenshot() to prevent race conditions.
            match_rule = (
                "type='signal',"
                "interface='org.freedesktop.portal.Request',"
                "member='Response',"
                "sender='org.freedesktop.portal.Desktop'"
            )
            add_match = await bus.call(
                Message(
                    destination="org.freedesktop.DBus",
                    path="/org/freedesktop/DBus",
                    interface="org.freedesktop.DBus",
                    member="AddMatch",
                    signature="s",
                    body=[match_rule],
                )
            )
            if add_match.message_type == MessageType.ERROR:
                raise RuntimeError(f"D-Bus AddMatch failed: {add_match.body}")

            # Invoke org.freedesktop.portal.Screenshot.Screenshot(parent_window, options)
            call_msg = Message(
                destination="org.freedesktop.portal.Desktop",
                path="/org/freedesktop/portal/desktop",
                interface="org.freedesktop.portal.Screenshot",
                member="Screenshot",
                signature="sa{sv}",
                body=[
                    "",
                    {
                        "handle_token": Variant("s", token),
                        "interactive": Variant("b", bool(interactive)),
                    },
                ],
            )
            reply = await asyncio.wait_for(bus.call(call_msg), timeout=min(5.0, timeout))
            if reply.message_type == MessageType.ERROR:
                err_name = reply.error_name or "DBusError"
                err_detail = reply.body[0] if reply.body else ""
                raise RuntimeError(f"XDG Portal Screenshot call failed ({err_name}): {err_detail}")

            if reply.body and isinstance(reply.body[0], str):
                active_handles.add(reply.body[0])

            # Wait for the user/compositor Response signal.
            code, results = await asyncio.wait_for(response_future, timeout=timeout)
            if code == 1:
                raise PermissionError("XDG Portal screenshot cancelled by user.")
            if code != 0:
                raise PermissionError(f"XDG Portal screenshot denied by desktop policy or user (response code {code}).")

            uri_val = results.get("uri") if isinstance(results, dict) else None
            uri = uri_val.value if hasattr(uri_val, "value") else uri_val
            if not isinstance(uri, str) or not uri.strip():
                raise RuntimeError("XDG Portal returned no screenshot URI.")

            file_path = _uri_to_local_path(uri.strip())
            try:
                return _image_file_to_png_bytes(file_path)
            finally:
                # Only remove files created in the system temp directory.
                try:
                    tmp_root = os.path.abspath(tempfile.gettempdir())
                    if os.path.abspath(file_path).startswith(tmp_root + os.sep) and os.path.exists(file_path):
                        os.unlink(file_path)
                except Exception:
                    pass
        finally:
            try:
                bus.disconnect()
            except Exception:
                pass

    def _xdg_portal_screenshot_png(timeout: float = 15.0, interactive: bool = False) -> bytes:
        """Run the async XDG Portal screenshot without blocking an existing event loop."""
        import asyncio
        try:
            asyncio.get_running_loop()
            in_running_loop = True
        except RuntimeError:
            in_running_loop = False

        if not in_running_loop:
            return asyncio.run(_xdg_portal_screenshot_async(timeout=timeout, interactive=interactive))

        outcome: dict = {}

        def _runner():
            try:
                outcome["png"] = asyncio.run(_xdg_portal_screenshot_async(timeout=timeout, interactive=interactive))
            except Exception as exc:
                outcome["error"] = exc

        worker = threading.Thread(target=_runner, daemon=True)
        worker.start()
        worker.join(timeout=timeout + 2.0)
        if worker.is_alive():
            raise TimeoutError("XDG Portal screenshot timed out.")
        if "error" in outcome:
            raise outcome["error"]
        if "png" not in outcome:
            raise RuntimeError("XDG Portal screenshot returned no data.")
        return outcome["png"]

    _linux_capture_state: dict = {
        "preferred_backend": None,
        "pyautogui_unavailable": False,
        "portal_unavailable": False,
        "failed_tools": set(),
    }

    def _linux_capture_full_png(save_path: str | None = None) -> bytes:
        """Capture full screen silently in the background on Linux: PyAutoGUI first, then XDG Portal, then silent CLI fallbacks."""
        last_err = None
        wayland = _is_wayland()

        # 1) Primary: lazy PyAutoGUI screenshot (completely silent in background, in-memory, no flash/sound/notification).
        if not _linux_capture_state["pyautogui_unavailable"]:
            try:
                import io
                img = _get_pyautogui().screenshot()
                buf = io.BytesIO()
                img.save(buf, format="PNG")
                png_bytes = buf.getvalue()
                _linux_capture_state["preferred_backend"] = "pyautogui"
                if save_path:
                    os.makedirs(os.path.dirname(os.path.abspath(save_path)), exist_ok=True)
                    with open(save_path, "wb") as f:
                        f.write(png_bytes)
                return png_bytes
            except Exception as exc:
                last_err = f"pyautogui: {exc}"
                err_low = str(exc).lower()
                if any(tok in err_low for tok in ("authorization required", "displayconnectionerror", "no display", "cannot open display", "not installed", "no module named")):
                    _linux_capture_state["pyautogui_unavailable"] = True

        # 2) Secondary: XDG Desktop Portal with interactive=False (Wayland/X11 secure silent capture).
        if not _linux_capture_state["portal_unavailable"]:
            try:
                png_bytes = _xdg_portal_screenshot_png(timeout=15.0, interactive=False)
                _linux_capture_state["preferred_backend"] = "xdg_portal"
                if save_path:
                    os.makedirs(os.path.dirname(os.path.abspath(save_path)), exist_ok=True)
                    with open(save_path, "wb") as f:
                        f.write(png_bytes)
                return png_bytes
            except PermissionError:
                # Respect Wayland/GNOME security policy: do NOT fall back to other tools after explicit denial/cancellation.
                raise
            except Exception as exc:
                last_err = f"XDG Portal: {exc}"
                err_low = str(exc).lower()
                if any(tok in err_low for tok in ("not installed", "unavailable", "serviceunknown", "no such interface")):
                    _linux_capture_state["portal_unavailable"] = True

        # 3) Fallback CLI utilities in Wayland / X11 priority order (prefer silent/background modes).
        use_direct = bool(save_path)
        target_path = os.path.abspath(save_path) if use_direct else None
        tmp_path = None
        if use_direct:
            os.makedirs(os.path.dirname(target_path), exist_ok=True)
            out_path = target_path
        else:
            fd, tmp_path = tempfile.mkstemp(suffix=".png", prefix="livin_cap_")
            os.close(fd)
            out_path = tmp_path

        try:
            cmds = []
            if wayland:
                if shutil.which("grim"):
                    cmds.append(["grim", out_path])
                if shutil.which("spectacle"):
                    # -b (background/no GUI), -n (no notification)
                    cmds.append(["spectacle", "-b", "-n", "-o", out_path])
                if shutil.which("gnome-screenshot"):
                    cmds.append(["gnome-screenshot", "-f", out_path])
            else:
                if shutil.which("scrot"):
                    cmds.append(["scrot", "-o", out_path])
                if shutil.which("import"):
                    cmds.append(["import", "-window", "root", out_path])
                if shutil.which("gnome-screenshot"):
                    cmds.append(["gnome-screenshot", "-f", out_path])

            for cmd in cmds:
                tool_name = cmd[0]
                if tool_name in _linux_capture_state["failed_tools"]:
                    continue
                try:
                    res = subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=10)
                    if res.returncode == 0 and os.path.exists(out_path) and os.path.getsize(out_path) > 0:
                        _linux_capture_state["preferred_backend"] = tool_name
                        with open(out_path, "rb") as f:
                            return f.read()
                    err_text = res.stderr.decode("utf-8", errors="replace").strip()
                    last_err = f"{tool_name}: {err_text or f'exit {res.returncode}'}"
                    _linux_capture_state["failed_tools"].add(tool_name)
                except Exception as exc:
                    last_err = f"{tool_name}: {exc}"
                    _linux_capture_state["failed_tools"].add(tool_name)

            if wayland:
                hint = (
                    "Silent screenshot capture is not available on this Wayland session. "
                    "Ensure xdg-desktop-portal + xdg-desktop-portal-gnome (or your DE's portal backend) "
                    "and python package 'dbus-next' are installed, or switch to an X11 session for PyAutoGUI."
                )
            else:
                hint = (
                    "Install PyAutoGUI dependencies (python3-tk python3-dev scrot) or "
                    "xdg-desktop-portal + a desktop backend (plus 'dbus-next')."
                )
            raise RuntimeError(f"Linux screenshot failed ({last_err}). {hint}")
        finally:
            if tmp_path is not None:
                try:
                    if os.path.exists(tmp_path):
                        os.unlink(tmp_path)
                except Exception:
                    pass

    _VK_TO_KEY = {
        0x08: "backspace",
        0x09: "tab",
        0x0D: "enter",
        0x10: "shift",
        0x11: "ctrl",
        0x12: "alt",
        0x1B: "esc",
        0x20: "space",
        0x25: "left",
        0x26: "up",
        0x27: "right",
        0x28: "down",
        0x2E: "delete",
        0x5B: "win",
        0x5C: "winright",
    }

    _XDO_KEY_MAP = {
        "backspace": "BackSpace",
        "tab": "Tab",
        "enter": "Return",
        "return": "Return",
        "shift": "Shift_L",
        "ctrl": "Control_L",
        "alt": "Alt_L",
        "esc": "Escape",
        "escape": "Escape",
        "space": "space",
        "left": "Left",
        "up": "Up",
        "right": "Right",
        "down": "Down",
        "delete": "Delete",
        "win": "Super_L",
        "winright": "Super_R",
    }

    def _vk_to_name(key):
        if isinstance(key, str):
            return key.lower()
        if key in _VK_TO_KEY:
            return _VK_TO_KEY[key]
        if isinstance(key, int) and (0x30 <= key <= 0x39 or 0x41 <= key <= 0x5A):
            return chr(key).lower()
        raise ValueError(f"Unsupported key code on Linux: {key}")

    def _to_xdo_key(name: str) -> str:
        low = name.lower()
        return _XDO_KEY_MAP.get(low, low)

    def get_display_session() -> str:
        if _is_wayland():
            return "wayland"
        if os.environ.get("DISPLAY"):
            return "x11"
        return "unknown"

    def get_monitor_origin() -> tuple[int, int]:
        return (0, 0)

    def get_cursor_position() -> tuple[int, int] | None:
        if _has_xdotool():
            try:
                import re
                out = subprocess.check_output(
                    ["xdotool", "getmouselocation"], stderr=subprocess.DEVNULL, timeout=2
                ).decode(errors="replace")
                mx = re.search(r"x:(-?\d+)", out)
                my = re.search(r"y:(-?\d+)", out)
                if mx and my:
                    return (int(mx.group(1)), int(my.group(1)))
            except Exception:
                pass
        if not _linux_capture_state["pyautogui_unavailable"]:
            try:
                pos = _get_pyautogui().position()
                return (int(pos.x), int(pos.y))
            except Exception:
                pass
        return None

    def get_foreground_window_rect():
        """Not supported on Linux without window-manager-specific tools; returns None."""
        return None

    def get_screen_size():
        import re
        # 1) Prefer PyAutoGUI size so normalized coordinates match click()/moveTo() logical space exactly.
        if not _linux_capture_state["pyautogui_unavailable"]:
            try:
                size = _get_pyautogui().size()
                if size.width > 0 and size.height > 0:
                    return int(size.width), int(size.height)
            except Exception as exc:
                err_low = str(exc).lower()
                if any(tok in err_low for tok in ("authorization required", "displayconnectionerror", "no display", "cannot open display")):
                    _linux_capture_state["pyautogui_unavailable"] = True
        # 2) xdotool getdisplaygeometry (matches xdotool mousemove logical space).
        if shutil.which("xdotool"):
            try:
                out = subprocess.check_output(["xdotool", "getdisplaygeometry"], stderr=subprocess.DEVNULL, timeout=3).decode().strip()
                parts = out.split()
                if len(parts) == 2:
                    return int(parts[0]), int(parts[1])
            except Exception:
                pass
        # 3) xrandr --current (match "current W x H" with spaces around 'x' — fixes wrong resolution bug!).
        if shutil.which("xrandr"):
            try:
                out = subprocess.check_output(["xrandr", "--current"], stderr=subprocess.DEVNULL, timeout=3).decode(errors="replace")
                m = re.search(r"current\s+(\d{3,5})\s*x\s*(\d{3,5})", out)
                if m:
                    return int(m.group(1)), int(m.group(2))
            except Exception:
                pass
        # 4) wlr-randr (match active "(current)" mode on Wayland).
        if shutil.which("wlr-randr"):
            try:
                out = subprocess.check_output(["wlr-randr"], stderr=subprocess.DEVNULL, timeout=3).decode(errors="replace")
                m = re.search(r"(\d{3,5})x(\d{3,5})\s+px[^\n]*\(current\)", out)
                if m:
                    return int(m.group(1)), int(m.group(2))
            except Exception:
                pass
        # 5) Final fallback: measure captured screenshot dimensions.
        import io
        from PIL import Image
        data = _linux_capture_full_png()
        with Image.open(io.BytesIO(data)) as img:
            return int(img.width), int(img.height)

    def _has_xdotool() -> bool:
        return bool(shutil.which("xdotool")) and not _is_wayland()

    def _has_ydotool() -> bool:
        return bool(shutil.which("ydotool"))

    def click(x: int, y: int, button: str = "left", delay: float = 0.2):
        if button not in ("left", "right"):
            raise ValueError("Button must be left or right")
        if not isinstance(x, int) or not isinstance(y, int):
            raise TypeError("Coordinates must be integers")
        if delay < 0:
            raise ValueError("Delay cannot be negative")
        width, height = get_screen_size()
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("Coordinates outside screen")
        btn_num = "1" if button == "left" else "3"
        with mouse_lock:
            if _has_xdotool():
                subprocess.run(["xdotool", "mousemove", str(x), str(y)], check=True)
                time.sleep(delay)
                subprocess.run(["xdotool", "click", btn_num], check=True)
                return
            if _has_ydotool():
                subprocess.run(["ydotool", "mousemove", "--absolute", "-x", str(x), "-y", str(y)], check=True)
                time.sleep(delay)
                subprocess.run(["ydotool", "click", "0xC0" if button == "left" else "0xC1"], check=True)
                return
            if _is_wayland():
                raise RuntimeError(
                    "Wayland mouse input is unavailable: install and start 'ydotool' (ydotoold) "
                    "or switch to an X11 session for accurate clicks."
                )
            pg = _get_pyautogui()
            pg.moveTo(x, y)
            time.sleep(delay)
            pg.click(x=x, y=y, button=button)

    def move_cursor(x: int, y: int):
        width, height = get_screen_size()
        if not (0 <= x < width and 0 <= y < height):
            raise ValueError("Coordinates outside screen")
        with mouse_lock:
            if _has_xdotool():
                subprocess.run(["xdotool", "mousemove", str(x), str(y)], check=True)
                return
            if _has_ydotool():
                subprocess.run(["ydotool", "mousemove", "--absolute", "-x", str(x), "-y", str(y)], check=True)
                return
            if _is_wayland():
                raise RuntimeError(
                    "Wayland cursor movement is unavailable: install and start 'ydotool' (ydotoold) "
                    "or switch to an X11 session."
                )
            _get_pyautogui().moveTo(x, y)

    def press_key(key: int, delay: float = 0.05):
        name = _vk_to_name(key)
        with mouse_lock:
            if _has_xdotool():
                subprocess.run(["xdotool", "key", "--delay", str(max(10, int(delay * 1000))), _to_xdo_key(name)], check=True)
                return
            pg = _get_pyautogui()
            pg.keyDown(name)
            try:
                time.sleep(delay)
            finally:
                pg.keyUp(name)

    def press_keys(*keys: int, delay: float = 0.05):
        names = [_vk_to_name(k) for k in keys]
        with mouse_lock:
            if _has_xdotool():
                combo = "+".join(_to_xdo_key(n) for n in names)
                subprocess.run(["xdotool", "key", "--delay", str(max(10, int(delay * 1000))), combo], check=True)
                return
            pg = _get_pyautogui()
            for name in names:
                pg.keyDown(name)
            try:
                time.sleep(delay)
            finally:
                for name in reversed(names):
                    pg.keyUp(name)

    def long_press_key(key: int, duration: float = 2.0):
        name = _vk_to_name(key)
        with mouse_lock:
            if _has_xdotool():
                xkey = _to_xdo_key(name)
                subprocess.run(["xdotool", "keydown", xkey], check=True)
                try:
                    time.sleep(duration)
                finally:
                    subprocess.run(["xdotool", "keyup", xkey], check=False)
                return
            pg = _get_pyautogui()
            pg.keyDown(name)
            try:
                time.sleep(duration)
            finally:
                pg.keyUp(name)

    def type_text(text: str, interval: float = 0.035):
        with mouse_lock:
            if _has_xdotool():
                subprocess.run(["xdotool", "type", "--delay", str(max(10, int(interval * 1000))), "--", text], check=True)
                return
            if _has_ydotool():
                subprocess.run(["ydotool", "type", "--key-delay", str(max(10, int(interval * 1000))), "--", text], check=True)
                return
            _get_pyautogui().write(text, interval=interval)

    def set_clipboard_text(text: str):
        if _is_wayland() and shutil.which("wl-copy"):
            subprocess.run(["wl-copy"], input=text.encode("utf-8"), check=True)
            return
        if shutil.which("xclip"):
            subprocess.run(["xclip", "-selection", "clipboard"], input=text.encode("utf-8"), check=True)
            return
        if shutil.which("xsel"):
            subprocess.run(["xsel", "--clipboard", "--input"], input=text.encode("utf-8"), check=True)
            return
        _get_pyperclip().copy(text)

    def drag(start_x: int, start_y: int, end_x: int, end_y: int, duration: float = 0.8, click_first: bool = True):
        if duration <= 0:
            raise ValueError("Duration must be positive")
        width, height = get_screen_size()
        if not (0 <= start_x < width and 0 <= start_y < height and 0 <= end_x < width and 0 <= end_y < height):
            raise ValueError("Coordinates outside screen")
        with mouse_lock:
            if _has_xdotool():
                subprocess.run(["xdotool", "mousemove", str(start_x), str(start_y)], check=True)
                time.sleep(0.06)
                if click_first:
                    subprocess.run(["xdotool", "click", "1"], check=True)
                    time.sleep(0.04)
                subprocess.run(["xdotool", "mousedown", "1"], check=True)
                try:
                    steps = max(2, int(duration / 0.02))
                    for i in range(1, steps + 1):
                        t = i / steps
                        cx = round(start_x + (end_x - start_x) * t)
                        cy = round(start_y + (end_y - start_y) * t)
                        subprocess.run(["xdotool", "mousemove", str(cx), str(cy)], check=True)
                        time.sleep(duration / steps)
                finally:
                    subprocess.run(["xdotool", "mouseup", "1"], check=False)
                return
            pg = _get_pyautogui()
            pg.moveTo(start_x, start_y)
            time.sleep(0.06)
            if click_first:
                pg.click(start_x, start_y, button="left")
                time.sleep(0.04)
            pg.mouseDown(start_x, start_y, button="left")
            time.sleep(0.04)
            try:
                pg.moveTo(end_x, end_y, duration=duration)
            finally:
                time.sleep(0.05)
                pg.mouseUp(end_x, end_y, button="left")

    def paint_tool(points: list = None, start_x: int = None, start_y: int = None, end_x: int = None, end_y: int = None, duration: float = None):
        """Double-tap-and-drag fallback for Linux."""
        if not points and None not in (start_x, start_y, end_x, end_y):
            points = [[start_x, start_y], [end_x, end_y]]
        if not points or len(points) < 2:
            raise ValueError("paint_tool requires at least 2 points [[x1, y1], [x2, y2], ...]")

        width, height = get_screen_size()
        cleaned = [
            (max(0, min(width - 1, int(round(p[0])))), max(0, min(height - 1, int(round(p[1])))))
            for p in points
            if isinstance(p, (list, tuple)) and len(p) >= 2
        ]
        if len(cleaned) < 2:
            raise ValueError("paint_tool requires at least 2 valid [x, y] points")

        dense = _interpolate_points(cleaned, step_px=4.0)
        delay = max(0.002, duration / max(1, len(dense) - 1)) if duration and duration > 0 else 0.005

        pg = _get_pyautogui()
        with mouse_lock:
            sx, sy = dense[0]
            pg.moveTo(sx, sy)
            time.sleep(0.06)
            pg.click(sx, sy, button="left")
            time.sleep(0.06)
            pg.mouseDown(sx, sy, button="left")
            try:
                for x, y in dense[1:]:
                    pg.moveTo(x, y)
                    time.sleep(delay)
            finally:
                pg.mouseUp(button="left")
        return cleaned

    def scroll(direction: str = "down", amount: int = 500, x: int | None = None, y: int | None = None):
        direction = direction.lower()
        if direction not in ("up", "down"):
            raise ValueError("Direction must be 'up' or 'down'")
        clicks = max(1, abs(int(amount)) // 120) if abs(int(amount)) >= 120 else max(1, abs(int(amount)))
        with mouse_lock:
            if x is not None and y is not None:
                move_cursor(int(x), int(y))
                time.sleep(0.05)
            if _has_xdotool():
                btn = "5" if direction == "down" else "4"
                subprocess.run(["xdotool", "click", "--repeat", str(clicks), btn], check=True)
                return
            _get_pyautogui().scroll(-clicks if direction == "down" else clicks)


def left_click(x: int, y: int):
    click(x, y, "left")


def right_click(x: int, y: int):
    click(x, y, "right")


def reveal_taskbar(wait_seconds: float = 0.4):
    """Move the cursor completely to the bottom edge of the screen so an auto-hidden taskbar/dock appears."""
    width, height = get_screen_size()
    with mouse_lock:
        move_cursor(width // 2, height - 1)
    time.sleep(max(0.1, float(wait_seconds)))
    return (width // 2, height - 1)


def maximize_active_window():
    """Maximize/expand the currently active foreground window so all UI controls are fully visible."""
    if IS_WINDOWS:
        hwnd = user32.GetForegroundWindow()
        if not hwnd:
            raise RuntimeError("No active foreground window found")
        user32.ShowWindow(hwnd, 3)  # SW_MAXIMIZE
        time.sleep(0.25)
        return {"maximized": True, "hwnd": int(hwnd)}
    press_keys(0x12, 0x79)  # Alt+F10 on most Linux desktops
    time.sleep(0.25)
    return {"maximized": True}


def paste_text(text: str, replace: bool = False):
    with mouse_lock:
        set_clipboard_text(text)
        time.sleep(0.05)
        if replace:
            press_keys(0x11, 0x41)
            time.sleep(0.05)
            press_key(0x08)
            time.sleep(0.05)
        press_keys(0x11, 0x56)
        time.sleep(0.1)

if IS_WINDOWS:
    import struct
    import zlib
    import base64
    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    class BITMAPINFOHEADER(ctypes.Structure):
        _fields_ = [
            ("biSize", wintypes.DWORD),
            ("biWidth", wintypes.LONG),
            ("biHeight", wintypes.LONG),
            ("biPlanes", wintypes.WORD),
            ("biBitCount", wintypes.WORD),
            ("biCompression", wintypes.DWORD),
            ("biSizeImage", wintypes.DWORD),
            ("biXPelsPerMeter", wintypes.LONG),
            ("biYPelsPerMeter", wintypes.LONG),
            ("biClrUsed", wintypes.DWORD),
            ("biClrImportant", wintypes.DWORD)
        ]
    class BITMAPINFO(ctypes.Structure):
        _fields_ = [
            ("bmiHeader", BITMAPINFOHEADER),
            ("bmiColors", wintypes.DWORD * 1)
        ]
    HDC = wintypes.HANDLE
    HBITMAP = wintypes.HANDLE
    HGDIOBJ = wintypes.HANDLE
    user32.GetDC.argtypes = [wintypes.HWND]
    user32.GetDC.restype = HDC
    user32.ReleaseDC.argtypes = [wintypes.HWND,HDC]
    user32.ReleaseDC.restype = ctypes.c_int
    gdi32.CreateCompatibleDC.argtypes = [HDC]
    gdi32.CreateCompatibleDC.restype = HDC
    gdi32.CreateDIBSection.argtypes = [
        HDC,ctypes.POINTER(BITMAPINFO),
        wintypes.UINT,ctypes.POINTER(ctypes.c_void_p),
        wintypes.HANDLE,wintypes.DWORD
    ]
    gdi32.CreateDIBSection.restype = HBITMAP
    gdi32.SelectObject.argtypes = [HDC,HGDIOBJ]
    gdi32.SelectObject.restype = HGDIOBJ
    gdi32.BitBlt.argtypes = [
        HDC,ctypes.c_int,ctypes.c_int,
        ctypes.c_int,ctypes.c_int,
        HDC,ctypes.c_int,ctypes.c_int,
        wintypes.DWORD
    ]
    gdi32.BitBlt.restype = wintypes.BOOL
    gdi32.GdiFlush.argtypes = []
    gdi32.GdiFlush.restype = wintypes.BOOL
    gdi32.DeleteObject.argtypes = [HGDIOBJ]
    gdi32.DeleteObject.restype = wintypes.BOOL
    gdi32.DeleteDC.argtypes = [HDC]
    gdi32.DeleteDC.restype = wintypes.BOOL
    def _png_chunk(kind,data):
        return (
            struct.pack(">I",len(data))
            + kind
            + data
            + struct.pack(">I",zlib.crc32(kind+data)&0xFFFFFFFF)
        )
    def _bgra_to_png(pixels,width,height):
        stride = width*4
        raw = bytearray()
        for y in range(height):
            row = pixels[y*stride:(y+1)*stride]
            rgb = bytearray(width*3)
            rgb[0::3] = row[2::4]
            rgb[1::3] = row[1::4]
            rgb[2::3] = row[0::4]
            raw.append(0)
            raw.extend(rgb)
        header = struct.pack(">IIBBBBB",width,height,8,2,0,0,0)
        return (
            b"\x89PNG\r\n\x1a\n"
            + _png_chunk(b"IHDR",header)
            + _png_chunk(b"IDAT",zlib.compress(raw,1))
            + _png_chunk(b"IEND",b"")
        )
    def screenshot(region=None,save_path=None):
        sw,sh = get_screen_size()
        if region is None:
            x,y,w,h = 0,0,sw,sh
        else:
            x,y,w,h = region
        if not all(isinstance(v,int) for v in (x,y,w,h)):
            raise TypeError("Region values must be integers")
        if w<=0 or h<=0:
            raise ValueError("Invalid screenshot size")
        if x<0 or y<0 or x+w>sw or y+h>sh:
            raise ValueError("Region outside screen")
        screen_dc = None
        memory_dc = None
        bitmap = None
        old_object = None
        try:
            screen_dc = user32.GetDC(None)
            if not screen_dc:
                raise RuntimeError("GetDC failed")
            memory_dc = gdi32.CreateCompatibleDC(screen_dc)
            if not memory_dc:
                raise RuntimeError("CreateCompatibleDC failed")
            info = BITMAPINFO()
            info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
            info.bmiHeader.biWidth = w
            info.bmiHeader.biHeight = -h
            info.bmiHeader.biPlanes = 1
            info.bmiHeader.biBitCount = 32
            info.bmiHeader.biCompression = 0
            bits = ctypes.c_void_p()
            bitmap = gdi32.CreateDIBSection(
                screen_dc,ctypes.byref(info),
                0,ctypes.byref(bits),None,0
            )
            if not bitmap or not bits.value:
                raise RuntimeError("CreateDIBSection failed")
            old_object = gdi32.SelectObject(memory_dc,bitmap)
            if not old_object or old_object==ctypes.c_void_p(-1).value:
                old_object = None
                raise RuntimeError("SelectObject failed")
            success = gdi32.BitBlt(
                memory_dc,0,0,w,h,
                screen_dc,x,y,0x00CC0020|0x40000000
            )
            if not success:
                raise RuntimeError("BitBlt failed")
            gdi32.GdiFlush()
            pixels = ctypes.string_at(bits,w*h*4)
        finally:
            if old_object:
                gdi32.SelectObject(memory_dc,old_object)
            if bitmap:
                gdi32.DeleteObject(bitmap)
            if memory_dc:
                gdi32.DeleteDC(memory_dc)
            if screen_dc:
                user32.ReleaseDC(None,screen_dc)
        image = _bgra_to_png(pixels,w,h)
        if save_path:
            with open(save_path,"wb") as file:
                file.write(image)
        return image
    def screenshot_base64(region=None):
        image = screenshot(region)
        return base64.b64encode(image).decode("utf-8")
    def screenshot_region(x1,y1,x2,y2,save_path=None):
        return screenshot(
            region=(x1,y1,x2-x1,y2-y1),
            save_path=save_path
        )
    def crop_to_screen(x,y,region):
        left,top,width,height = region
        return left+x,top+y
else:
    def screenshot(region=None, save_path=None):
        import io
        from PIL import Image
        if region is None:
            return _linux_capture_full_png(save_path=save_path)
        full_png = _linux_capture_full_png()
        x, y, w, h = region
        if not all(isinstance(v, int) for v in (x, y, w, h)):
            raise TypeError("Region values must be integers")
        if w <= 0 or h <= 0:
            raise ValueError("Invalid screenshot size")
        with Image.open(io.BytesIO(full_png)) as img:
            sw, sh = img.size
            if x < 0 or y < 0 or x + w > sw or y + h > sh:
                raise ValueError("Region outside screen")
            cropped = img.crop((x, y, x + w, y + h))
            buf = io.BytesIO()
            cropped.save(buf, format="PNG")
            data = buf.getvalue()
        if save_path:
            os.makedirs(os.path.dirname(os.path.abspath(save_path)), exist_ok=True)
            with open(save_path, "wb") as file:
                file.write(data)
        return data

    def screenshot_region(x1, y1, x2, y2, save_path=None):
        return screenshot(region=(int(x1), int(y1), int(x2 - x1), int(y2 - y1)), save_path=save_path)

    def crop_to_screen(x, y, region):
        left, top, width, height = region
        return left + x, top + y
def _resolve_capture_region(region=None) -> tuple[int, int, int, int]:
    sw, sh = get_screen_size()
    if region is None:
        return (0, 0, sw, sh)
    x, y, w, h = region
    if not all(isinstance(v, int) for v in (x, y, w, h)):
        raise TypeError("Region values must be integers")
    if w <= 0 or h <= 0:
        raise ValueError("Invalid capture size")
    if x < 0 or y < 0 or x + w > sw or y + h > sh:
        raise ValueError("Region outside screen")
    return (x, y, w, h)


_recorder_lock = threading.RLock()
_recorder_state: dict = {"active": False, "stop_event": None, "thread": None, "path": None, "region": None, "frames": 0, "error": None}


def start_screen_recording(region=None, save_path: str = "recording.mp4", fps: int = 15, duration: float | None = None) -> dict:
    """Record full screen or a cropped region using Win32 GDI (Windows) or PyAutoGUI (Linux), encoded via ffmpeg."""
    import shutil
    import subprocess

    ffmpeg = shutil.which("ffmpeg")
    if not ffmpeg:
        raise RuntimeError("ffmpeg is required for screen recording but was not found on PATH")

    x, y, w, h = _resolve_capture_region(region)
    fps = max(1, min(60, int(fps)))
    out_path = str(save_path)

    with _recorder_lock:
        if _recorder_state["active"]:
            return {
                "success": True,
                "already_recording": True,
                "path": _recorder_state["path"],
                "region": list(_recorder_state["region"]),
            }

        stop_event = threading.Event()
        pix_fmt = "bgra" if IS_WINDOWS else "rgb24"
        cmd = [
            ffmpeg,
            "-y",
            "-loglevel", "error",
            "-f", "rawvideo",
            "-vcodec", "rawvideo",
            "-pix_fmt", pix_fmt,
            "-s", f"{w}x{h}",
            "-r", str(fps),
            "-i", "-",
            "-c:v", "libx264",
            "-preset", "ultrafast",
            "-pix_fmt", "yuv420p",
            "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2",
            out_path,
        ]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stderr=subprocess.PIPE)

        _recorder_state.update({
            "active": True,
            "stop_event": stop_event,
            "thread": None,
            "path": out_path,
            "region": (x, y, w, h),
            "frames": 0,
            "error": None,
            "proc": proc,
        })

    def _record_loop():
        frame_interval = 1.0 / fps
        deadline = (time.monotonic() + float(duration)) if duration and float(duration) > 0 else None
        screen_dc = None
        memory_dc = None
        bitmap = None
        old_object = None
        bits = None
        try:
            if IS_WINDOWS:
                screen_dc = user32.GetDC(None)
                if not screen_dc:
                    raise RuntimeError("GetDC failed")
                memory_dc = gdi32.CreateCompatibleDC(screen_dc)
                if not memory_dc:
                    raise RuntimeError("CreateCompatibleDC failed")
                info = BITMAPINFO()
                info.bmiHeader.biSize = ctypes.sizeof(BITMAPINFOHEADER)
                info.bmiHeader.biWidth = w
                info.bmiHeader.biHeight = -h
                info.bmiHeader.biPlanes = 1
                info.bmiHeader.biBitCount = 32
                info.bmiHeader.biCompression = 0
                bits = ctypes.c_void_p()
                bitmap = gdi32.CreateDIBSection(
                    screen_dc, ctypes.byref(info), 0, ctypes.byref(bits), None, 0
                )
                if not bitmap or not bits.value:
                    raise RuntimeError("CreateDIBSection failed")
                old_object = gdi32.SelectObject(memory_dc, bitmap)
                if not old_object or old_object == ctypes.c_void_p(-1).value:
                    old_object = None
                    raise RuntimeError("SelectObject failed")

            frame_size = w * h * 4
            while not stop_event.is_set():
                if deadline is not None and time.monotonic() >= deadline:
                    break
                t0 = time.monotonic()
                if IS_WINDOWS:
                    ok = gdi32.BitBlt(memory_dc, 0, 0, w, h, screen_dc, x, y, 0x00CC0020 | 0x40000000)
                    if not ok:
                        raise RuntimeError("BitBlt failed during recording")
                    gdi32.GdiFlush()
                    raw_frame = ctypes.string_at(bits, frame_size)
                else:
                    img = pyautogui.screenshot(region=(x, y, w, h)).convert("RGB")
                    raw_frame = img.tobytes()

                if proc.stdin:
                    proc.stdin.write(raw_frame)
                _recorder_state["frames"] += 1

                sleep_for = frame_interval - (time.monotonic() - t0)
                if sleep_for > 0:
                    stop_event.wait(sleep_for)
        except Exception as exc:
            _recorder_state["error"] = str(exc)
        finally:
            if IS_WINDOWS:
                if old_object:
                    gdi32.SelectObject(memory_dc, old_object)
                if bitmap:
                    gdi32.DeleteObject(bitmap)
                if memory_dc:
                    gdi32.DeleteDC(memory_dc)
                if screen_dc:
                    user32.ReleaseDC(None, screen_dc)
            try:
                if proc.stdin:
                    proc.stdin.close()
            except Exception:
                pass
            proc.wait(timeout=15)
            with _recorder_lock:
                _recorder_state["active"] = False

    thread = threading.Thread(target=_record_loop, daemon=True)
    with _recorder_lock:
        _recorder_state["thread"] = thread
    thread.start()

    if duration and float(duration) > 0:
        thread.join(timeout=float(duration) + 20)
        return {
            "success": _recorder_state["error"] is None,
            "path": out_path,
            "region": [x, y, w, h],
            "fps": fps,
            "duration": float(duration),
            "frames": _recorder_state["frames"],
            "error": _recorder_state["error"],
        }

    return {
        "success": True,
        "recording": True,
        "path": out_path,
        "region": [x, y, w, h],
        "fps": fps,
    }


def stop_screen_recording() -> dict:
    """Stop the active Win32 GDI screen recording and finalize the MP4 file."""
    with _recorder_lock:
        stop_event = _recorder_state.get("stop_event")
        thread = _recorder_state.get("thread")
        out_path = _recorder_state.get("path")
        region = _recorder_state.get("region")
        if stop_event is None or thread is None:
            return {"success": False, "error": "No active screen recording"}
        stop_event.set()

    thread.join(timeout=20)
    with _recorder_lock:
        frames = _recorder_state.get("frames", 0)
        error = _recorder_state.get("error")
        _recorder_state["active"] = False
        _recorder_state["stop_event"] = None
        _recorder_state["thread"] = None
    return {
        "success": error is None,
        "recording": False,
        "path": out_path,
        "region": list(region) if region else None,
        "frames": frames,
        "error": error,
    }


def serper_search(query: str, num: int = 5) -> dict:
    """Search the web via Serper.dev using the API key stored in .livin_data/config.json."""
    import json
    import os
    import urllib.request
    from setup_store import get_stored_api_key

    api_key = get_stored_api_key("serper") or os.getenv("SERPER_API_KEY")
    if not api_key:
        raise ValueError("Serper.dev API key not found in .livin_data/config.json or SERPER_API_KEY")

    payload = json.dumps({"q": str(query), "num": max(1, min(10, int(num)))}).encode("utf-8")
    req = urllib.request.Request(
        "https://google.serper.dev/search",
        data=payload,
        headers={
            "X-API-KEY": api_key,
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = json.loads(resp.read().decode("utf-8"))

    results = [
        {
            "title": item.get("title", ""),
            "link": item.get("link", ""),
            "snippet": item.get("snippet", ""),
        }
        for item in raw.get("organic", [])[: max(1, min(10, int(num)))]
    ]
    summary = {"query": query, "results": results}
    print("Serper search results:", summary)
    return summary


def antigravity_small_automation():
    click(27, 27)


if __name__ == "__main__":
    time.sleep(3)
    antigravity_small_automation()
