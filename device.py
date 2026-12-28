"""The emulator, controlled over ADB.

The rest of the bot works in 1920x1080 coordinates. The emulator may run at any 16:9 landscape
size: screenshots are resized to 1920x1080 and taps are scaled back to the real size here.
"""
import logging
import os
import subprocess
import threading
import time

import cv2
import numpy as np

from capture import CaptureError, MumuCapture

log = logging.getLogger("reroll")

BASE_SIZE = (1920, 1080)      # the size every coordinate in the bot refers to
# adb must not open a console window of its own when the bot has none
NO_WINDOW = subprocess.CREATE_NO_WINDOW
KEYCODE_F = 34                # "skip animation" on the summon screen

PACKAGE = "com.com2us.smon.normal.freefull.google.kr.android.common"
# The resources (7.8 GB) are in /sdcard/Android/data/PACKAGE, the login is in /data/data/PACKAGE.
# "pm clear" empties both, so the first is called PACKAGE.keep in the meantime.
CLEAR_SCRIPT = """
P=%s; R=files/Downloads/Resource
cd /sdcard/Android/data || { echo 'no Android/data folder'; exit; }
am force-stop $P
if [ -d $P.keep ]; then
  if [ -d $P/$R ]; then echo "both $P and $P.keep hold resources; remove one by hand"; exit; fi
  rm -rf $P
else
  if [ ! -d $P/$R ]; then echo 'the game resources are not where they should be'; exit; fi
  mv $P $P.keep
fi
if [ -e $P ] || [ ! -d $P.keep/$R ]; then echo 'could not set the resources aside'; exit; fi
result=$(pm clear $P)
if [ -e $P ]; then rm -rf $P; fi
mv $P.keep $P || { echo 'could not put the resources back'; exit; }
# Refuse notifications beforehand: Android's question about them often hung the game
pm set-permission-flags $P android.permission.POST_NOTIFICATIONS user-set user-fixed
if [ "$result" = Success ]; then echo cleared; else echo "pm clear: $result"; fi
""" % PACKAGE


class DeviceError(RuntimeError):
    """The emulator cannot be used: not reachable, or the wrong screen size."""


class BadScreenshot(RuntimeError):
    """A screenshot came back empty or cut off; taking another one usually works."""


