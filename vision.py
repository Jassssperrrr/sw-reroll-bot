"""What is on the screen: pure functions on a 1920x1080 BGR screenshot, no taps and no waiting.

Boxes are (x0, y0, x1, y1) in 1920x1080 pixels. The thresholds were measured on real screenshots;
the comments give the measured values, so check those before changing one.
"""
import functools
import os
import re

import cv2
import numpy as np

from ocr import LINE, SPARSE, read_text, read_words
from paths import RESOURCES

HOME_BADGE_FILE = os.path.join(RESOURCES, "home_badge.png")
SCROLL_ICON_DIR = os.path.join(RESOURCES, "scroll_icons")

# --- Screen-change detection: fraction of pixels that differ on a small blurred copy.
CHANGE_FRAC = 0.02       # above this the screen changed (idle noise on the home map stays under 0.004)
STABLE_FRAC = 0.008      # below this between two shots the screen has settled
TEXT_FRAC = 0.01         # another page of text in the dialogue box
LOCAL_FRAC = 0.06        # change in the box around a tap that also counts (idle noise up to 0.042)
CHAT_TICKER = (570, 45, 1520, 115)          # scrolling chat on the map, ignored when comparing screens

# --- Home map
HOME_BADGE = (20, 15, 210, 195)             # red profile badge
WAY_ICON = (50, 400, 180, 520)              # Summoner's Way
QUEST_ICON = (45, 240, 180, 360)            # the icon above it
PLACE_CANCEL = (1780, 910, 1860, 990)       # red cross of "Cancel" while a building is being placed
# --- Popups
HIVE_TITLE = (800, 58, 1120, 118)           # "Hive Sign Up", shown on the map after the summon
# The packs offered after a 5★ summon, one after the other: (text box, words in it, where to tap). Both
# have a Buy button, the second one for real money, so only the X is ever tapped, and Yes on the question after it.
PACKS = (
    ((515, 300, 1020, 352), "close the pop", (790, 716)),               # "Close the pop-up now?": Yes
    ((640, 355, 1280, 425), "not enough", (1128, 652)),                 # "Not enough Crystals. Recharge now?": No
    ((770, 130, 1145, 188), "purchase item", (1562, 175)),              # "5★ Fire Upgrade Pack", crystals
    ((585, 128, 1340, 192), "package", (1694, 98)),                     # "5★ Summon Special Package!"
)
CHECKIN_TITLE = (440, 60, 1480, 140)       # "New Summoner Welcome Check-in Reward"
REVIEW_BOX = (450, 480, 1450, 580)          # flat part of the "Leave us a review!" popup
NEW_4STAR_TEXT = (600, 165, 1320, 212)      # "A new 4★ Monster has been added."
POPUP = (380, 250, 1540, 820)               # centre of the screen, where the connection popups sit
DROP_POPUP = (560, 560, 1360, 1000)         # where the OK button of a battle drop popup sits
# --- Dialogue: the gold line along the top of the text box, and the dark panel just under it
DIALOGUE_LINE = (600, 833, 1600, 836)
DIALOGUE_TEXT = (250, 875, 1650, 1060)
DIALOGUE_PANEL = (600, 839, 1600, 842)
# --- New login, after clearing the game's data: (screen, box, words in it, how bright
# the text is at least; None: dark text on white)
LOGIN_SCREENS = (
    ("not responding", (510, 425, 1200, 510), "responding", 150),       # Android's own message
    ("age", (650, 300, 1270, 410), "select your age", None),            # its height differs per screen size
    ("terms", (480, 270, 1320, 370), "data protection", None),
    ("server", (800, 110, 1120, 160), "select server", 150),
    ("login", (590, 705, 800, 750), "guest", None),
    ("login", (480, 735, 770, 795), "guest", None),                     # the same button at 1280x720
    ("guest", (490, 555, 910, 605), "guest", 150),
    ("title", (720, 885, 1200, 950), "to start", 200),                  # "Touch" or, after a failed login, "Tap"
)
TERMS_COLUMN = (385, 380, 545, 680)         # where the tick boxes are, without the texts and buttons
EUROPE_TICK = (640, 500, 705, 550)
BANNER_POPUP_CLOSE = (870, 955, 1050, 1025)  # "Close" under the monsters of a banner
# --- Intro and animations
ANIMATION_SKIP = (1640, 1010, 1850, 1072)   # "SKIP" of a summon or power-up animation
INTRO_SKIP = (1810, 1025, 1912, 1072)       # "SKIP" of the intro video
NAME_TITLE = (450, 195, 1010, 245)          # "Enter the Summoner's name."
TEXT_BOX = (900, 20, 1600, 65)              # white box for typing, along the top while the keyboard is open
SKILL_ICONS_X = (1435, 1627, 1820)          # the skills in the guided battle of a new login
# --- Battles
VICTORY_BANNER = (660, 120, 1260, 230)
AUTO_ICON = (330, 985, 385, 1035)           # play triangle: auto is off; two bars: it is on
TEAM_START = (1540, 775, 1800, 825)         # "Start Battle" on the team screen
MENU_LABELS = (1060, 930, 1860, 970)        # "Prepare  World Map  Return  Runes" after a battle
MISSION_BUTTON = (612, 588, 866, 636)       # button of the first mission: green when it can be collected
# --- Daily missions and the New Summoner Special Support shop
DAILY_TAB = (135, 138, 408, 190)            # "Daily Mission", dark while the other tab is open
MISSION_COLLECT = (1580, 537, 1770, 602)    # button of the top mission; finished ones are on top
MISSION_NAME = (220, 545, 1000, 595)        # name of the top mission
POINTS_COLLECT = (1580, 372, 1770, 455)     # button of the mission point rewards
SHOP_TITLE = (700, 130, 1220, 180)          # "New Summoner Special Support"
SHOP_CARD_TITLES = (285, 300, 1635, 390)
SHOP_ITEM_TITLE = (745, 135, 1270, 195)     # "Mystical Scroll x20" on the item popup
SHOP_MESSAGE = (420, 385, 1500, 455)        # "Purchase with 1 New Summoner Tokens?"
# --- Summonhenge
REVEAL_NAME = (1410, 220, 1750, 280)        # "Lv.1 Hellhound" on the summon reveal
HENGE_BUTTON = (1375, 1008, 1530, 1048)     # "Summon" under the first map button once it is selected
HENGE_TITLE = (1290, 60, 1680, 118)
SCROLL_ICONS = (1130, 190, 1290, 900)       # icon column of the scroll list
SELECTED_SCROLL_ICON = (470, 115, 605, 250)  # big icon of the selected scroll
MILEAGE_TIP = (90, 600, 120, 760)           # inside the "Summon Mileage" tip box
BANNER_LABEL = (200, 782, 870, 830)         # text next to the tick box under the summon banner
BANNER_TICK = (135, 772, 205, 834)
FOUR_STAR_BUTTON = (80, 115, 345, 160)      # "4★ Summon List"
FOUR_STAR_ON = (334, 98, 343, 111)          # left end of its red "ON" badge (a "!" does not reach it)

