"""What one roll does, step by step: the sections in SCRIPT, in order.

A step is one of:
    tap(x, y, "what is tapped", wait=2)     tap, wait up to 2 s for the screen to change and settle,
                                            tap again if nothing changed. mode=ONCE / SOFT
                                            changes that, see game.Tap. Use ONCE for anything that
                                            spends something. settle=False goes on at the first change,
                                            for a tap that starts an animation. Without wait the tap
                                            is not checked.
    arrow(x, y, "what is tapped")           for the tutorial: tap once its yellow arrow points there,
                                            until the arrow is gone
    talk((x, y))                            tap through a dialogue, until the arrow points at (x, y)
    do(Bot.some_action, arguments...)       any other action of game.Bot

Coordinates are on a 1920x1080 screen, whatever size the emulator runs at.
"""
from dataclasses import dataclass, field
from typing import Callable

from game import Bot, Tap

ONCE, SOFT = Tap.ONCE, Tap.SOFT


@dataclass(frozen=True)
class Step:
    action: Callable
    args: tuple = ()
    options: dict = field(default_factory=dict)
    label: str = ""

    def run(self, bot):
        self.action(bot, *self.args, **self.options)

    def __str__(self):
        text = " ".join([self.action.__name__, *map(str, self.args)])
        return f"{text} ({self.label})" if self.label else text


def tap(x, y, label, wait=None, mode=Tap.RETRY, settle=True):
    return Step(Bot.tap, (x, y), {"wait": wait, "mode": mode, "settle": settle}, label)


def arrow(x, y, label):
    return Step(Bot.arrow_tap, (x, y), label=label)


def talk(until=None):
    return Step(Bot.dialogue, options={"until": until})


def do(action, *args):
    return Step(action, args)


# --- Steps that come back in several sections ---------------------------------------------------

UNKNOWN_SCROLL_Y, MYSTICAL_SCROLL_Y = 290, 480        # rows of the scroll list during the tutorial


def confirm_yes(label, x=790, y=652):
    return arrow(x, y, f"Yes: {label}")


def tutorial_summon(row_y, read_name=True):
    """Map -> Summonhenge -> one summon from the scroll row at row_y -> OK on the reveal."""
    return [
        arrow(1448, 975, "Summon, on the map"),
        arrow(1490, row_y, "scroll"),
        arrow(536, 940, "Summon"),
        confirm_yes("summon"),
        do(Bot.skip_animation, 1540, 870),
        *([do(Bot.read_name)] if read_name else []),
        do(Bot.tap_ok, 1540, 870, 12),
    ]


def open_garen_forest(tapper, **options):
    return [
        tapper(1078, 975, "Battle", **options),
        tapper(490, 480, "Garen Forest", **options),
    ]


# --- One roll ----------------------------------------------------------------------------------

