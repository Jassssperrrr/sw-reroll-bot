"""The goal, reading summon results, and what is remembered between runs.

The desired monsters themselves are set at the top of reroll_bot.py.
"""
import difflib
import json
import os
import re
import time

import cv2

from ocr import BLOCK, read_words
from paths import DATA, RESOURCES
from vision import element_of_icon

NAMES_FILE = os.path.join(RESOURCES, "monster_names.json")  # {element: {name: stars}} of every 4★ and 5★ monster
IMAGE_DIR = os.path.join(RESOURCES, "monster_images")      # the pictures of SUMMONER_LIST

# The New Summoner 5★ Summon list, in the order the game shows it (read in game on 2026-12-26). With that
# list on, every 5★ is one of these, so these are the only monsters to roll for. If the game changes the
# list, change it here and put a picture of each new monster in monster_images/.
SUMMONER_LIST = {
    "fire":  ("Occult Girl", "Polar Queen", "Totemist", "Phoenix", "Archangel"),
    "water": ("Dragon", "Battle Angel", "Dragon Knight", "Sage", "Lightning Emperor"),
    "wind":  ("Phoenix", "Panda Warrior", "Druid", "Art Master", "Demon"),
}

# 10-time summon result screen: 2 rows of 5 cards.
RESULT_NAME_Y = (602, 830)                        # name line under each row of cards
RESULT_NAME_X = (330, 1640)                       # left and right end of the name lines
RESULT_COL_SPLIT = (567, 827, 1088, 1351)         # x boundaries between the 5 name columns

UNREAD = "?"                                      # element or name that could not be read


def name_key(text):
    """Name for comparing: lower case, letters only, no spaces (OCR sometimes drops a space)."""
    return re.sub(r"[^a-z]", "", text.lower())


def similarity(a, b):
    return difflib.SequenceMatcher(None, a, b).ratio()


def in_summoner_list(element, name):
    return name_key(name) in map(name_key, SUMMONER_LIST.get(element, ()))


def image_file(element, name):
    """The picture of a monster of SUMMONER_LIST, e.g. monster_images/fire_occult_girl.png."""
    return os.path.join(IMAGE_DIR, f"{element}_{name.lower().replace(' ', '_')}.png")


def monster_list(monsters):
    """"fire Phoenix, wind Druid" from [(element, name)]."""
    return ", ".join(f"{element} {name}" for element, name in monsters)


class Goal:
    """The desired monsters, and how many different ones an account needs."""

    def __init__(self, desired, count):
        """desired: {element: [names]}. A monster listed twice counts once. Raises ValueError for one
        that is not in SUMMONER_LIST: it would never come, and good accounts would be reset."""
        unique = {}
        for element, names in desired.items():
            if isinstance(names, str):            # "fire": "Phoenix" instead of ["Phoenix"]
                names = [names]
            for name in names:
                if not in_summoner_list(element, name):
                    raise ValueError(f"{element} {name} is not in the New Summoner 5★ list. Choose from: " + "; ".join(
                        f"{e} {', '.join(listed)}" for e, listed in SUMMONER_LIST.items()))
                unique.setdefault((element, name_key(name)), (element, name))
        self.monsters = list(unique.values())
        self.count = count
        if not 1 <= count <= len(self.monsters):
            raise ValueError(f"The number of desired monsters needed is {count}; it must be from 1 to "
                             f"{len(self.monsters)}, the number of different monsters listed")


class Catalog:
    """Every 4★ and 5★ monster, from monster_names.json. Corrects names read by OCR."""

    def __init__(self, goal, path=NAMES_FILE):
        self.goal = goal
        try:
            with open(path, encoding="utf-8") as f:
                names = json.load(f)
        except (OSError, ValueError) as e:
            raise ValueError(f"Cannot read the monster names in {path}: {e}") from e
        # element -> {name key: (name, stars)}
        self.monsters = {element: {name_key(name): (name, stars) for name, stars in known.items()}
                         for element, known in names.items()}

    def stars_of(self, element, name):
        """Natural stars; 3 if the monster is not listed."""
        return self.monsters.get(element, {}).get(name_key(name), (name, 3))[1]

    def snap_name(self, element, name, cutoff=0.85):
        """The 4★/5★ name closest to an OCR'd name of this element, if close enough.
        Live misreads: "Chakram Danc", "e Dragon". 3★ names are not in the catalogue and stay as
        read (the high cutoff keeps them from snapping to a 4★/5★ name)."""
        known = self.monsters.get(element, {})
        key = name_key(name)
        if not key:
            return name
        if key in known:
            return known[key][0]
        # Looser for the goal: a false match only stops the bot; a missed one gets reset away.
        for goal_element, goal_name in self.goal.monsters:
            if element in (goal_element, UNREAD) and similarity(key, name_key(goal_name)) >= 0.75:
                return goal_name
        best = max(known, key=lambda k: similarity(key, k), default=None)
        return known[best][0] if best and similarity(key, best) >= cutoff else name