CONNECTION_WORDS = ("login expired", "network connection", "failed to connect", "connect with the network",
                    "connection failed")              # "HIVE login server connection failed"


# --- Building blocks ---------------------------------------------------------------------------

def crop(img, box):
    x0, y0, x1, y1 = box
    return img[y0:y1, x0:x1]


def gray_crop(img, box):
    return cv2.cvtColor(crop(img, box), cv2.COLOR_BGR2GRAY)


def color_mask(img, box, low, high):
    """Mask of the pixels in a box whose HSV colour is between low and high."""
    return cv2.inRange(cv2.cvtColor(crop(img, box), cv2.COLOR_BGR2HSV), low, high)


def color_fraction(img, box, low, high):
    return float((color_mask(img, box, low, high) > 0).mean())


def bright_text(img, box, level=190):
    """Lower-case OCR of the bright text in a box (a dimmed screen behind a tip reads as '')."""
    _, binary = cv2.threshold(gray_crop(img, box), level, 255, cv2.THRESH_BINARY_INV)
    binary = cv2.copyMakeBorder(binary, 15, 15, 15, 15, cv2.BORDER_CONSTANT, value=255)
    return read_text(binary, LINE).lower()


def _enlarged_binary(img, box, mode):
    """A box at 3x size in black and white (Otsu threshold), for small text."""
    gray = cv2.resize(gray_crop(img, box), None, fx=3, fy=3, interpolation=cv2.INTER_CUBIC)
    return cv2.threshold(gray, 0, 255, mode | cv2.THRESH_OTSU)[1]