SCRIPT = {
    # Clear the game's data but keep its resources: no 30 minutes between two resets, as Reset Game has
    "reset": [
        do(Bot.clear_account),
    ],
    # Age, terms, notifications, server, guest login, and the battle every new login gets
    "login": [
        do(Bot.new_login),
        do(Bot.guided_battle),
    ],
    "intro": [
        do(Bot.skip_intro),
        tap(840, 302, "name field"),
        do(Bot.type_name),
        tap(1763, 31, "keyboard Done", wait=1),
        tap(1355, 302, "OK", wait=4),
    ],
    # The tutorial from here to tutorial_end is needed every roll
    "first_summons": [
        talk((950, 560)),
        arrow(950, 560, "Pond of Mana"),
        talk((1448, 975)),
        *tutorial_summon(UNKNOWN_SCROLL_Y),
        talk((1448, 975)),
        *tutorial_summon(MYSTICAL_SCROLL_Y, read_name=False),     # Fairy
        talk((1078, 975)),                         # "How about a warm-up?"
    ],
    "warmup_battle": [
        *open_garen_forest(arrow),
        arrow(1765, 385, "Outskirts: Battle"),
        arrow(215, 930, "Fairy as leader"),
        arrow(375, 780, "Hellhound"),
        arrow(1668, 762, "Start Battle"),
        # Auto Battle is locked below Summoner Lv 2: tap the two enemies in turn
        do(Bot.tap_battle, (920, 270), (1200, 280)),
    ],
    "third_summon": [
        talk((1448, 975)),                         # victory screen, "We got a new Summon Scroll!"
        *tutorial_summon(UNKNOWN_SCROLL_Y),           # Vagabond
        talk((1265, 960)),
    ],
    # Engrave the Energy rune on the monster and power it up
    "rune": [
        arrow(1265, 960, "Monster"),
        arrow(1060, 540, "Rune tab"),
        arrow(1338, 635, "Rune button"),
        arrow(1243, 635, "Energy rune in the list"),
        arrow(1240, 665, "rune slot 1"),
        arrow(690, 820, "Engrave"),
        confirm_yes("engrave"),
        talk((1500, 245)),                         # "Rune engraving complete"
        arrow(1500, 245, "engraved rune in slot 1"),
        arrow(690, 372, "Power-up"),
        arrow(718, 850, "Power-up button (+1 -> +6 ATK)"),
        talk((1820, 980)),
    ],
    # Buy and place the Power-up Circle
    "shop": [
        arrow(1820, 980, "Shop"),
        arrow(998, 795, "Building: GO"),        # second card since 2026-12-25
        arrow(416, 436, "Power-up Circle"),
        arrow(960, 900, "Buy (1,000 mana)"),
        confirm_yes("purchase", 795, 660),
        do(Bot.place_building),
        talk((1450, 980)),                         # "First, let's try the power-up with the Hellhound"
        arrow(1450, 980, "Power-up, on the circle"),
    ],
    "powerup": [
        arrow(1400, 290, "Hellhound"),
        arrow(618, 800, "material slot (+)"),
        arrow(455, 475, "mushroom, first in the material list"),
        arrow(960, 985, "OK"),
        arrow(618, 970, "Power-up"),
        confirm_yes("power-up"),
        do(Bot.skip_animation, 1540, 870),
        do(Bot.tap_ok, 1540, 870, 12),
        talk((110, 300)),                         # "Congrats! The Hellhound leveled up!"
    ],
    "final_battle": [
        arrow(110, 300, "Quest"),
        arrow(785, 302, "quest '!' bubble"),
        talk((1078, 975)),                             # Durand, then Ellia
        *open_garen_forest(arrow),
        arrow(1125, 205, "close the Drop Info tip"),
        arrow(1765, 585, "South: Battle"),
        arrow(375, 940, "third team member"),
        arrow(1668, 762, "Start Battle"),
        do(Bot.start_auto),
        do(Bot.finish_battle),                        # also taps the tip about Auto away
    ],
    "tutorial_end": [
        do(Bot.return_home),                          # check-in popup, Ellia's dialogue
        do(Bot.open_summoners_way),
        do(Bot.dialogue),
        tap(1835, 40, "close Summoner's Way", wait=2),
    ],
    # Recommended 4★ list on, New Summoner 5★ list on, New Monster Special Summon off.
    # The lists show left of the scroll list while the Mystical Scroll is selected.
    "summon_lists": [
        do(Bot.open_summonhenge),
        do(Bot.select_scroll, "mystical"),
        do(Bot.open_4star_list),
        do(Bot.dialogue, 960, 860),               # Ellia's text, above the OK button under it
        tap(1660, 912, "Auto Register", wait=3),
        tap(1553, 805, "Recommended Monsters", wait=3),
        Step(Bot.confirm, (790, 652), label="Yes: register"),
        do(Bot.close_4star_list),
        do(Bot.check_4star_on),                       # registering switches it on by itself
        do(Bot.new_summoner_list),
        do(Bot.go_home),
    ],
    # Two daily missions: a token and 100,000 mana; the token buys 20 Mystical Scrolls.
    # Before the forest: once stage 7 is cleared, the game allows nothing but collecting that mission.
    "support_shop": [
        do(Bot.buy_support_scrolls),
    ],
    # Stages 3-7 on auto; stage 7 (Hollows) completes the first mission
    "garen_forest": [
        *open_garen_forest(tap, wait=4),
        tap(1765, 785, "East (stage 3): Battle", wait=4),
        do(Bot.clear_stages, 5),
        do(Bot.return_home),
    ],
    # 10 Mystical Scrolls and 100,000 mana
    "mission": [
        do(Bot.collect_mission),
    ],
    # All 30 scrolls; the goal is checked afterwards
    "mystical": [
        do(Bot.mystical_summon, 3),
    ],
}
