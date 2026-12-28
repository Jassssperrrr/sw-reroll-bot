"""The actions of the bot: everything that taps, waits, and checks the result on screen.

script.py lists which actions make up a roll. Reading the screen is in vision.py.

Every action checks what it did. When something stays wrong it calls `pause`, which waits for the
user, who can fix the screen, jump to another step, or stop. Or it starts a new roll, if that is set.
"""
import enum
import itertools
import logging
import random
import time

import monsters
import vision
from device import KEYCODE_F

log = logging.getLogger("reroll")

ACCOUNT_PREFIX = "reset"       # account name: this + 9 random digits
TAP_RETRIES = 2                # extra taps when a tap changes nothing
FRAME = 0.1                    # at least this long from one screenshot to the next
SETTLE = 0.3                   # a screen has settled when nothing changed this long
TAP_GAP = 0.4                  # pause after a tap that is not checked
DIALOGUE_GAP = 0.09            # between two taps on a dialogue box; just under FRAME, to tap on every screenshot
DIALOGUE_QUIET = 1.0           # a dialogue is over when its box is gone and nothing moves this long
DIALOGUE_STUCK = 1.5           # or when the same text stays this long: it waits for another tap
DIALOGUE_START = 10            # the same, while no box has shown yet
DIALOGUE_ARROW = 20            # instead of these three, when it has to lead to the tutorial's arrow
DIALOGUE_TIMEOUT = 90
ARROW_TIMEOUT = 20             # for the tutorial's arrow to point at the next button (normally under 2)
RESTART_TIMEOUT = 120          # from the guided battle to the name prompt
GAME_WINDOW_TIMEOUT = 7        # from opening the game to its window (normally 2-5); then it froze, for good
FREEZE_LIMIT = 15              # times in a row to open a game that froze like that (about half the starts do)
GAME_START_TIMEOUT = 30        # from its window to its first screen (normally 10); then it hangs
REOPEN_LIMIT = 5               # times to close and open a game that hangs later on, before asking the user
LOGIN_SCREEN_TIMEOUT = 30      # for one login screen to go away after its taps
CONNECTION_TRIES = 6           # failed connections in one login, before asking the user; after the
                               # second the game is opened again, after the fourth its data is cleared again
LOGIN_TIMEOUT = 180            # without a screen it knows; checking for updates took over a minute
BATTLE_TIMEOUT = 240
PACK_WATCH = 1                 # how long to look for the offers after a 5★ summon; Summon 10 looks again
SCREEN_TIMEOUT = 40            # for a screen that needs several taps to reach

# The question of a pause. reroll_gui.pyw answers it with buttons and cuts it from the output.
PAUSE_PROMPT = ("    Fix the screen if needed, then press Enter "
                "(or type a step number to jump there, or q to stop): ")

# Places to tap that several actions use
DIALOGUE = (960, 950)
AUTO_BUTTON = (355, 1010)
NEUTRAL = (960, 1040)          # advances result screens; does nothing on the menu after a battle
INTRO_SKIP = (1855, 1043)
GUIDE_TARGETS = [(645, 370), (1015, 370), (840, 330), (455, 390), (1230, 390), (1070, 780)]
                               # guided battle: enemies of wave 1, boss, its helpers, an ally
SKILL_Y = 985
# Where to tap on the screens of a new login, see vision.login_screen
LOGIN_TAPS = {"age": (1212, 504),              # 16 or older
              "server": (960, 945),            # OK
              "login": (725, 740),             # Sign in as a Guest
              "guest": (790, 780),             # Yes
              "title": (960, 915)}             # Touch to Start
TERMS_START = (1212, 721)      # Game Start
SERVER_EUROPE = (668, 547)
NAME_OK = (1355, 302)          # next to the name field
KEYBOARD_CANCEL = (1848, 40)   # of the text box at the top of the screen
RESULTS_OK = (1177, 980)       # on the results of a Summon 10
LIST_OK = (960, 980)           # on the 4★ Summon List
ANIMATION_SKIP = (1750, 1040)
SCROLL_LIST_X = 1490
PLACE_OK = (1635, 980)         # under a building that is being placed
SUMMON_BUTTON = (1448, 975)    # on the map, when the Summonhenge is selected
MISSION_BUTTON = (1448, 975)   # the same spot, when it is not
MISSION_COLLECT = (1675, 570)  # button of the top daily mission
POINTS_COLLECT = (1675, 414)   # button of the mission point rewards
SUMMONERS_WAY = (110, 460)     # on the map
SUPPORT_SHOP = (1700, 165)     # banner at the top right of the missions
# The Summonhenge on the map: at first, and after the first mission, which centres the map on it. The other
# spots are beside those two, for when a monster on it blocks a tap.
HENGE_SPOTS = [(525, 430), (955, 520), (440, 440), (870, 530), (610, 430), (1040, 520)]


class Tap(enum.Enum):
    """What to do when a checked tap changes nothing on screen."""
    RETRY = "retry"            # tap again, up to TAP_RETRIES times
    ONCE = "once"              # never tap twice (it spends something or confirms): pause
    SOFT = "soft"              # fine, go on (e.g. a row the game may have selected already)


class StopBot(Exception):
    """The bot has to stop."""


class RestartRoll(Exception):
    """This roll is stuck: go on with a new account."""


class JumpTo(Exception):
    """Carry on from another place in the script: a step number or a section name."""

    def __init__(self, target):
        super().__init__(target)
        self.target = target


def on_try(attempt):
    return f" on try {attempt}" if attempt > 1 else ""


