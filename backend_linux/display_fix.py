import glob
import os
import socket
import subprocess


def fix_display_access():
    if not hasattr(os, "getuid"):
        return  # not Linux/POSIX
    files = glob.glob(f"/run/user/{os.getuid()}/.mutter-Xwaylandauth.*")
    if not files:
        return  # not a GNOME Wayland session
    auth = files[0]
    os.environ.setdefault("DISPLAY", ":0")
    os.environ["XAUTHORITY"] = auth

    try:
        entries = subprocess.run(
            ["xauth", "-f", auth, "list"],
            capture_output=True,
            text=True,
            check=True,
        ).stdout.split()
        if not entries:
            return
        number = os.environ["DISPLAY"].split(":")[-1].split(".")[0]
        subprocess.run(
            ["xauth", "-f", auth, "add", f"{socket.gethostname()}/unix:{number}", ".", entries[-1]],
            check=True,
        )
    except Exception:
        pass


fix_display_access()
