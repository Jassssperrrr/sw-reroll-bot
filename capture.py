"""Screenshots straight from MuMu Player, through the library that comes with it.

About 7 ms each, against 200 ms for screencap over ADB (nearly all of that is copying the 8 MB).
device.py falls back to ADB when this does not work.
"""
import contextlib
import ctypes
import os
import re

import cv2
import numpy as np

LIBRARY = os.path.join("nx_main", "sdk", "external_renderer_ipc.dll")
FIRST_PORT, PORT_STEP = 16384, 32          # ADB port of MuMu's emulator 0, and from one to the next


class CaptureError(RuntimeError):
    """MuMu's library cannot be used."""


@contextlib.contextmanager
def _silent():
    """Drop what the library prints: reroll_gui.pyw reads the bot's output."""
    crt = ctypes.cdll.ucrtbase
    crt.fflush(None)
    saved, null = os.dup(1), os.open(os.devnull, os.O_WRONLY)
    os.dup2(null, 1)
    try:
        yield
    finally:
        crt.fflush(None)
        os.dup2(saved, 1)
        os.close(saved)
        os.close(null)


class MumuCapture:
    def __init__(self, adb_path, serial):
        port = re.fullmatch(r"(?:127\.0\.0\.1|localhost):(\d+)", serial)
        index, rest = divmod(int(port[1]) - FIRST_PORT, PORT_STEP) if port else (-1, 0)
        if index < 0 or rest:
            raise CaptureError(f"{serial} is not the address of a MuMu emulator")
        root = os.path.dirname(os.path.dirname(os.path.abspath(adb_path)))      # ...\\MuMuPlayer
        number = ctypes.POINTER(ctypes.c_int)
        try:
            self._lib = ctypes.CDLL(os.path.join(root, LIBRARY))
            self._lib.nemu_connect.argtypes = [ctypes.c_wchar_p, ctypes.c_int]
            self._lib.nemu_capture_display.argtypes = [ctypes.c_int, ctypes.c_uint, ctypes.c_int,
                                                       number, number, ctypes.c_void_p]
        except (OSError, AttributeError) as e:
            raise CaptureError(f"MuMu's capture library does not load: {e}") from e
        with _silent():
            self._handle = self._lib.nemu_connect(root, index)
        if not self._handle:
            raise CaptureError(f"MuMu emulator {index} does not answer")
        self._pixels = None

    def _call(self, size, pointer):
        w, h = ctypes.c_int(), ctypes.c_int()
        error = self._lib.nemu_capture_display(self._handle, 0, size, w, h, pointer)
        if error or w.value <= 0 or h.value <= 0:
            raise CaptureError(f"MuMu's capture failed (code {error}, {w.value}x{h.value})")
        return w.value, h.value

    def screenshot(self):
        """The screen as a BGR image, at the emulator's own size."""
        w, h = self._call(0, None)                          # only asks for the size
        if self._pixels is None or self._pixels.shape[:2] != (h, w):
            self._pixels = np.empty((h, w, 4), np.uint8)
        self._call(self._pixels.size, self._pixels.ctypes.data)
        return cv2.flip(cv2.cvtColor(self._pixels, cv2.COLOR_RGBA2BGR), 0)      # bottom row comes first
