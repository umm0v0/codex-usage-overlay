"""Notify the overlay of wheel input without intercepting Codex's scroll."""
import ctypes as c
from ctypes import wintypes as w


class Device(c.Structure):
    _fields_ = [('page', w.USHORT), ('usage', w.USHORT),
                ('flags', w.DWORD), ('target', w.HWND)]


class Header(c.Structure):
    _fields_ = [('kind', w.DWORD), ('size', w.DWORD),
                ('device', w.HANDLE), ('param', w.WPARAM)]


class Mouse(c.Structure):
    _fields_ = [('flags', w.USHORT), ('buttons', w.ULONG),
                ('raw', w.ULONG), ('x', w.LONG), ('y', w.LONG), ('extra', w.ULONG)]


class Packet(c.Structure):
    _fields_ = [('header', Header), ('mouse', Mouse)]


user = c.windll.user32
controls = c.windll.comctl32
callback = c.WINFUNCTYPE(c.c_ssize_t, w.HWND, w.UINT, w.WPARAM,
                         w.LPARAM, c.c_size_t, c.c_size_t)
controls.DefSubclassProc.argtypes = callback._argtypes_[:4]
controls.DefSubclassProc.restype = c.c_ssize_t
controls.SetWindowSubclass.argtypes = [w.HWND, callback, c.c_size_t, c.c_size_t]
user.GetRawInputData.argtypes = [w.HANDLE, w.UINT, c.c_void_p, c.POINTER(w.UINT), w.UINT]


class Wheel:
    def __init__(self, root, notify):
        self.hwnd = root.winfo_id()
        self.foreground = 0
        self.notify = notify
        self.proc = callback(self.dispatch)
        self.ready = controls.SetWindowSubclass(self.hwnd, self.proc, 1, 0)

    def track(self, hwnd):
        if not self.ready or hwnd == self.foreground:
            return
        # Only subscribe while Codex is active. No input is suppressed or saved.
        device = Device(1, 2, 0x100 if hwnd else 1, self.hwnd if hwnd else None)
        if user.RegisterRawInputDevices(c.byref(device), 1, c.sizeof(device)):
            self.foreground = hwnd

    def dispatch(self, hwnd, msg, wp, lp, _id, _ref):
        if msg == 0x00FF and self.foreground and user.GetForegroundWindow() == self.foreground:
            packet = Packet()
            size = w.UINT(c.sizeof(packet))
            n = user.GetRawInputData(lp, 0x10000003, c.byref(packet), c.byref(size), c.sizeof(Header))
            if n == c.sizeof(packet) and packet.header.kind == 0 and packet.mouse.buttons & 0xC00:
                self.notify()
        return controls.DefSubclassProc(hwnd, msg, wp, lp)