class Device:
    def __init__(self, adb_path, serial, resolution=None):
        """resolution: the (width, height) the emulator must have, or None to accept any 16:9 size."""
        if resolution is not None:
            self._check_ratio(*resolution)
        self.adb_path = adb_path
        self.serial = serial
        self.resolution = resolution
        self._scale = resolution[0] / BASE_SIZE[0] if resolution else None
        self._capture = None           # MuMu's own capture, once check() found that it works
        self._shell = None             # the open adb shell for taps and keys, see _input()

    # --- adb ---------------------------------------------------------------------------------

    def adb(self, *args, timeout=30, tries=3):
        """Run an adb command on the device and return its output; on failure reconnect and retry."""
        for attempt in range(1, tries + 1):
            try:
                return subprocess.run([self.adb_path, "-s", self.serial, *args], capture_output=True,
                                      check=True, timeout=timeout, creationflags=NO_WINDOW).stdout
            except (subprocess.CalledProcessError, subprocess.TimeoutExpired) as e:
                log.warning(f"  adb {' '.join(args[:2])} failed ({e.__class__.__name__}), reconnecting")
                self._reconnect()
                if attempt == tries:
                    raise DeviceError(f"adb {' '.join(args[:2])} failed {tries} time(s) on {self.serial}. "
                                      "Is the emulator running?") from e
                time.sleep(1)

    def _input(self, *args, timeout=30, tries=3):
        """Run Android's `input` in one adb shell that stays open: about 6 ms, against 28 ms when adb
        starts anew. On failure reconnect and retry."""
        for attempt in range(1, tries + 1):
            if self._shell_input(" ".join(("input", *args)), timeout):
                return
            log.warning(f"  input {args[0]} failed, reconnecting")
            self._reconnect()
            if attempt < tries:
                time.sleep(1)
        raise DeviceError(f"input {args[0]} failed {tries} time(s) on {self.serial}. "
                          "Is the emulator running?")

    def _shell_input(self, command, timeout):
        """Send one command to the open shell and wait until it is done. Returns whether it worked."""
        shell, self._shell = self._shell, None        # put back only when the command worked
        if shell is None or shell.poll() is not None:
            shell = subprocess.Popen([self.adb_path, "-s", self.serial, "shell"], stdin=subprocess.PIPE,
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT, creationflags=NO_WINDOW)
        timer = threading.Timer(timeout, shell.kill)  # ends the wait for an answer that never comes
        timer.start()
        try:
            shell.stdin.write(f"{command}; echo DONE $?\n".encode())
            shell.stdin.flush()
            for line in shell.stdout:
                if line.startswith(b"DONE "):
                    if line.split()[1] == b"0":
                        self._shell = shell
                    break
        except OSError:                               # the shell closed while sending
            pass
        finally:
            timer.cancel()
            if self._shell is None:
                shell.kill()
        return self._shell is not None

    def _reconnect(self):
        try:
            subprocess.run([self.adb_path, "connect", self.serial], capture_output=True, timeout=15,
                           creationflags=NO_WINDOW)
        except subprocess.TimeoutExpired:
            log.warning("  adb connect timed out")

    def check(self):
        """Fail early, with a clear message, when the emulator cannot be used."""
        if not os.path.isfile(self.adb_path):
            raise DeviceError(f"adb not found at {self.adb_path}")
        self.adb("get-state")
        self.screenshot()
        self._start_capture()

    def _start_capture(self):
        """Use MuMu's own capture when it shows the same screen as ADB does."""
        try:
            capture = MumuCapture(self.adb_path, self.serial)
            for _ in range(5):         # the screen can move between the two
                pair = [cv2.resize(img, (240, 135), interpolation=cv2.INTER_AREA)
                        for img in (capture.screenshot(), self._adb_capture())]
                if (cv2.absdiff(*pair) > 30).mean() < 0.05:
                    self._capture = capture
                    log.info("Screenshots: MuMu's own capture (fast)")
                    return
            raise CaptureError("MuMu's capture shows another screen than ADB")
        except (CaptureError, BadScreenshot) as e:
            log.warning(f"Screenshots: over ADB (slow). {e}")

    # --- the game's data ---------------------------------------------------------------------

    def clear_game_data(self):
        """Close the game and clear its data (login, settings), but keep the downloaded resources:
        their folder is renamed while Android clears. Nothing is cleared unless that worked.
        If a clear was cut off halfway, the next one picks up the folder that was set aside."""
        out = self.adb("shell", CLEAR_SCRIPT, timeout=90, tries=1).decode(errors="replace").strip()
        if out.splitlines()[-1:] != ["cleared"]:
            raise DeviceError(f"Clearing the game's data failed: {out or 'no answer'}")

    def start_game(self):
        self.adb("shell", "am", "start", "-n", f"{PACKAGE}/.SubActivity")

    def reopen_game(self):
        """Close the game and start it again; its data stays."""
        self.adb("shell", "am", "force-stop", PACKAGE)
        self.start_game()

    def game_window_shown(self):
        """Whether the game has a window yet. A game that froze while it started never gets one."""
        out = self.adb("shell", "dumpsys window | grep mCurrentFocus || true")
        return f"{PACKAGE}/".encode() in out

    # --- screen ------------------------------------------------------------------------------

    def screenshot(self, tries=3):
        """The current screen as a 1920x1080 BGR image."""
        for attempt in range(1, tries + 1):
            try:
                img = self._capture.screenshot() if self._capture else self._adb_capture()
                break
            except CaptureError as e:
                log.warning(f"  {e}; taking screenshots over ADB from here on")
                self._capture = None
                return self.screenshot(tries)
            except BadScreenshot as e:
                if attempt == tries:
                    raise DeviceError(str(e)) from e
                log.warning(f"  {e}, trying again")
                time.sleep(0.5)
        h, w = img.shape[:2]
        self._check_size(w, h)
        self._scale = w / BASE_SIZE[0]
        if (w, h) == BASE_SIZE:
            return img
        return cv2.resize(img, BASE_SIZE,
                          interpolation=cv2.INTER_CUBIC if w < BASE_SIZE[0] else cv2.INTER_AREA)

    def _adb_capture(self):
        # Raw framebuffer capture: about 0.2 s, against 0.75 s for screencap -p.
        return self._decode(self.adb("exec-out", "screencap"))

    @staticmethod
    def _decode(raw):
        if len(raw) < 16:
            raise BadScreenshot("Empty screenshot")
        w, h = (int(v) for v in np.frombuffer(raw[:8], np.uint32))
        size = w * h * 4
        if size == 0 or len(raw) < size + 8:
            raise BadScreenshot(f"Could not decode screenshot ({w}x{h}, {len(raw)} bytes)")
        # The header length differs between Android versions; the pixels are always at the end.
        pixels = np.frombuffer(raw, np.uint8, count=size, offset=len(raw) - size)
        return cv2.cvtColor(pixels.reshape(h, w, 4), cv2.COLOR_RGBA2BGR)

    @staticmethod
    def _check_ratio(w, h):
        if w <= 0 or w * 9 != h * 16:
            raise DeviceError(f"Resolution {w}x{h} does not work; the bot needs a 16:9 landscape screen "
                              "such as 1280x720 or 1920x1080")

    def _check_size(self, w, h):
        if self.resolution and (w, h) != tuple(self.resolution):
            raise DeviceError(f"The emulator screen is {w}x{h}, but RESOLUTION is set to "
                              f"{self.resolution[0]}x{self.resolution[1]}. Change one of the two.")
        self._check_ratio(w, h)

    # --- input (1920x1080 coordinates) -------------------------------------------------------

    def _px(self, value):
        if self._scale is None:
            self.screenshot()
        return str(int(round(float(value) * self._scale)))

    def tap(self, x, y, retry=True):
        """retry=False: never send the tap twice, not even when adb fails (it may have arrived)."""
        try:
            self._input("tap", self._px(x), self._px(y), tries=3 if retry else 1)
        except DeviceError:
            if retry:
                raise
            log.warning(f"  the tap at ({x}, {y}) may not have arrived")

    def swipe(self, x0, y0, x1, y1, ms):
        self._input("swipe",self._px(x0), self._px(y0), self._px(x1), self._px(y1), str(ms))

    def press_key(self, keycode):
        self._input("keyevent", str(keycode))

    def type_text(self, text):
        self._input("text", text.replace(" ", "%s"))
