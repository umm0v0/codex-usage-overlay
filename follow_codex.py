"""Current-user launcher. Only the window check stays alive outside Codex."""
import ctypes as ct
from ctypes import wintypes as wt
import os
from pathlib import Path
import subprocess
import sys
import time

BASE = Path(__file__).resolve().parent
user = ct.windll.user32
kernel = ct.windll.kernel32
kernel.OpenProcess.restype = wt.HANDLE
kernel.QueryFullProcessImageNameW.argtypes = [wt.HANDLE, wt.DWORD, wt.LPWSTR, ct.POINTER(wt.DWORD)]
kernel.CloseHandle.argtypes = [wt.HANDLE]


def is_codex(hwnd):
    if not hwnd or not user.IsWindowVisible(hwnd) or user.GetWindow(hwnd, 4):
        return False
    pid = wt.DWORD()
    user.GetWindowThreadProcessId(hwnd, ct.byref(pid))
    handle = kernel.OpenProcess(0x1000, False, pid)
    if not handle:
        return False
    try:
        name = ct.create_unicode_buffer(2048)
        length = wt.DWORD(len(name))
        if not kernel.QueryFullProcessImageNameW(handle, 0, name, ct.byref(length)):
            return False
        path = Path(name.value.lower())
        return path.name in ('chatgpt.exe', 'codex.exe') and any(
            part.startswith('openai.codex_') for part in path.parts)
    finally:
        kernel.CloseHandle(handle)


def find_window():
    hwnd = 0
    while True:
        hwnd = user.FindWindowExW(0, hwnd, 'Chrome_WidgetWin_1', None)
        if not hwnd or is_codex(hwnd):
            return hwnd


def launch(hwnd):
    with (BASE/'overlay.err').open('ab') as log:
        return subprocess.Popen(
            [sys.executable, str(BASE/'overlay.py')], cwd=BASE,
            env={**os.environ, 'USAGE_HWND': str(hwnd)}, stderr=log,
            creationflags=subprocess.CREATE_NO_WINDOW)


def follow():
    kernel.CreateMutexW(None, False, 'Local\\CodexUsageLauncher')
    if kernel.GetLastError() == 183:
        return
    paused = 0
    while True:
        hwnd = find_window()
        if not hwnd:
            paused = 0
        elif hwnd != paused:
            started = time.monotonic()
            result = launch(hwnd).wait()
            if result == 10:  # Explicit right-click exit for this window.
                paused = hwnd
            elif time.monotonic() - started < 4:
                time.sleep(4)
        time.sleep(1)


if __name__ == '__main__':
    follow()
