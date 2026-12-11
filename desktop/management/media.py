# SPDX-License-Identifier: GPL-3.0-only
"""Read-only graphics and multimedia enumeration."""
from pathlib import Path

from .core import text, tool, unavailable

TOOLS = ("vulkaninfo", "eglinfo", "gst-inspect-1.0", "v4l2-ctl")
DECODERS = ("v4l2slh264dec", "v4l2slmpeg2dec", "v4l2slvp8dec", "v4l2slh265dec", "v4l2slvp9dec",
            "v4l2jpegenc", "v4l2convert")


def status():
    drm = [{"node": p.name, "driver": (p / "device/driver").resolve().name
            if (p / "device/driver").exists() else None}
           for p in sorted(Path("/sys/class/drm").glob("renderD*"))]
    video = [{"node": p.name, "name": text(p / "name"), "driver": (p / "device/driver").resolve().name
              if (p / "device/driver").exists() else None}
             for p in sorted(Path("/sys/class/video4linux").glob("video*"))]
    vulkan = tool("vulkaninfo", "--summary", optional=True)
    gst = tool("gst-inspect-1.0", "v4l2codecs", optional=True)
    return {"drm": drm, "video": video, "tools": {name: Path("/usr/bin", name).is_file() for name in TOOLS},
            "vulkan_devices": [line.strip() for line in (vulkan or "").splitlines()
                               if line.strip().startswith(("deviceName", "deviceType", "driverName"))],
            "gstreamer_elements": [name for name in DECODERS if name + ":" in (gst or "") or
                                   " " + name + " " in (gst or "")],
            "capabilities": {"codec_playback": unavailable(
                "Enumeration does not run a decode or playback test.",
                "Инвентаризация не запускает декодирование или воспроизведение.")}}