class Bot:
    def __init__(self, device, catalog, state, restart=False):
        self.device = device
        self.catalog = catalog
        self.state = state
        self.roll = None               # monsters.Roll of the current account, set per roll
        self.player = None             # account name typed in this run
        self.new_account = False       # this run cleared the data, and has not logged in since
        self.restart = restart         # start a new roll instead of a pause
        self.step_count = 0            # highest step number a pause accepts, set by the runner

    # --- Asking the user ---------------------------------------------------------------------

    def pause(self, message):
        """Wait for the user. Returns when they press Enter; raises JumpTo or StopBot. With `restart` on it
        raises RestartRoll instead, but never for an account that has the goal."""
        if self.restart and not self.roll.has_goal():
            raise RestartRoll(message)
        log.info(f"*** {message}")
        while True:
            try:
                answer = input(PAUSE_PROMPT).strip().lower()
            except EOFError:           # no keyboard attached (e.g. run from another program)
                raise StopBot("nobody to answer the pause") from None
            if not answer:
                return
            if answer == "q":
                raise StopBot("stopped at a pause")
            if answer.isdigit() and int(answer) < self.step_count:
                raise JumpTo(int(answer))
            print(f"    Not understood. Steps go from 0 to {self.step_count - 1}.")

    # --- Waiting -----------------------------------------------------------------------------

    def screens(self, timeout, poll=FRAME):
        """Screenshots for `timeout` s (at least one), a new one every `poll` s, or as soon as the
        caller is done with the last one if that takes longer."""
        end = time.time() + timeout
        while True:
            taken = time.time()
            yield self.device.screenshot()
            if time.time() > end:
                return
            time.sleep(max(0.0, taken + poll - time.time()))

    def wait_for(self, test, timeout, poll=FRAME, delay=0.0):
        """Take screenshots until test(screenshot) is true. Returns whether it was, within
        `timeout` s. delay: wait this long before the first look."""
        time.sleep(delay)
        return any(test(img) for img in self.screens(timeout - delay, poll))

    def wait_change(self, before, timeout, near=None, settle=True):
        """Wait until the screen differs from `before` and then settles (settle=False: only until it
        differs, for a tap that starts an animation). Returns whether it changed.
        With near=(x, y), a change in the box around that point also counts."""
        whole_before = vision.fingerprint(before)
        near_before = vision.local_fingerprint(before, *near) if near else None
        still, seen_change = None, False
        for img in self.screens(timeout):
            current = vision.fingerprint(img)
            if not seen_change:
                seen_change = vision.difference(whole_before, current) > vision.CHANGE_FRAC or (
                    near is not None
                    and vision.difference(near_before, vision.local_fingerprint(img, *near)) > vision.LOCAL_FRAC)
                if seen_change and not settle:
                    return True
            # Compared with the screen from up to SETTLE s ago: a slow fade hardly differs between two shots.
            if seen_change:
                if still is None or vision.difference(still, current) >= vision.STABLE_FRAC:
                    still, still_since = current, time.time()
                elif time.time() - still_since >= SETTLE:
                    return True
        return seen_change

    def wait_still(self, timeout=3):
        """Wait until nothing moves any more, e.g. a list that slides on after a swipe."""
        still = None
        for img in self.screens(timeout):
            current = vision.fingerprint(img)
            if still is None or vision.difference(still, current) >= vision.STABLE_FRAC:
                still, still_since = current, time.time()
            elif time.time() - still_since >= SETTLE:
                return

    # --- Basic steps -------------------------------------------------------------------------

    def tap(self, x, y, wait=None, mode=Tap.RETRY, settle=True):
        """Tap, and wait up to `wait` s for the screen to change and settle (see wait_change); `mode`
        says what to do if it does not. Without `wait` the tap is not checked."""
        if wait is None:
            self.device.tap(x, y)
            time.sleep(TAP_GAP)
            return
        timeout = max(wait, 2)
        tries = 1 + TAP_RETRIES if mode is Tap.RETRY else 1
        attempt = 0
        while attempt < tries:
            attempt += 1
            before = self.device.screenshot()
            self.device.tap(x, y, retry=mode is Tap.RETRY)
            start = time.time()
            # ONCE taps (they spend something) must change the whole screen: a monster walking
            # past the button once made a missed Summon 10 look like a hit.
            if self.wait_change(before, timeout, near=None if mode is Tap.ONCE else (x, y),
                                settle=settle):
                log.info(f"  ok after {time.time() - start:.1f}s (max {timeout}s){on_try(attempt)}")
                return
            if mode is Tap.SOFT:
                log.info(f"  no change after {timeout}s (soft: already selected?), going on")
                return
            log.warning(f"  no screen change after {timeout}s, try {attempt}/{tries}")
            # A "Login expired" / network popup blocks every tap: deal with it before retrying.
            popup = self.recover_connection()
            if popup:
                self.pause(f"The game showed {popup!r} and OK was tapped through it. Log back in if the "
                           f"title screen shows, put the game where this step expects it (tap at {x}, {y}), "
                           "then press Enter to retry it, or type the step number to resume from. If it "
                           "happened during the reset, check whether the reset went through.")
                attempt = 0
        self.pause(f"Tap at ({x}, {y}) changed nothing.")

    def arrow_tap(self, x, y):
        """Tap where the tutorial's yellow arrow points, as soon as it does, until the arrow is gone.
        The game ignores a tap that comes before the arrow, or while the screen still loads; the
        arrow then stays. So tapping again is safe, also for something that spends mana."""
        start = time.time()
        if not self.wait_for(lambda img: vision.arrow_at(img, x, y), ARROW_TIMEOUT):
            log.warning(f"  no arrow at ({x}, {y}) within {ARROW_TIMEOUT}s, tapping anyway")
            self.tap(x, y, wait=3)
            return
        shown = time.time() - start
        attempt, end = 0, time.time() + ARROW_TIMEOUT
        while time.time() < end:
            attempt += 1
            self.device.tap(x, y)
            if self.wait_for(lambda img: not vision.arrow_at(img, x, y), 0.6):
                log.info(f"  arrow after {shown:.1f}s, ok after {time.time() - start:.1f}s{on_try(attempt)}")
                return
        self.pause(f"The arrow at ({x}, {y}) does not go away. Tap there, then press Enter.")

    def confirm(self, x, y, timeout=8):
        """Tap Yes once (it can spend something) as soon as it shows, until the question is gone."""
        def yes_shown(img):
            return vision.gold_button_at(img, x, y)
        if not self.wait_for(yes_shown, 4):
            self.pause(f"No Yes button appeared at ({x}, {y}). Answer the question, then press Enter.")
            return
        self.wait_still(1)                        # the game ignores a tap while the question still opens
        self.device.tap(x, y, retry=False)
        if not self.wait_for(lambda img: not yes_shown(img), timeout):
            self.pause(f"The question did not go away after Yes at ({x}, {y}). Answer it, then press Enter.")

    def tap_until(self, x, y, test, what, timeout=4, once=False, tries=1 + TAP_RETRIES):
        """Tap, and go on the moment test(screenshot) is true. Taps again after `timeout` s without
        that, unless once=True (it spends something)."""
        for _ in range(1 if once else tries):
            self.device.tap(x, y, retry=not once)
            if self.wait_for(test, timeout, delay=0.1):
                return
        self.pause(f"Tapped ({x}, {y}) and waited for {what}, but it did not come. "
                   "Get there, then press Enter.")

    def dialogue(self, x=DIALOGUE[0], y=DIALOGUE[1], until=None):
        """Tap through a dialogue: fast while its text box is on screen, slower while it is
        not (some screens in between have no box). Done when there is no box and the screen has been
        still for a moment: the game is then waiting for some other tap (an arrow).
        Some boxes stay up while the game waits for another tap: the text then stays the same.
        until=(x, y): done, at once, when the tutorial's arrow points there; waits longer for that."""
        start = still_since = time.time()
        last_tap, taps, seen_box, previous = start, 0, False, None
        page, page_since = None, start
        stuck, quiet = (DIALOGUE_ARROW, DIALOGUE_ARROW) if until else (DIALOGUE_STUCK, DIALOGUE_QUIET)
        for img in self.screens(DIALOGUE_TIMEOUT):
            now = time.time()
            if until and vision.arrow_at(img, *until):
                log.info(f"  dialogue led to the arrow after {taps} taps ({now - start:.1f}s)")
                return
            if vision.dialogue_shown(img):
                seen_box, previous, still_since = True, None, now
                gap = DIALOGUE_GAP
                text = vision.dialogue_text(img)
                if page is None or vision.difference(page, text) > vision.TEXT_FRAC:
                    page, page_since = text, now
                elif now - page_since > stuck:
                    log.info(f"  dialogue waits for another tap after {taps} taps ({now - start:.1f}s)")
                    return
            else:
                page = None
                # Whole screen only: the arrow bouncing at the next button is not a dialogue.
                current = vision.fingerprint(img)
                if previous is None or vision.difference(previous, current) > vision.CHANGE_FRAC:
                    still_since = now
                elif now - still_since > (quiet if seen_box or until else DIALOGUE_START):
                    log.info(f"  dialogue done after {taps} taps ({now - start:.1f}s)")
                    return
                previous = current
                gap = 0.6
            if now - last_tap > gap:
                self.device.tap(x, y)
                last_tap, taps = time.time(), taps + 1
        log.warning(f"  dialogue still going after {DIALOGUE_TIMEOUT}s")

    def skip_animation(self, x, y, timeout=20):
        """Tap SKIP as soon as a summon or power-up animation offers it, until the OK button of the
        result shows at (x, y)."""
        for img in self.screens(timeout):
            if vision.gold_button_at(img, x, y):
                return
            if vision.animation_skip_shown(img):
                self.device.tap(*ANIMATION_SKIP)
                time.sleep(0.1)
        self.pause(f"The animation did not end within {timeout}s. Get to its OK button, then press Enter.")

    def tap_ok(self, x, y, timeout):
        """Wait for the gold OK button to appear at (x, y), then tap it until it is gone.
        A plain tap fired during the reveal animation, before the panel showed, and was lost."""
        if not self.wait_for(lambda img: vision.gold_button_at(img, x, y), timeout):
            self.pause(f"No OK button appeared at ({x}, {y}) within {timeout}s.")
            return
        for attempt in range(1, 16):              # after a power-up it takes seconds before OK works
            self.device.tap(x, y)
            if self.wait_for(lambda img: not vision.gold_button_at(img, x, y), 0.5):
                log.info(f"  OK tapped{on_try(attempt)}")
                return
        self.pause(f"The OK button at ({x}, {y}) did not go away.")

    def recover_connection(self, timeout=180):
        """If a login-expired / network popup is up, tap OK through it (and the ones that follow,
        e.g. "Network connection delayed" then "Failed to connect" on the title screen) until none
        is left. Returns the first popup's text, or None if there was none."""
        first = vision.connection_popup(self.device.screenshot())
        if not first:
            return None
        log.warning(f"  connection popup: {first!r}")
        end, quiet = time.time() + timeout, 0
        while time.time() < end and quiet < 2:
            img = self.device.screenshot()
            if vision.connection_popup(img):
                quiet = 0
                button = vision.popup_ok_button(img)
                if button:
                    log.info(f"  tapping OK at {button}")
                    self.device.tap(*button)
                time.sleep(4)
            else:
                quiet += 1
                time.sleep(3)
        return first

    # --- Home map ----------------------------------------------------------------------------

    def go_home(self, watch=0):
        """Close what is open (Summonhenge, Hive popup, 5★ packs) until the home map shows. Taps an
        X only when not home: on the home map that spot is next to the energy bar.
        watch: look this long for the popups that can come up a moment later."""
        for attempt in range(7):
            img = self.device.screenshot()
            if vision.at_home(img):
                log.info("  home map" + (" (after closing)" if attempt else ""))
                self.dismiss_late_popups(watch)
                return
            if attempt == 6:
                break
            if vision.pack_close(img):
                self.close_pack(img)
                continue
            # The Hive popup is only ever closed: its button would log in to an account.
            self.device.tap(*((1440, 90) if vision.hive_popup_shown(img) else (1855, 88)))
            self.wait_change(img, 3)
        self.pause("Not on the home map. Go to the home map, then press Enter.")

    def dismiss_late_popups(self, watch):
        """The review popup and the 5★ packs can appear a moment after the home map shows, also
        one after the other: close them until none has come for `watch` s."""
        for _ in range(5):
            if not self.wait_for(lambda img: vision.review_popup_shown(img) or vision.pack_close(img),
                                 watch):
                return
            before = self.device.screenshot()
            if vision.pack_close(before):
                self.close_pack(before)
            elif vision.review_popup_shown(before):
                log.info("  review popup: tapping Later")
                self.device.tap(1120, 750)        # Later (never Go: that opens the store)
                self.wait_change(before, 3)

    def close_pack(self, img):
        """Close the pack for sale that is on the screenshot img, by its X (or Yes on "Close the pop-up
        now?"): never buy it."""
        log.info("  closing a 5★ pack")
        self.device.tap(*vision.pack_close(img))
        self.wait_change(img, 3)

    def return_home(self, timeout=90):
        """From the menu after a battle: Return, then through any popup or dialogue to the home map."""
        home_since = None
        for img in self.screens(timeout):
            home = vision.at_home(img)
            if not home:
                home_since = None
            if vision.checkin_shown(img):
                self._close_checkin(img)
            elif vision.battle_menu_shown(img):
                self.device.tap(1573, 880)        # Return
            elif vision.way_prompt_shown(img):
                log.info("  the game points at Summoner's Way")
                return
            elif home:                            # a popup or dialogue can still follow
                home_since = home_since or time.time()
                if time.time() - home_since > 1:
                    log.info("  home map")
                    return
            else:
                self.device.tap(*(vision.find_ok(img) or DIALOGUE))
            time.sleep(0.25)
        self.pause("Could not get back to the home map. Go there, then press Enter.")

    def _close_checkin(self, img):
        """A tap that lands while the calendar opens can hit an item: OK that popup away first."""
        self.device.tap(*(vision.find_ok(img) or (1690, 60)))      # or the calendar's X

    # --- Reset and name ----------------------------------------------------------------------

    def clear_account(self):
        """Clear the game's data, but not its downloaded resources, and start it again. This drops
        the guest account, and the next one does not have to wait 30 minutes as after Reset Game."""
        self.device.clear_game_data()
        self.state.mark_reset()                   # the account is gone from here on
        self.new_account = True
        log.info("  data cleared, resources kept")
        self.device.start_game()

    def new_login(self):
        """From the start of the game to its guided battle, as a new guest. Taps only screens it knows.
        The game sometimes hangs while it starts: it is then closed and opened again."""
        start = known = checked = shown = time.time()
        previous, reopened, waited_long, failed = None, 0, False, 0
        window, opened, frozen = False, start, 0  # whether the game has its window, when it was opened
        for img in self.screens(6 * LOGIN_TIMEOUT, poll=0.2):
            if vision.dialogue_shown(img):
                self.new_account = False
                log.info(f"  guided battle after {time.time() - start:.0f}s")
                return
            screen = vision.login_screen(img)
            if not window and not screen:
                if self.device.game_window_shown():
                    window, known, frozen = True, time.time(), 0
                elif time.time() - opened > GAME_WINDOW_TIMEOUT:
                    if frozen == FREEZE_LIMIT:
                        break
                    frozen += 1
                    log.warning(f"  the game froze while it opened, opening it again ({frozen} of at most {FREEZE_LIMIT})")
                    self.device.reopen_game()
                    opened = time.time()
                    time.sleep(2)                 # until the old screen is gone
                else:
                    time.sleep(0.5)
                continue
            if screen != previous:
                shown = time.time()
            quiet = time.time() - known
            if screen:
                hangs = screen == "not responding" or time.time() - shown > LOGIN_SCREEN_TIMEOUT
            else:
                hangs = quiet > (LOGIN_TIMEOUT if previous else GAME_START_TIMEOUT)
            if hangs:
                # A long wait after the first screens can also be a question the bot does not know, such as
                # a download: reopening once is enough to find out.
                if reopened == REOPEN_LIMIT or previous and not screen and waited_long:
                    break
                waited_long = waited_long or bool(previous and not screen)
                reopened += 1
                log.warning(f"  the game hangs ({screen or f'nothing for {quiet:.0f}s'}), opening it again "
                            f"({reopened} of at most {REOPEN_LIMIT})")
                self.device.reopen_game()
                known, previous, window, opened = time.time(), None, False, time.time()
                time.sleep(2)                     # until the old screen is gone
            elif screen:
                known = time.time()
                if screen != previous:
                    log.info(f"  screen: {screen}")
                if screen == "terms":
                    # Only the two required boxes; the third one is for push notifications
                    self.device.tap(*(vision.terms_box_open(img) or TERMS_START))
                elif screen == "server" and not vision.europe_ticked(img):
                    self.device.tap(*SERVER_EUROPE)
                else:
                    self.device.tap(*LOGIN_TAPS[screen])
                time.sleep(0.8)
                previous = screen
            elif time.time() - checked > 5:
                if self.recover_connection():     # back to the title screen: the login starts again from there
                    known, failed = time.time(), failed + 1
                    if failed == CONNECTION_TRIES:
                        break
                    if failed % 2 == 0:
                        # A login that broke off halfway can keep failing until its data is gone. Only if this
                        # run made that login: it must never clear an account the user loaded.
                        if failed == 4 and self.new_account:
                            log.warning("  no connection 4 times, clearing the data of this login")
                            self.clear_account()
                        else:
                            log.warning(f"  no connection {failed} times, opening the game again")
                            self.device.reopen_game()
                        known, previous, window, opened = time.time(), None, False, time.time()
                        time.sleep(2)             # until the old screen is gone
                checked = time.time()
        self.new_account = False                  # the user may load an account of their own now
        self.pause("The game does not start, cannot reach its login server, or shows a screen the bot does not "
                   "know (does it want to download an update?). Get to the guided battle, then press Enter.")

    def type_name(self):
        self.player = ACCOUNT_PREFIX + "".join(random.choices("0123456789", k=9))
        log.info(f"  name: {self.player}")
        self.device.type_text(self.player)

    def confirm_name(self):
        """Tap OK until the game no longer asks for the name. A slow game can lose the tap, or open the empty
        text box again: Cancel keeps the name that is already filled in."""
        for img in self.screens(SCREEN_TIMEOUT):
            if vision.text_box_open(img):
                self.device.tap(*KEYBOARD_CANCEL)
                self.wait_for(lambda now: not vision.text_box_open(now), 3)
            elif vision.name_prompt_shown(img):
                self.device.tap(*NAME_OK)
                self.wait_for(lambda now: not vision.name_prompt_shown(now), 3)
            else:
                log.info("  name accepted")
                return
        self.pause("The game still asks for the name. Fill it in, then press Enter.")

    def skip_intro(self):
        """Tap SKIP as soon as the intro video shows it, until the game asks for a name."""
        start, skipped = time.time(), False
        for img in self.screens(RESTART_TIMEOUT):
            if vision.name_prompt_shown(img):
                log.info(f"  asked for a name after {time.time() - start:.1f}s")
                return
            if vision.intro_skip_shown(img):
                if not skipped:
                    log.info(f"  SKIP showed after {time.time() - start:.1f}s")
                skipped = True
                self.device.tap(*INTRO_SKIP)
                time.sleep(0.5)
        self.pause("The game did not get from the intro video to the name prompt. Get there, then press Enter.")

    def guided_battle(self):
        """The battle Lycana explains to a new login: tap her text, the skill the yellow arrow points
        at, and else the enemies and an ally in turn, until the intro video offers SKIP."""
        start, spots = time.time(), itertools.cycle(GUIDE_TARGETS)
        for img in self.screens(BATTLE_TIMEOUT):
            if vision.intro_skip_shown(img) or vision.name_prompt_shown(img):
                log.info(f"  guided battle over after {time.time() - start:.0f}s")
                return
            skill = vision.skill_arrow(img)
            if skill:
                self.device.tap(skill, SKILL_Y)
                time.sleep(0.6)
            else:
                self.device.tap(*(DIALOGUE if vision.dialogue_shown(img) else next(spots)))
                time.sleep(0.2)
        self.pause(f"The guided battle is not over after {BATTLE_TIMEOUT}s. Win it, then press Enter.")

    # --- Battles -----------------------------------------------------------------------------

    def tap_battle(self, *enemies):
        """Battle without auto, from Start Battle on: tap the intro dialogue and the tips away, and
        the enemies in turn, until the VICTORY banner shows."""
        start = time.time()
        spots = itertools.cycle([*enemies, DIALOGUE])
        for img in self.screens(BATTLE_TIMEOUT):
            if vision.victory_shown(img):
                log.info(f"  victory after {time.time() - start:.0f}s")
                return
            self.device.tap(*(DIALOGUE if vision.dialogue_shown(img) else next(spots)))
            time.sleep(0.2)
        self.pause(f"No victory after {BATTLE_TIMEOUT}s. Win the battle, then press Enter.")

    def start_auto(self):
        """From Start Battle on: tap through the loading screen's dialogue and switch Auto on."""
        for img in self.screens(SCREEN_TIMEOUT):
            auto = vision.auto_battle(img)
            if auto:
                log.info("  auto is on")
                return
            if vision.dialogue_shown(img):
                self.device.tap(*DIALOGUE)
                time.sleep(0.1)
            elif auto is False:
                self.device.tap(*AUTO_BUTTON)
                self.wait_for(vision.auto_battle, 1.5, delay=0.2)
        self.pause("Could not switch Auto on. Switch it on, then press Enter.")

    def finish_battle(self, label="The battle", story_delay=0):
        """A battle on auto: tap through story text (after story_delay s, while it loads), the
        victory screens and drops to the menu."""
        story_from, won = time.time() + story_delay, False
        while True:
            for img in self.screens(BATTLE_TIMEOUT):
                # Stage 7 ends on the home map after its dialogue
                if vision.battle_menu_shown(img) or (won and vision.at_home(img)):
                    if not won:
                        log.warning("  the battle menu showed without a victory banner")
                    return
                won = won or vision.victory_shown(img)
                if won:
                    self.device.tap(*(vision.find_ok(img) or NEUTRAL))
                elif time.time() > story_from or vision.dialogue_shown(img):
                    self.device.tap(*NEUTRAL)
                time.sleep(0.2)
            self.recover_connection()
            self.pause(f"{label} is not finished after {BATTLE_TIMEOUT}s (lost?). Get to its "
                       "victory menu, then press Enter.")

    def clear_stages(self, count):
        """From a team screen: play `count` stages in a row on auto (Next Stage in between), ending
        on the menu of the last one. Every action follows from what is on screen."""
        for n in range(1, count + 1):
            self._open_team_screen()
            start = time.time()
            self._start_battle()
            self.finish_battle(f"Stage {n} of {count}", story_delay=12)
            log.info(f"  stage {n}/{count} cleared in {time.time() - start:.0f}s")

    def _open_team_screen(self):
        """Menu -> Next Stage -> team screen, through the popups and tips on the way."""
        while True:
            for img in self.screens(SCREEN_TIMEOUT):
                if vision.team_screen_shown(img):
                    return
                if vision.battle_menu_shown(img):
                    self.device.tap(1305, 585)    # Next Stage
                else:
                    self.device.tap(*(vision.sort_tip_button(img) or vision.find_ok(img) or NEUTRAL))
                time.sleep(0.3)
            self.pause("Expected the team screen of the next stage. Open it, then press Enter.")

    def _start_battle(self):
        while True:
            for img in self.screens(SCREEN_TIMEOUT):
                if not vision.team_screen_shown(img):
                    return
                self.device.tap(1668, 762)
                self.wait_for(lambda img: not vision.team_screen_shown(img), 3, delay=0.2)
            self.pause("Start Battle does nothing. Start the battle, then press Enter.")

    # --- Daily missions and the New Summoner Special Support shop ------------------------------

    def buy_support_scrolls(self):
        """Collect daily missions ("Start of the Day", the first, gives the token) until their points give
        100,000 mana for the summons, and buy the 20 Mystical Scrolls with the token."""
        self._open_missions()
        self._collect_missions()
        self.tap_until(*POINTS_COLLECT, lambda img: vision.daily_missions_shown(img) and not
                       vision.collect_ready(img, vision.POINTS_COLLECT), "the mission points to be collected")
        self.tap_until(*SUPPORT_SHOP, vision.support_shop_shown, "the New Summoner Special Support shop")
        self._buy_mystical_scrolls()
        self.tap_until(1665, 67, vision.daily_missions_shown, "the shop to close")
        self.go_home()

    def _collect_missions(self):
        """Collect the top daily mission until the point reward is ready. The game can ignore a tap, so
        the reward tells when it is enough, not the number of taps."""
        for img in self.screens(SCREEN_TIMEOUT):
            if not vision.daily_missions_shown(img):
                continue
            if vision.collect_ready(img, vision.POINTS_COLLECT):
                log.info("  daily missions collected")
                return
            if vision.collect_ready(img, vision.MISSION_COLLECT):
                # The next finished mission moves up into the top row, so the same spot is tapped again.
                # Not before the row has changed: the tap would then open the unfinished mission after it.
                self.device.tap(*MISSION_COLLECT)
                self.wait_for(lambda now: vision.top_mission_changed(img, now), 2)
                self.wait_still(1)
        self.pause("The mission points did not reach their first reward. Collect daily missions until its "
                   "button says Collect, then press Enter.")

    def _open_missions(self):
        while True:
            for img in self.screens(SCREEN_TIMEOUT):
                if vision.daily_missions_shown(img):
                    return
                if vision.henge_open(img):
                    self.go_home()                # the Mission button is Summon while that is selected
                elif vision.at_home(img):
                    self.device.tap(*MISSION_BUTTON)
                    self.wait_for(vision.daily_missions_shown, 3)
                else:
                    time.sleep(0.3)
            self.pause("Could not open the Daily Mission screen. Open it, then press Enter.")

    def _buy_mystical_scrolls(self):
        """Buys only after the popup names the Mystical Scroll: every card costs the same token."""
        x = vision.find_shop_card(self.device.screenshot(), "mystical")
        for _ in range(8):
            if x and x < 1560:
                break
            self.device.swipe(1450, 480, 450, 480, 600)
            self.wait_still()                     # the cards slide on after the swipe
            x = vision.find_shop_card(self.device.screenshot(), "mystical")
        else:
            self.pause("Could not find the Mystical Scroll card in the support shop. Buy it and close "
                       "the popups, then press Enter.")
            return
        self.tap_until(x, 737, lambda img: "mystical scroll" in vision.shop_item_title(img),
                       "the Mystical Scroll popup")
        self.tap_until(960, 912, lambda img: "purchase with 1 new" in vision.shop_message(img),
                       "the purchase question")
        self.tap_until(796, 660, lambda img: "successful" in vision.shop_message(img),
                       "the purchase to go through", timeout=10, once=True)
        log.info("  bought 20 Mystical Scrolls")
        self.tap_until(960, 652, vision.support_shop_shown, "the purchase popup to close",
                       timeout=0.8, tries=10)         # OK does nothing while the popup still opens

    def open_summoners_way(self):
        """Tap Summoner's Way from the moment the tutorial lights it up, and tap through its text. The game can
        ignore the first taps, and its arrow sometimes comes seconds late, so do not wait for that.
        Ellia's text on the map looks the same, but after that one the arrow points at Summoner's Way."""
        start, taps = time.time(), 0
        for img in self.screens(SCREEN_TIMEOUT):
            if vision.way_prompt_shown(img) or vision.arrow_at(img, *SUMMONERS_WAY):
                self.device.tap(*SUMMONERS_WAY)
                taps += 1
                if not self.wait_for(vision.dialogue_shown, 0.3):
                    continue
            elif vision.checkin_shown(img):       # it can come after return_home saw the map
                self._close_checkin(img)
                time.sleep(0.25)
                continue
            elif not vision.dialogue_shown(img):
                continue
            self.dialogue()
            if taps and not vision.arrow_at(self.device.screenshot(), *SUMMONERS_WAY):
                log.info(f"  Summoner's Way open after {time.time() - start:.1f}s{on_try(taps)}")
                return
        self.pause("Could not open Summoner's Way. Open it, then press Enter.")

    def collect_mission(self):
        """Summoner's Way: collect the first mission (Clear Garen Forest - Hollows)."""
        for img in self.screens(SCREEN_TIMEOUT, poll=0.2):
            if vision.at_home(img):
                self.device.tap(*SUMMONERS_WAY)
                self.wait_for(lambda img: not vision.at_home(img), 2)
            elif vision.mission_ready(img):       # only off the map: its grass is as green as the button
                self.arrow_tap(739, 612)
                self.tap_ok(960, 850, 10)         # Get, on the Completion Reward popup
                log.info("  first mission collected")
                for img in self.screens(SCREEN_TIMEOUT):  # Ellia's text, then the map with Summon selected
                    if vision.at_home(img):
                        break
                    self.tap(*DIALOGUE)
                return
        self.pause("Could not collect the first Summoner's Way mission. Collect it, then press Enter.")

    def place_building(self):
        """OK on the building just bought, on the spot the game chose. Until that worked, any other
        tap would move the building."""
        if self.wait_for(vision.placing_building, 5):
            for _ in range(8):
                self.device.tap(*PLACE_OK)
                if self.wait_for(lambda img: not vision.placing_building(img), 0.7):
                    log.info("  building placed")
                    return
        self.pause("Could not place the building. Place it, then press Enter.")

    # --- Summonhenge -------------------------------------------------------------------------

    def open_summonhenge(self):
        """Home map -> Summonhenge list. Summon is only tapped when the Summonhenge is selected:
        otherwise that spot is the Mission button."""
        for spot in HENGE_SPOTS * 2:
            img = self.device.screenshot()
            if vision.henge_open(img):
                return
            if vision.pack_close(img):            # came up after go_home had stopped looking
                self.close_pack(img)
                continue
            # After the first mission the game has already selected it (arrow on Summon)
            selected = vision.henge_selected(img)
            if not selected:
                self.device.tap(*spot)
                selected = self.wait_for(vision.henge_selected, 1.5)
            if selected:
                self.device.tap(*SUMMON_BUTTON)
                if self.wait_for(vision.henge_open, 6):
                    log.info("  Summonhenge open")
                    return
        self.pause("Could not open the Summonhenge. Open it, then press Enter.")

    def select_scroll(self, name):
        """Find a scroll row by its icon (scrolling the list if needed) and select it."""
        up, down = (400, 800, 400), (760, 460, 900)       # swipe from y, to y, in ms
        for move in (None, up, up, down, down, down):
            if move:
                y0, y1, ms = move
                self.device.swipe(SCROLL_LIST_X, y0, SCROLL_LIST_X, y1, ms)
                self.wait_still()
            y = vision.find_scroll_row(self.device.screenshot(), name)
            if y:
                log.info(f"  {name} row at y={y}")
                self.select_row(y)
                return
        self.pause(f"Could not find the {name} scroll in the Summonhenge list. Select it, then press Enter.")

    def select_row(self, y):
        """Select the scroll row at y, and check it really is selected before any Summon.
        Not for the tutorial: there the arrow has to point at the row first."""
        for attempt in range(1, 2 + TAP_RETRIES):
            self.device.tap(SCROLL_LIST_X, y)
            end = time.time() + 2.5
            while time.time() < end:
                time.sleep(0.15)
                img = self.device.screenshot()
                if vision.new_4star_popup_shown(img):
                    self._close_4star_popup()
                    end = time.time() + 2.5
                elif vision.row_selected(img, y):
                    log.info(f"  row selected{on_try(attempt)}")
                    return
            log.warning(f"  row at y={y} not selected, try {attempt}")
        self.pause(f"Could not select the scroll row at y={y}. Select it, then press Enter.")

    def read_name(self):
        log.info(f"  summoned: {vision.read_reveal_name(self.device.screenshot())}")

    def open_4star_list(self):
        """Tap through the tips over the Summonhenge until the 4★ Summon List button is free, open it."""
        for _ in range(10):
            img = self.device.screenshot()
            if vision.four_star_button_free(img):
                self.device.tap(190, 138)
                if self.wait_for(lambda img: not vision.four_star_button_free(img), 3):
                    return
            elif vision.banner_popup_shown(img):
                self.device.tap(960, 990)         # Close
                self.wait_for(vision.four_star_button_free, 2, delay=0.2)
            else:
                # The banner is behind the tip: wait, so that a second tap does not open its popup
                self.device.tap(490, 670)         # tip box
                self.wait_for(vision.four_star_button_free, 1.5, delay=0.2)
        self.pause("Could not open the 4★ Summon List. Open it, then press Enter.")

    def close_4star_list(self):
        """After registering: tap the 'edit anytime' tip away and OK the list, until the Summonhenge is
        free. Not two plain taps: an animation once made one of them look done, and the list stayed."""
        for img in self.screens(SCREEN_TIMEOUT):
            if vision.four_star_button_free(img):
                return
            ok_shown = vision.gold_button_at(img, *LIST_OK)       # dimmed while the tip is up
            self.tap(*(LIST_OK if ok_shown else (960, 470)), wait=2, mode=Tap.SOFT)
        self.pause("Could not close the 4★ Summon List. Close it, then press Enter.")

    def check_4star_on(self):
        if self.wait_for(vision.four_star_on, 5):
            log.info("  4★ Summon List is ON")
        else:
            self.pause("The 4★ Summon List does not show ON. Turn it on, then press Enter.")

    def new_summoner_list(self):
        """Page the banners to "New Summoner 5★ Summon" and tick it; untick any other one on the way
        ("New Monster Rate UP!" must stay off)."""
        for _ in range(8):
            label, ticked = vision.banner_state(self.device.screenshot())
            if not any(word in label for word in ("new", "rate", "summon")):
                time.sleep(0.5)                   # banner still sliding, or a popup in front
                label, ticked = vision.banner_state(self.device.screenshot())
            wanted = "summoner" in label
            if wanted and ticked:
                log.info(f"  on: {label!r}")
                return
            if wanted != ticked:
                log.info(f"  {'ticking' if wanted else 'unticking'} {label!r}")
                self.device.tap(165, 806)
            else:
                log.info(f"  skipping {label!r}")
                self.device.tap(1000, 640)        # next banner
            time.sleep(0.2)
            self.wait_still()
        self.pause("Could not turn on the New Summoner 5★ Summon List. Tick it, then press Enter.")

    def mystical_summon(self, times):
        """`times` x Summon 10 with Mystical Scrolls, the New Summoner list checked before each."""
        for n in range(1, times + 1):
            log.info(f"  Summon 10, {n} of {times}")
            self.open_summonhenge()
            self.select_scroll("mystical")
            self.new_summoner_list()
            self._summon10("mystical")
            self._record_results("Mystical")
            self._close_results()

    def _close_results(self):
        """OK on the results -> the list, or the map with the Hive sign-up popup (after the first
        Summon 10) or a pack for sale (after a 5★). OK is
        where the Hive popup has its button to log in, so never tap it blindly."""
        for _ in range(1 + TAP_RETRIES):
            img = self.device.screenshot()
            if vision.hive_popup_shown(img) or not vision.gold_button_at(img, *RESULTS_OK):
                break
            self.device.tap(*RESULTS_OK)
            self.wait_for(lambda img: not vision.gold_button_at(img, *RESULTS_OK), 1.5, delay=0.1)
        self.wait_for(lambda img: vision.henge_open(img) or vision.hive_popup_shown(img)
                      or vision.pack_close(img), 3)
        if not vision.henge_open(self.device.screenshot()):
            self.go_home(PACK_WATCH)
        elif any(stars == 5 for _, _, stars in self.roll.summons[-10:]):
            self.dismiss_late_popups(PACK_WATCH)      # they can come when the list is already open again

    def _summon10(self, name):
        """Summon 10 from the selected scroll, checked: the "Summon Mileage" tip can show seconds
        after the row is selected and then eats the tap. After the tap the scroll list must be
        gone; while it is still there nothing was spent, so tapping again is safe."""
        for attempt in range(1, 6):
            img = self.device.screenshot()
            if vision.new_4star_popup_shown(img):
                self._close_4star_popup()
            elif vision.mileage_tip_shown(img):
                self._close_mileage_tip()
            elif vision.pack_close(img):          # came up late, after a 5★
                self.close_pack(img)
                self.open_summonhenge()           # closes the ones after it; it can end on the map
                self.select_scroll(name)
            self.device.tap(738, 940, retry=False)    # Summon 10
            if self._summon_started(name):
                log.info(f"  summoning{on_try(attempt)}")
                return
            log.warning(f"  still on the Summonhenge after Summon 10 (tip or missed tap), try {attempt}")
            if self.recover_connection():
                self.pause("A connection popup came up at Summon 10. Get back to the Summonhenge "
                           "with the scroll selected, then press Enter to try again.")
        self.pause("Summon 10 did not start. Start it, then press Enter.")

    def _summon_started(self, name):
        """The scroll list is gone and stays gone. Behind a popup that opens it is hidden as well."""
        gone_since = None
        for img in self.screens(6):
            if vision.new_4star_popup_shown(img) or vision.pack_close(img):
                return False
            if vision.find_scroll_row(img, name) is not None or vision.mileage_tip_shown(img):
                gone_since = None
            else:
                gone_since = gone_since or time.time()
                if time.time() - gone_since > 0.5:
                    return True
        return False

    def _close_4star_popup(self):
        log.info("  closing the 'new 4★ Monster has been added' popup")
        self.tap_until(1482, 108, lambda img: not vision.new_4star_popup_shown(img), "the 4★ popup to close",
                       timeout=1, tries=6)
        self.wait_still(1)

    def _close_mileage_tip(self):
        for attempt in range(1, 2 + TAP_RETRIES):
            self.device.tap(490, 670)
            if self.wait_for(lambda img: not vision.mileage_tip_shown(img), 2.5):
                log.info(f"  tip closed{on_try(attempt)}")
                self.wait_still(1)
                return
        self.pause("The Summon Mileage tip did not close. Close it, then press Enter.")

    def _record_results(self, source):
        """Read the result screen of a Summon 10 into the current roll."""
        def cards_showing(img):                   # up once OK shows and most of the 10 names read
            if not vision.gold_button_at(img, *RESULTS_OK):
                self.device.press_key(KEYCODE_F)  # skip the animation, then the cards turning over
                return False
            return monsters.unread_count(monsters.read_results(img, self.catalog)) <= 2

        if not self.wait_for(cards_showing, SCREEN_TIMEOUT, poll=0.15):
            self.pause("The Summon 10 results did not show. Get them on screen, then press Enter.")
        # The last cards can still be flipping: done when all 10 read, and read the same twice.
        previous = None
        for img in self.screens(4, poll=0.4):
            results = monsters.read_results(img, self.catalog)
            if results == previous and not monsters.unread_count(results):
                break
            previous = results
        log.info(f"  {source}: {monsters.notable(results)}")
        unread = monsters.unread_count(results)
        if unread:
            log.warning(f"  {unread} card(s) could not be read")
        self.roll.add(results)
        # Marked right here: from now on this account must not be reset, whatever happens next.
        if self.roll.has_goal():
            self.state.mark_won(f"{self.player or '?'}: {monsters.monster_list(self.roll.goals())}")