# --- Result screen -----------------------------------------------------------------------------

def _name_columns(img, name_y):
    """The words of one name line, as 5 lists of (left x, word), one per card."""
    x0, x1 = RESULT_NAME_X
    gray = cv2.cvtColor(img[name_y - 24:name_y + 24, x0:x1], cv2.COLOR_BGR2GRAY)
    _, binary = cv2.threshold(gray, 170, 255, cv2.THRESH_BINARY_INV)   # white name text
    columns = [[] for _ in range(5)]
    for left, width, word in read_words(binary, BLOCK):
        if re.search(r"[A-Za-z]", word):
            middle = x0 + left + width / 2
            columns[sum(middle > split for split in RESULT_COL_SPLIT)].append((x0 + left, word))
    return [sorted(words) for words in columns]


def read_results(img, catalog):
    """[(element, name, stars)] for the 10 cards of a 10-time summon result screen."""
    results = []
    for name_y in RESULT_NAME_Y:
        for words in _name_columns(img, name_y):
            if not words:
                results.append((UNREAD, UNREAD, 0))
                continue
            name = " ".join(re.sub(r"[^A-Za-z&'\-]", "", word) for _, word in words).strip()
            element = element_of_icon(img, words[0][0] - 24, name_y)     # icon left of the name
            name = catalog.snap_name(element, name)
            results.append((element, name, catalog.stars_of(element, name)))
    return results


def unread_count(results):
    return sum(name == UNREAD for _, name, _ in results)


def notable(results):
    """"5★ fire Phoenix, 4★ water Lich", or "no 4★/5★"."""
    return ", ".join(f"{stars}★ {element} {name}" for element, name, stars in results if stars >= 4) or "no 4★/5★"


class Roll:
    """What one roll (one account between resets) has summoned."""

    def __init__(self, goal):
        self.goal = goal
        self.started = time.time()
        self.summons = []          # (element, name, stars)

    def add(self, results):
        self.summons += results

    def owns(self, element, name):
        """An unread element counts as a match: stopping once too often is cheaper than
        resetting a good account."""
        return any(e in (element, UNREAD) and name_key(n) == name_key(name) for e, n, _ in self.summons)

    def goals(self):
        """The desired monsters this roll has."""
        return [(e, n) for e, n in self.goal.monsters if self.owns(e, n)]

    def has_goal(self):
        return len(self.goals()) >= self.goal.count

    def summary(self):
        return notable(self.summons)


# --- State between runs ------------------------------------------------------------------------

class State:
    """The account of one emulator that reached the goal, so it is never reset by mistake. In a file
    per emulator, e.g. reroll_state_127.0.0.1_16384.json; no file while there is no such account."""

    def __init__(self, device):
        """device: the ADB address of the emulator."""
        self.path = os.path.join(DATA, f"reroll_state_{re.sub(r'[^A-Za-z0-9.-]', '_', device)}.json")

    def _load(self):
        """An unreadable file is an error, not an empty state: it may say the account is a keeper."""
        try:
            with open(self.path, encoding="utf-8") as f:
                return json.load(f)
        except FileNotFoundError:
            return {}
        except ValueError as e:
            raise RuntimeError(f"{self.path} is damaged. If the current account can be reset, delete it.") from e

    def won_account(self):
        """Description of the account that reached the goal, if it has not been reset since."""
        return self._load().get("won")

    def mark_won(self, text):
        # Written to a second file first, so a crash halfway cannot damage the real one.
        temp = self.path + ".tmp"
        with open(temp, "w", encoding="utf-8") as f:
            json.dump({"won": text}, f)
        os.replace(temp, self.path)

    def mark_reset(self):
        if os.path.exists(self.path):
            os.remove(self.path)