@functools.cache
def _template(path):
    img = cv2.imread(path)
    if img is None:
        raise FileNotFoundError(f"Template image missing or unreadable: {path}")
    return img


def element_of_icon(img, cx, cy, r=14):
    """Element from the colour of a round element icon centred at (cx, cy)."""
    patch = cv2.cvtColor(img[cy - r:cy + r, cx - r:cx + r], cv2.COLOR_BGR2HSV).reshape(-1, 3)
    patch = patch[patch[:, 2] > 90]                       # ignore the dark outline
    if len(patch) == 0:
        return "?"
    # Only the fire icon has strong red. Checked first: its yellow flame and the gold glow of a 4/5-star
    # card can make the median look like wind.
    red = ((patch[:, 0] < 10) | (patch[:, 0] > 168)) & (patch[:, 1] > 150)
    if red.mean() > 0.25:
        return "fire"
    h, s, v = np.median(patch[:, 0]), np.median(patch[:, 1]), np.median(patch[:, 2])
    if s < 70:
        return "light"
    if 125 <= h <= 165:
        return "dark"
    if 90 <= h < 125:
        return "water"
    if 12 <= h < 40:
        return "wind"
    return "fire"


# --- Comparing screens -------------------------------------------------------------------------

def fingerprint(img):
    """Small blurred copy of the screen for `difference`: walking sprites barely count in it, and
    the chat ticker is blanked because it moves all the time."""
    img = img.copy()
    crop(img, CHAT_TICKER)[:] = 0
    gray = cv2.cvtColor(cv2.resize(img, (240, 135), interpolation=cv2.INTER_AREA), cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(gray, (0, 0), 4)


def local_fingerprint(img, x, y):
    """Like fingerprint, for the 400x240 box around (x, y): catches small changes, like a
    highlighted row, that do not count on the whole screen."""
    x0, x1 = max(0, x - 200), min(img.shape[1], x + 200)
    y0, y1 = max(0, y - 120), min(img.shape[0], y + 120)
    box = img[y0:y1, x0:x1].copy()
    tx0, ty0, tx1, ty1 = CHAT_TICKER
    box[max(0, ty0 - y0):max(0, ty1 - y0), max(0, tx0 - x0):max(0, tx1 - x0)] = 0
    gray = cv2.cvtColor(box, cv2.COLOR_BGR2GRAY)
    return cv2.GaussianBlur(cv2.resize(gray, None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA), (0, 0), 1)


def difference(a, b):
    """Fraction of pixels that differ between two fingerprints."""
    return float((cv2.absdiff(a, b) > 30).mean())


# --- Home map ----------------------------------------------------------------------------------

def at_home(img):
    """The home map is showing and usable: the profile badge is visible and not dimmed."""
    badge = _template(HOME_BADGE_FILE)
    area = crop(img, HOME_BADGE)
    _, score, _, (x, y) = cv2.minMaxLoc(cv2.matchTemplate(area, badge, cv2.TM_CCOEFF_NORMED))
    if score <= 0.8:
        return False
    # Behind a popup the map is dimmed: that still matches, but it is not usable.
    h, w = badge.shape[:2]
    return bool(area[y:y + h, x:x + w].mean() > 0.8 * badge.mean())


def way_prompt_shown(img):
    """Tutorial prompt: the map is dimmed and only Summoner's Way is lit (arrow above it)."""
    lit = crop(img, WAY_ICON).mean()
    return bool(lit > 100 and lit > 1.3 * crop(img, QUEST_ICON).mean() and not at_home(img))


def placing_building(img):
    """A building is being placed: the red cross shows (0.38 or more, else at most 0.12)."""
    return color_fraction(img, PLACE_CANCEL, (0, 170, 110), (8, 255, 255)) > 0.25


def henge_selected(img):
    return "summon" in bright_text(img, HENGE_BUTTON, 170)


# --- Popups ------------------------------------------------------------------------------------

def review_popup_shown(img):
    """The "Enjoying Summoners War? Leave us a review!" popup: a flat brown box, BGR (31, 46, 72)."""
    mean, std = cv2.meanStdDev(crop(img, REVIEW_BOX))
    return bool(std.max() < 3 and np.abs(mean.ravel() - (31, 46, 72)).max() < 6)


def hive_popup_shown(img):
    return "hive" in bright_text(img, HIVE_TITLE)


def pack_close(img):
    """Where to tap to close the pack the game offers after a 5★ summon, or None when none is up."""
    for box, words, close in PACKS:
        if words in bright_text(img, box, 170):       # at 150 the purple behind the second title shows
            return close
    return None


def checkin_shown(img):
    text = read_text(gray_crop(img, CHECKIN_TITLE), LINE).lower()
    return any(word in text for word in ("welcome", "reward", "heck-in"))


def new_4star_popup_shown(img):
    return "monster has been" in bright_text(img, NEW_4STAR_TEXT, 150)


def connection_popup(img):
    """Text of a "Login expired" / network error popup on screen, or None."""
    text = " ".join(read_text(gray_crop(img, POPUP)).split()).lower()
    return text if any(words in text for words in CONNECTION_WORDS) else None


def popup_ok_button(img):
    """Centre of a connection popup's OK button, or None. OK is the rightmost gold button: alone
    in the middle ("Login expired", "Network connection delayed") or right of "Notice"."""
    n, _, stats, centers = cv2.connectedComponentsWithStats(color_mask(img, POPUP, (15, 110, 150), (30, 255, 255)))
    buttons = [tuple(centers[i]) for i in range(1, n)
               if stats[i, cv2.CC_STAT_AREA] > 4000
               and 100 < stats[i, cv2.CC_STAT_WIDTH] < 400 and 50 < stats[i, cv2.CC_STAT_HEIGHT] < 160]
    if not buttons:
        return None
    x, y = max(buttons)
    return POPUP[0] + int(x), POPUP[1] + int(y)


def find_ok(img):
    """Centre of a popup's "OK" (a drop after a battle), or None. Reads the word, so a popup
    that asks to spend something (Yes / No) is never tapped."""
    n, _, stats, _ = cv2.connectedComponentsWithStats(color_mask(img, DROP_POPUP, (12, 80, 150), (30, 255, 255)))
    for x, y, w, h, area in stats[1:n].tolist():
        if not (180 < w < 420 and 70 < h < 160 and area > 0.6 * w * h):
            continue
        x, y = x + DROP_POPUP[0], y + DROP_POPUP[1]
        button = gray_crop(img, (x + 12, y + 12, x + w - 12, y + h - 12))
        for level in (225, 205, 240):         # white label on gold
            _, binary = cv2.threshold(button, level, 255, cv2.THRESH_BINARY_INV)
            if re.sub(r"[^A-Z0]", "", read_text(binary, LINE).upper()) in ("OK", "0K"):
                return x + w // 2, y + h // 2
    return None


def gold_button_at(img, x, y):
    """A gold button (like OK on a summon reveal or power-up result) covers (x, y)."""
    # Inner part of the button only. Saturation > 150 separates the button (0.72 of pixels)
    # from the paler Summonhenge scroll list that is under (1540, 870) afterwards (0.0).
    box = (max(0, x - 100), max(0, y - 40), x + 100, y + 40)
    return color_fraction(img, box, (15, 150, 170), (30, 255, 255)) > 0.45


def dialogue_shown(img):
    """A character's text box is along the bottom of the screen. The line is about 175 brighter
    than the panel under it; without a box the two differ by 5 at most."""
    panel = gray_crop(img, DIALOGUE_PANEL)
    return bool(gray_crop(img, DIALOGUE_LINE).mean() - panel.mean() > 60 and panel.std() < 20)


def dialogue_text(img):
    """Small black and white copy of the text in the box, for `difference`."""
    return cv2.resize(cv2.threshold(gray_crop(img, DIALOGUE_TEXT), 170, 255, cv2.THRESH_BINARY)[1],
                      None, fx=0.25, fy=0.25, interpolation=cv2.INTER_AREA)


# --- Reset -------------------------------------------------------------------------------------

def intro_skip_shown(img):
    return "skip" in bright_text(img, INTRO_SKIP, 150)


def skill_arrow(img):
    """x of the skill icon the battle guide's yellow arrow points at (it bounces just above), or None."""
    for x in SKILL_ICONS_X:
        if color_fraction(img, (x - 35, 800, x + 35, 890), (22, 170, 215), (32, 255, 255)) > 0.2:
            return x
    return None


def arrow_at(img, x, y):
    """The tutorial's yellow arrow points down at (x, y) (0.24-0.33 while it bounces, else at most 0.04)."""
    box = (max(0, x - 40), max(0, y - 150), x + 40, max(1, y - 20))
    return color_fraction(img, box, (22, 170, 215), (32, 255, 255)) > 0.15


def animation_skip_shown(img):
    return "skip" in bright_text(img, ANIMATION_SKIP, 150)


def name_prompt_shown(img):
    return "name" in bright_text(img, NAME_TITLE, 150)


def text_box_open(img):
    return gray_crop(img, TEXT_BOX).mean() > 230


def login_screen(img):
    """Which screen between the start of the game and its guided battle this is, or None."""
    for name, box, words, level in LOGIN_SCREENS:
        text = read_text(gray_crop(img, box), LINE).lower() if level is None else bright_text(img, box, level)
        if words in text:
            return name
    return None


def terms_boxes(img):
    """The centres of the tick boxes of the terms, from top to bottom. They are looked for, because their
    place differs per screen size."""
    x0, y0, x1, y1 = TERMS_COLUMN
    mask = np.uint8(gray_crop(img, TERMS_COLUMN) < 235) * 255          # a box is grey or blue, on white
    n, _, stats, centers = cv2.connectedComponentsWithStats(mask)
    return sorted(((round(x0 + centers[i][0]), round(y0 + centers[i][1])) for i in range(1, n)
                   if all(28 < side < 60 for side in stats[i, [cv2.CC_STAT_WIDTH, cv2.CC_STAT_HEIGHT]])
                   and stats[i, cv2.CC_STAT_AREA] > 700), key=lambda center: center[1])


def terms_box_open(img):
    """Where the first required box without a (blue) tick is, or None when both are ticked. Also None if there
    are not three boxes (two required, then push notifications): then it is not known which is which."""
    boxes = terms_boxes(img)
    for x, y in boxes[:2] if len(boxes) == 3 else ():
        if color_fraction(img, (x - 15, y - 15, x + 15, y + 15), (100, 150, 150), (120, 255, 255)) < 0.3:
            return x, y
    return None


def europe_ticked(img):
    return color_fraction(img, EUROPE_TICK, (24, 180, 200), (34, 255, 255)) > 0.08


# --- Battles and missions ----------------------------------------------------------------------

def victory_shown(img):
    """The gold "VICTORY" banner (0.33 gold on the victory screen, at most 0.064 elsewhere)."""
    return color_fraction(img, VICTORY_BANNER, (18, 120, 180), (35, 255, 255)) > 0.2


def auto_battle(img):
    """True / False: Auto is on / off. None: the button is not showing, or is dimmed by a tip."""
    white = (gray_crop(img, AUTO_ICON) > 150).mean(axis=0)
    left, middle, right, edge = white[10:14].mean(), white[21:29].mean(), white[31:44].mean(), white[51:].mean()
    if left < 0.8 or edge > 0.1:
        return None
    if middle < 0.1 and right > 0.8:
        return True
    return False if 0.3 < middle < 0.8 and right < 0.5 else None


def team_screen_shown(img):
    return gold_button_at(img, 1668, 955) and "start" in bright_text(img, TEAM_START)


def battle_menu_shown(img):
    text = bright_text(img, MENU_LABELS)
    return "return" in text or "world" in text


def sort_tip_button(img):
    """One-time tip on the first free team screen: it only goes away through its own buttons
    (sort button -> Detailed Settings -> X). Returns where to tap next, or None."""
    if "detailed" in bright_text(img, (145, 475, 840, 525), 170):
        return 75, 855
    if "detailed" in bright_text(img, (1020, 318, 1830, 368), 170):
        return 1480, 190
    if "sort" in bright_text(img, (735, 65, 1185, 122)):
        return 1685, 108
    return None


def mission_ready(img):
    return color_fraction(img, MISSION_BUTTON, (32, 150, 90), (50, 255, 230)) > 0.4


# --- Daily missions and the New Summoner Special Support shop ----------------------------------

def daily_missions_shown(img):
    """The Daily Mission tab is open, with no popup or shop in front of it."""
    return "daily" in bright_text(img, DAILY_TAB)


def top_mission_changed(before, img):
    """Another mission is in the top row than in the screenshot `before`."""
    return float((cv2.absdiff(gray_crop(before, MISSION_NAME), gray_crop(img, MISSION_NAME)) > 60).mean()) > 0.02


def collect_ready(img, box):
    """The button in this box is an orange "Collect" (0.35), not a pale GO / Ongoing (0)."""
    return color_fraction(img, box, (0, 170, 130), (14, 255, 255)) > 0.2


def support_shop_shown(img):
    return "special support" in bright_text(img, SHOP_TITLE, 150)


def find_shop_card(img, word):
    """Centre x of the shop card whose title holds this word, or None. The name is read, because
    every card costs the same one token."""
    for left, width, text in read_words(gray_crop(img, SHOP_CARD_TITLES), SPARSE):
        if word in text.lower():
            return SHOP_CARD_TITLES[0] + left + width // 2
    return None


def shop_item_title(img):
    """Title of the item popup of the shop, e.g. "mystical scroll x20"."""
    return bright_text(img, SHOP_ITEM_TITLE)


def shop_message(img):
    """Text of the shop's "Purchase with 1 ...?" and "Purchase successful." popups."""
    return bright_text(img, SHOP_MESSAGE, 150)


# --- Summonhenge -------------------------------------------------------------------------------

def henge_open(img):
    return "summonh" in bright_text(img, HENGE_TITLE)


def find_scroll_row(img, name):
    """Centre y of the scroll row whose icon matches scroll_icons/<name>.png, or None.
    The titles use an outlined font OCR cannot read; the icons match at 0.96-1.00 and the
    other scrolls' icons at 0.37 at most."""
    icon = _template(os.path.join(SCROLL_ICON_DIR, name + ".png"))
    _, score, _, (_, top) = cv2.minMaxLoc(cv2.matchTemplate(crop(img, SCROLL_ICONS), icon, cv2.TM_CCOEFF_NORMED))
    y = SCROLL_ICONS[1] + top + 50
    return y if score >= 0.8 and 250 <= y <= 840 else None


def row_selected(img, y):
    """The scroll row at y is the selected one: its icon then matches the big selected-scroll
    icon at the top left (0.97-0.99, other rows at most 0.54)."""
    def color_histogram(patch):
        hist = cv2.calcHist([cv2.cvtColor(patch, cv2.COLOR_BGR2HSV)], [0, 1], None, [18, 8], [0, 180, 0, 256])
        return cv2.normalize(hist, hist).flatten()
    selected = color_histogram(crop(img, SELECTED_SCROLL_ICON))
    row = color_histogram(crop(img, (1155, max(0, y - 50), 1265, y + 50)))
    return cv2.compareHist(selected, row, cv2.HISTCMP_CORREL) > 0.8


def mileage_tip_shown(img):
    """The "Summon Mileage" tutorial tip: a flat dark brown box, BGR about (4, 20, 34)."""
    mean, std = cv2.meanStdDev(crop(img, MILEAGE_TIP))
    return bool(std.max() < 4 and mean.max() < 50)


def banner_state(img):
    """(label, ticked) of the banner left of the list, e.g. ("new summoner 5* summon (0/3)", True)."""
    ticked = color_fraction(img, BANNER_TICK, (22, 180, 190), (34, 255, 255)) > 0.08
    return bright_text(img, BANNER_LABEL, 150).strip(), ticked


def banner_popup_shown(img):
    """The monsters of a banner ("SP Summon"), with a Close button; a tap on the banner opens it."""
    return "close" in bright_text(img, BANNER_POPUP_CLOSE)


def four_star_button_free(img):
    """The 4★ Summon List button is readable, so no tip or list is in front of it."""
    text = bright_text(img, FOUR_STAR_BUTTON, 175)       # dimmed, nothing is brighter than 165
    return "summ" in text or "list" in text              # at 1280x720 "summen" was read sometimes


def four_star_on(img):
    b, g, r = crop(img, FOUR_STAR_ON).reshape(-1, 3).mean(axis=0)
    return bool(r > 140 and r > 1.8 * g and r > 1.8 * b)


def read_reveal_name(img):
    """Monster name on the summon reveal, e.g. 'Lv.1 Hellhound' -> 'Hellhound'."""
    # Gold text on a dark background: inverted, so OCR gets dark text on white
    text = read_text(_enlarged_binary(img, REVEAL_NAME, cv2.THRESH_BINARY_INV), LINE).strip()
    return re.sub(r"^\W*Lv\.?\s*\d+\s*", "", text, flags=re.IGNORECASE).strip() or text
