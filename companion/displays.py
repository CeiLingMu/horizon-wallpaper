"""Pixel bounds and usable desktop area for active Windows monitors."""
import ctypes
from ctypes import wintypes
import sys


def display_areas():
    if sys.platform != "win32":
        return []
    user = ctypes.windll.user32

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("screen", wintypes.RECT),
                    ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    areas = []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HDC,
                                  ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    @callback
    def collect(handle, dc, rect, data):
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        if user.GetMonitorInfoW(ctypes.c_void_p(handle), ctypes.byref(info)):
            s, w = info.screen, info.work
            areas.append([s.right - s.left, s.bottom - s.top, w.left - s.left,
                          w.top - s.top, w.right - s.left, w.bottom - s.top])
        return True

    set_dpi = getattr(user, "SetThreadDpiAwarenessContext", None)
    if set_dpi:
        set_dpi.restype = wintypes.HANDLE
    previous = set_dpi(ctypes.c_void_p(-4)) if set_dpi else None
    try:
        user.EnumDisplayMonitors(None, None, collect, 0)
    finally:
        if previous:
            set_dpi(ctypes.c_void_p(previous))
    return areas
