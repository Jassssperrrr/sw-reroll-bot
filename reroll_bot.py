"""
Summoners War reroll bot for MuMu Player, controlled over ADB.

Rolls on its own until one account has enough of the desired monsters. Each roll: clear the
game's data and log in as a new guest -> tutorial -> summon lists on -> daily missions and support shop (20 Mystical Scrolls)
-> Garen Forest 3-7 -> first Summoner's Way mission (10 more) -> 3 x Summon 10, and read the results.

    py -V:3.15 reroll_gui.pyw                  the same bot in a window

    py -V:3.15 reroll_bot.py                   roll until the goal (Ctrl-C stops)
    py -V:3.15 reroll_bot.py --list            list the sections (add --steps for every step)
    py -V:3.15 reroll_bot.py --start mission   start the first roll at a section
    py -V:3.15 reroll_bot.py --device 127.0.0.1:16416   on another emulator

--start also takes a step number. README.md explains the setup and the files.
"""

# ================================== SETTINGS ==================================
# These are the defaults. What was saved in the window (settings.json) goes before them, also when
# the bot runs in a terminal; delete settings.json to go back to these.

# Screen size of the emulator, (width, height). Must be 16:9 landscape, like (1280, 720),
# (1920, 1080) or (2560, 1440). None accepts whatever 16:9 size the emulator has.
RESOLUTION = None

# The monsters to roll for, by element. Only monsters of the New Summoner 5★ list can be chosen: see
# SUMMONER_LIST in monsters.py.
DESIRED_MONSTERS = {
    "wind": ["Phoenix"],
}

# Stop when one account has at least this many different monsters of that list.
DESIRED_COUNT = 1

# When the bot is stuck: True starts a new roll, which deletes the account it was stuck on. False
# waits for you.
RESTART_WHEN_STUCK = False

# The emulator for a bot in a terminal without --device (the window finds the running ones itself),
# and the programs the bot uses.
DEVICE = "127.0.0.1:16384"     # from `adb devices`
ADB_PATH = r"C:\Program Files\Netease\MuMuPlayer\nx_main\adb.exe"
TESSERACT_PATH = r"C:\Program Files\Tesseract-OCR\tesseract.exe"

# ==============================================================================

import argparse
import itertools
import json
import logging
import msvcrt  # Windows only: the lock that keeps a second bot off an emulator
import os
import sys
import time
import winsound  # Windows only: the sound when the goal is reached
import zlib

import ocr
from device import Device, DeviceError
from game import Bot, RestartRoll, StopBot
from monsters import Catalog, Goal, Roll, State, monster_list
from paths import DATA
from runner import Runner
from script import SCRIPT

SETTINGS_FILE = os.path.join(DATA, "settings.json")
LOCK_FILE = os.path.join(DATA, "reroll_bot.lock")

log = logging.getLogger("reroll")


def load_settings():
    """The settings above, replaced by the ones in settings.json where it has them."""
    settings = {"resolution": RESOLUTION, "desired_monsters": DESIRED_MONSTERS, "desired_count": DESIRED_COUNT,
                "restart_when_stuck": RESTART_WHEN_STUCK,
                "device": DEVICE, "adb_path": ADB_PATH, "tesseract_path": TESSERACT_PATH}
    try:
        with open(SETTINGS_FILE, encoding="utf-8") as f:
            settings.update(json.load(f))
    except FileNotFoundError:
        pass
    except ValueError as e:
        raise ValueError(f"{SETTINGS_FILE} is damaged. Fix it, or delete it to use the defaults.") from e
    return settings


def lock(device):
    """Only one bot at a time on an emulator: two would tap through each other. Each emulator has its
    own byte of the file to lock (past the end is fine). Windows drops the lock when the bot ends,
    however it ends. Keep the returned file open."""
    f = open(LOCK_FILE, "a")
    try:
        f.seek(zlib.crc32(device.encode()) & 0x7FFFFFFF)
        msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
    except OSError:
        f.close()
        raise ValueError(f"A bot is already running on {device}, in a window or a terminal. Stop that one first.") from None
    return f


def setup_logging():
    sys.stdout.reconfigure(errors="replace")      # a console that cannot show ★ is no reason to fail
    log.setLevel(logging.INFO)
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(logging.Formatter("%(asctime)s %(message)s", "%H:%M:%S"))
    log.addHandler(handler)


def create_bot(settings):
    """The bot with these settings. Raises ValueError or DeviceError for a wrong setting."""
    ocr.tesseract_path = settings["tesseract_path"]
    catalog = Catalog(Goal(settings["desired_monsters"], settings["desired_count"]))
    return Bot(Device(settings["adb_path"], settings["device"], settings["resolution"]), catalog,
               State(settings["device"]), settings["restart_when_stuck"])


def parse_args():
    parser = argparse.ArgumentParser(description="Summoners War reroll bot")
    parser.add_argument("--list", action="store_true", help="list the sections and stop")
    parser.add_argument("--steps", action="store_true", help="with --list: also list every step")
    parser.add_argument("--start", metavar="SECTION", help="start the first roll at this section")
    parser.add_argument("--device", metavar="ADDRESS", help="ADB address of the emulator, e.g. 127.0.0.1:16416")
    parser.add_argument("--discard-won", action="store_true",
                        help="allow resetting the account that reached the goal")
    return parser.parse_args()


def print_sections(runner, with_steps):
    for name, (first, end) in runner.sections.items():
        print(f"{name:16} steps {first}-{end - 1}")
        if with_steps:
            for number in range(first, end):
                print(f"    {number:3} {runner.steps[number][1]}")


def roll_until_goal(runner, first):
    """Roll until the goal. first: the step the first roll starts at."""
    bot = runner.bot
    for n in itertools.count(1):
        log.info(f"===== Roll {n}")
        bot.roll = roll = Roll(bot.catalog.goal)
        try:
            runner.run(first)
        except RestartRoll as e:
            log.warning(f"Stuck: {e} Starting a new roll.")
            continue
        finally:
            first = 0
        log.info(f"===== Roll {n} finished in {(time.time() - roll.started) / 60:.1f} min: {roll.summary()}")
        if roll.has_goal():
            log.info(f"Got {monster_list(roll.goals())} in roll {n}. Stopping.")
            for tone in (1200, 1600) * 3:
                winsound.Beep(tone, 300)
            return


def run(runner, first):
    runner.check_won(first)
    ocr.load()                                    # fail now, not halfway a roll
    runner.bot.device.check()
    roll_until_goal(runner, first)


def main():
    try:
        args = parse_args()
        settings = load_settings()
        if args.device:
            settings["device"] = args.device
        settings["device"] = settings["device"].replace("localhost", "127.0.0.1")     # one name for the lock
        runner = Runner(create_bot(settings), SCRIPT, args.discard_won)
        first = runner.find(args.start or "reset")
        lock_file = None if args.list else lock(settings["device"])      # held until the bot ends
    except (ValueError, DeviceError) as e:
        sys.exit(str(e))
    if args.list:
        sys.stdout.reconfigure(errors="replace")
        print_sections(runner, args.steps)
        return
    setup_logging()
    try:
        run(runner, first)
    except KeyboardInterrupt:
        log.info("Stopped.")
    except StopBot as e:
        log.info(f"Stopped: {e}.")
    except Exception as e:
        log.error(f"Stopped by an error: {e}", exc_info=not isinstance(e, (DeviceError, ocr.OcrError)))
        sys.exit(1)


if __name__ == "__main__":
    main()
