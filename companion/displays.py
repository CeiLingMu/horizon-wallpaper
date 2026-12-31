"""Pixel bounds and usable desktop area for active Windows monitors."""
import ctypes
from ctypes import wintypes
import sys
import threading
import uuid



def _desktop_view(user):
    find = user.FindWindowExW
    find.restype = wintypes.HWND
    find.argtypes = [wintypes.HWND, wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR]
    for name in ("Progman", "WorkerW"):
        host = None
        while True:
            host = find(None, host, name, None)
            if not host:
                break
            shell = find(host, None, "SHELLDLL_DefView", None)
            if shell:
                icons = find(shell, None, "SysListView32", None)
                if icons:
                    return icons
    return None


def _icon_bounds(user):
    view = _desktop_view(user)
    if not view:
        return None
    if user.IsHungAppWindow(wintypes.HWND(view)):
        return None
    if not user.IsWindowVisible(wintypes.HWND(view)):
        return []
    # MSAA list items are identified by one-based VT_I4 child IDs.
    class Variant(ctypes.Structure):
        _fields_ = [("vt", ctypes.c_ushort), ("reserved", ctypes.c_ushort * 3),
                    ("child", ctypes.c_long), ("padding", ctypes.c_byte * (2 * ctypes.sizeof(ctypes.c_void_p) - 4))]

    # OBJID_CLIENT returns the standard IAccessible interface for the list view.
    ptr = ctypes.c_void_p
    number = ctypes.c_long
    ref = ctypes.POINTER(number)
    obj = ptr()
    iid = (ctypes.c_ubyte * 16).from_buffer_copy(uuid.UUID("618736e0-3c3d-11cf-810c-00aa00389b71").bytes_le)
    ole = ctypes.windll.ole32
    initialized = ole.CoInitializeEx(None, 2)
    if initialized < 0 and initialized != -2147417850:
        return None
    try:
        result = ctypes.windll.oleacc.AccessibleObjectFromWindow(
            wintypes.HWND(view), -4, ctypes.byref(iid), ctypes.byref(obj))
        if result != 0 or not obj.value:
            return None
        table = ctypes.cast(obj, ctypes.POINTER(ctypes.POINTER(ptr)))[0]
        # IUnknown::Release (2), IAccessible::get_accChildCount (8), accLocation (22).
        def method(slot, *args):
            return ctypes.WINFUNCTYPE(number, ptr, *args)(table[slot])
        try:
            count = number()
            if method(8, ref)(obj, ctypes.byref(count)) != 0:
                return None
            locate = method(22, ref, ref, ref, ref, Variant)
            rects = []
            child = Variant(vt=3)
            fields = [number() for _ in range(4)]
            refs = [ctypes.byref(item) for item in fields]
            for item_id in range(1, count.value + 1):
                child.child = item_id
                if locate(obj, *refs, child) == 0:
                    x, y, width, height = (item.value for item in fields)
                    if width > 0 and height > 0:
                        rects.append((x, y, width, height))
            # Explorer can report an extra non-item child without a bounding box.
            return rects if rects or count.value <= 1 else None
        finally:
            method(2)(obj)
    finally:
        if initialized >= 0:
            ole.CoUninitialize()


def _left_strip(rects, work):
    # Follow occupied columns from the left edge, ignoring isolated center icons.
    left, top, right, bottom = work
    edge = left
    for x, y, width, height in sorted(rects):
        if not (left <= x + width / 2 < right and top <= y + height / 2 < bottom):
            continue
        if x + width > left + (right - left) / 3:
            continue
        if x - edge > width + 4:
            break
        edge = max(edge, x + width)
    return edge - left


def _measure():
    if sys.platform != "win32":
        return []
    user = ctypes.windll.user32

    class MonitorInfo(ctypes.Structure):
        _fields_ = [("size", wintypes.DWORD), ("screen", wintypes.RECT),
                    ("work", wintypes.RECT), ("flags", wintypes.DWORD)]

    areas, workspaces = [], []
    callback = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HANDLE, wintypes.HDC,
                                  ctypes.POINTER(wintypes.RECT), wintypes.LPARAM)

    @callback
    def collect(handle, dc, rect, data):
        info = MonitorInfo()
        info.size = ctypes.sizeof(info)
        if user.GetMonitorInfoW(ctypes.c_void_p(handle), ctypes.byref(info)):
            s, w = info.screen, info.work
            workspaces.append((w.left, w.top, w.right, w.bottom))
            areas.append([s.right - s.left, s.bottom - s.top, w.left - s.left,
                          w.top - s.top, w.right - s.left, w.bottom - s.top])
        return True

    set_dpi = getattr(user, "SetThreadDpiAwarenessContext", None)
    if set_dpi:
        set_dpi.restype = wintypes.HANDLE
    previous = set_dpi(ctypes.c_void_p(-4)) if set_dpi else None
    try:
        user.EnumDisplayMonitors(None, None, collect, 0)
        try:
            rects = _icon_bounds(user)
        except (OSError, ValueError, ctypes.ArgumentError):
            rects = None
        # Publish only the extra left inset in work-area pixels, never individual items.
        if rects is not None:
            for area, work in zip(areas, workspaces):
                area.append(_left_strip(rects, work))
    finally:
        if previous:
            set_dpi(ctypes.c_void_p(previous))
    return areas


# A stalled Explorer accessibility call must not hold up the sync loop.
_last_areas = []
_worker = None


def _refresh():
    global _last_areas
    areas = _measure()
    for area in areas:
        if len(area) == 6:
            # Keep the last inset during an Explorer restart on an unchanged display.
            matches = [row[6] for row in _last_areas if row[:6] == area]
            area.append(max(matches, default=0))
    _last_areas = areas


def display_areas():
    global _worker
    if _worker is None or not _worker.is_alive():
        _worker = threading.Thread(target=_refresh, daemon=True)
        _worker.start()
    _worker.join(.2)
    return _last_areas
