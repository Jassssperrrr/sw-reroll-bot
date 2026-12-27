"""Which MuMu emulators are running, asked from the MuMuManager.exe that comes with MuMu Player."""
import json
import os
import subprocess


def running_emulators(adb_path):
    """[(name, ADB address)] of the emulators that have started, in MuMu's own order.
    None if MuMu cannot be asked. adb_path: the adb.exe of MuMu, which is in the same folder."""
    manager = os.path.join(os.path.dirname(adb_path), "MuMuManager.exe")
    try:
        output = subprocess.run([manager, "info", "-v", "all"], capture_output=True, timeout=15,
                                creationflags=subprocess.CREATE_NO_WINDOW).stdout
        found = json.loads(output)
        if "index" in found:                      # a single emulator comes without the list around it
            found = {found["index"]: found}
        return [(emulator["name"], f"{emulator['adb_host_ip']}:{emulator['adb_port']}")
                for _, emulator in sorted(found.items(), key=lambda item: int(item[0]))
                if emulator.get("is_android_started") and emulator.get("adb_port")]
    except (OSError, subprocess.TimeoutExpired, ValueError, KeyError, TypeError, AttributeError):
        return None
