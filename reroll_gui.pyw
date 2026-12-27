"""The reroll bot in a window: start and stop it on every running emulator, answer its pauses,
choose the monsters.

The bot itself is reroll_bot.py. It runs as a separate hidden program for each emulator; this
window reads its output to show the progress, and answers its pauses through its input. Stop ends
that program. The packaged .exe is both: with --bot as its first argument it is the bot.
How it looks (colours, styles, own widgets) is in gui_theme.py.
"""
import ctypes
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import reroll_bot
from gui_theme import (AMBER, CARD, ELEMENT_COLORS, FAINT, GOLD, GRAY, GREEN, MONO, RED, TEXT, Pages, Strip, Theme,
                       Track)
from game import PAUSE_PROMPT
from monsters import SUMMONER_LIST, Goal, State, name_key
from mumu import running_emulators
from paths import DATA, FROZEN, RESOURCES
from script import SCRIPT

if FROZEN:
    BOT_COMMAND = [sys.executable, "--bot"]
else:
    # python.exe, not the pythonw.exe this window runs in: the bot needs working input and output
    PYTHON = os.path.join(os.path.dirname(sys.executable), "python.exe")
    BOT_COMMAND = [PYTHON, "-u", "-X", "utf8", os.path.join(RESOURCES, "reroll_bot.py")]

STEPS = [(section, str(step)) for section, steps in SCRIPT.items() for step in steps]
SECTIONS = list(SCRIPT)
MAX_LOG_LINES = 5000
TILE_COLUMNS = 4                   # emulators next to each other
START_GAP = 10                     # seconds between two emulators of Start all: loading the game is heavy
WATCH_SECONDS = 3                  # between two looks at which emulators are running
ANY_SIZE = "any 16:9 size"
SIZES = [ANY_SIZE, "1280x720", "1600x900", "1920x1080", "2560x1440"]


def section_label(name):
    return name.replace("_", " ").capitalize()


def clock(seconds):
    hours, rest = divmod(max(0, int(seconds)), 3600)
    return f"{hours}:{rest // 60:02d}:{rest % 60:02d}" if hours else f"{rest // 60}:{rest % 60:02d}"


class BotProcess:
    """reroll_bot.py as a hidden program. Its output lines arrive in `lines`; None means it ended."""

    def __init__(self, args):
        self.lines = queue.Queue()
        self.process = subprocess.Popen(
            BOT_COMMAND + args, cwd=DATA, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, encoding="utf-8", errors="replace", bufsize=1,
            creationflags=subprocess.CREATE_NO_WINDOW)
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        for line in self.process.stdout:
            # The question of a pause has no line end, so it sits in front of the next line.
            self.lines.put(line.rstrip("\n").replace(PAUSE_PROMPT, ""))
        self.process.wait()
        self.lines.put(None)

    def answer(self, text):
        try:
            self.process.stdin.write(text + "\n")
            self.process.stdin.flush()
        except OSError:
            pass                                  # it just ended; the None in `lines` follows

    def stop(self):
        self.process.terminate()


class Emulator:
    """One emulator, the bot that runs on it, and what the Run page shows about them."""

    def __init__(self, name, address):
        self.name, self.address = name, address
        self.state = State(address)
        self.online = True                        # False once MuMu says it is not running any more
        self.bot = None                           # BotProcess while the bot runs
        self.waiting = None                       # Tk timer while it waits for its turn to start
        self.stopping = False
        self.start_at = 0                         # index in SECTIONS
        self.section = None                       # section the bot is in
        self.step = None                          # number of its step
        self.started = 0.0
        self.last_line = ""
        self.question = None                      # text of the pause that waits for an answer
        self.running_text = "Running"             # the status while there is no pause
        self.status, self.color = "Not running", ""
        self.detail = "Choose where to start, then press Start."
        self.tile = self.log = None               # its widgets, made by App.add_emulator

    def busy(self):
        return self.bot or self.waiting


class App:
    def __init__(self, root):
        self.root = root
        self.emulators = {}                       # address -> Emulator
        self.current = None                       # the Emulator that the Run page shows
        self.found = queue.Queue()                # what watch_emulators finds
        self.settings = reroll_bot.load_settings()

        root.title("Summoners War reroll")
        root.protocol("WM_DELETE_WINDOW", self.close)
        self.theme = Theme(root)
        self.px = self.theme.px
        self.dots = {color: self.theme.dot(color) for color in (FAINT, GOLD, AMBER, GREEN, RED)}
        self.tabs = Pages(root, self.theme, "SW Reroll")
        self.tabs.pack(fill="both", expand=True)
        self.run_tab, self.goal_tab, self.settings_tab = (
            self.tabs.add(title, title.lower()) for title in ("Run", "Monsters", "Settings"))
        self.build_run()
        self.build_goal()
        self.build_settings()
        self.show_goal_summary()
        self.show_current()
        self.tabs.select(self.run_tab)
        threading.Thread(target=self.watch_emulators, daemon=True).start()
        self.tick()

    def card(self, tab, row, style="Card.TFrame", **grid):
        """A panel on a page."""
        frame = ttk.Frame(tab, style=style, padding=(self.px(16), self.px(14)))
        frame.grid(row=row, **{"column": 0, "sticky": "nsew", "pady": (0, self.px(12)), **grid})
        return frame

    def page_title(self, tab, title, text):
        head = ttk.Frame(tab, style="Page.TFrame")
        head.grid(row=0, column=0, sticky="ew", pady=(0, self.px(16)))
        ttk.Label(head, text=title, style="Title.TLabel").pack(anchor="w")
        ttk.Label(head, text=text, style="Page.TLabel").pack(anchor="w")

    # --- Run tab -----------------------------------------------------------------------------

    def build_run(self):
        tab, px = self.run_tab, self.px
        tab.columnconfigure(0, weight=1)
        tab.rowconfigure(5, weight=1)

        card = self.card(tab, 0)
        card.columnconfigure(0, weight=1)
        ttk.Label(card, text="Emulators", style="Head.TLabel").grid(row=0, column=0, sticky="w")
        self.start_all_button = ttk.Button(card, text="Start all", style="Accent.TButton",
                                           command=lambda: self.start(list(self.emulators.values()), everyone=True))
        self.stop_all_button = ttk.Button(card, text="Stop all", style="Danger.TButton",
                                          command=lambda: self.stop(list(self.emulators.values())))
        self.start_all_button.grid(row=0, column=1, padx=px(8))
        self.stop_all_button.grid(row=0, column=2)
        self.tiles = ttk.Frame(card)
        self.tiles.grid(row=1, column=0, columnspan=3, sticky="ew", pady=(px(10), 0))
        for column in range(TILE_COLUMNS):
            self.tiles.columnconfigure(column, weight=1, uniform="tile")
        self.no_tiles = ttk.Label(self.tiles, text="Looking for running emulators...", style="Gray.TLabel")
        self.no_tiles.grid(row=0, column=0, columnspan=TILE_COLUMNS, sticky="w")
        self.shown = tk.StringVar()               # address of self.current, for the tiles

        # From here down: the emulator chosen above
        head = ttk.Frame(tab, style="Page.TFrame")
        head.grid(row=1, column=0, sticky="ew", pady=(px(4), px(14)))
        head.columnconfigure(0, weight=1)
        self.status = ttk.Label(head, text="", style="Title.TLabel")
        self.status.grid(row=0, column=0, sticky="w")
        self.detail = ttk.Label(head, style="Page.TLabel")
        self.detail.grid(row=1, column=0, sticky="ew")
        self.detail.bind("<Configure>", lambda event: self.detail.configure(wraplength=event.width))
        self.start_button = ttk.Button(head, text="Start", style="Page.Accent.TButton",
                                       command=lambda: self.start([self.current]))
        self.stop_button = ttk.Button(head, text="Stop", style="Page.Danger.TButton",
                                      command=lambda: self.stop([self.current]))
        self.start_button.grid(row=0, column=1, rowspan=2, padx=(px(16), px(8)))
        self.stop_button.grid(row=0, column=2, rowspan=2)

        card = self.card(tab, 2)
        card.columnconfigure(0, weight=1)
        self.section_label = ttk.Label(card, style="Head.TLabel")
        self.section_label.grid(row=0, column=0, sticky="w")
        self.step_label = ttk.Label(card, style="Gray.TLabel")
        self.step_label.grid(row=0, column=1, sticky="e", padx=px(16))
        ttk.Label(card, text="Start at", style="Gray.TLabel").grid(row=0, column=2, padx=(0, px(10)))
        self.start_at = ttk.Combobox(card, state="readonly", width=16,
                                     values=[section_label(name) for name in SECTIONS])
        self.start_at.grid(row=0, column=3)
        self.start_at.bind("<<ComboboxSelected>>", self.choose_start)
        self.progress = Track(card, self.theme, [len(steps) for steps in SCRIPT.values()])
        self.progress.grid(row=1, column=0, columnspan=4, sticky="ew", pady=(px(10), 0))

        card = self.card(tab, 3)
        card.columnconfigure(0, weight=1)
        self.goal_label = ttk.Label(card, style="Head.TLabel")
        self.goal_label.grid(row=0, column=0, sticky="w", pady=(0, px(8)))
        self.goal_strip = Strip(card, self.theme)
        self.goal_strip.grid(row=1, column=0, sticky="ew")

        # Shown only while the bot waits for an answer
        self.pause_box = self.card(tab, 4, "Alert.TFrame")
        self.pause_title = ttk.Label(self.pause_box, style="Alert.TLabel")
        self.pause_title.pack(anchor="w")
        self.pause_text = ttk.Label(self.pause_box, justify="left")
        self.pause_text.pack(fill="x", pady=(px(4), px(10)))
        self.pause_text.bind("<Configure>", lambda event: self.pause_text.configure(wraplength=event.width))
        buttons = ttk.Frame(self.pause_box)
        buttons.pack(fill="x")
        ttk.Button(buttons, text="Continue", style="Accent.TButton",
                   command=lambda: self.answer_pause(self.current, "")).pack(side="left")
        ttk.Label(buttons, text="or go on at", style="Gray.TLabel").pack(side="left", padx=px(12))
        ttk.Button(buttons, text="Jump", command=self.jump).pack(side="right", padx=(px(8), 0))
        self.jump_to = ttk.Combobox(buttons, state="readonly", values=[
            f"{number}  {section_label(section)}: {step}" for number, (section, step) in enumerate(STEPS)])
        self.jump_to.pack(side="left", fill="x", expand=True)
        self.pause_box.grid_remove()

        self.log_card = self.card(tab, 5, pady=0)
        self.log_card.columnconfigure(0, weight=1)
        self.log_card.rowconfigure(1, weight=1)
        ttk.Label(self.log_card, text="Log", style="Head.TLabel").grid(row=0, column=0, sticky="w", pady=(0, px(6)))
        self.log_bar = ttk.Scrollbar(self.log_card)
        self.log_bar.grid(row=1, column=1, sticky="ns")

    def make_log(self):
        """The log of one emulator; show_current puts the right one on the page."""
        px = self.px
        log = tk.Text(self.log_card, height=5, width=60, font=(MONO, 10), wrap="word", bg=CARD, fg=GRAY,
                      relief="flat", borderwidth=0, highlightthickness=0, padx=0, spacing1=px(2),
                      selectbackground=GOLD, selectforeground=CARD, insertbackground=TEXT)
        log.tag_configure("time", foreground=FAINT)
        log.tag_configure("heading", foreground=TEXT, font=(MONO, 10, "bold"))
        log.tag_configure("pause", foreground=AMBER, font=(MONO, 10, "bold"))
        log.tag_configure("good", foreground=GREEN, font=(MONO, 10, "bold"))
        log.tag_raise("sel")
        log.insert("end", "What the bot does appears here.")
        log.configure(state="disabled")
        return log

    # --- The emulators -----------------------------------------------------------------------

    def watch_emulators(self):
        """In its own thread: ask MuMu every few seconds which emulators are running."""
        while True:
            self.found.put(running_emulators(self.settings["adb_path"]))
            time.sleep(WATCH_SECONDS)

    def update_emulators(self, found):
        """found: the answer of running_emulators."""
        if found is None:                         # MuMu cannot be asked: use the address in the settings
            if self.emulators:
                return
            found = [("Emulator", self.settings["device"])]
        names = {address: name for name, address in found}
        changed = False
        for address, name in names.items():
            if address not in self.emulators:
                self.add_emulator(name, address)
                changed = True
        for address, emulator in list(self.emulators.items()):
            online = address in names
            if not online and not emulator.started and not emulator.waiting:         # never used here: nothing to keep showing
                emulator.tile.destroy()
                emulator.log.destroy()
                del self.emulators[address]
                changed = True
            elif online != emulator.online or online and emulator.name != names[address]:
                emulator.online, emulator.name = online, names.get(address, emulator.name)
                self.refresh(emulator)
        if changed:
            self.place_tiles()
        if not self.emulators:
            self.no_tiles["text"] = "No emulator is running. Start one in MuMu; it appears here by itself."

    def add_emulator(self, name, address):
        emulator = self.emulators[address] = Emulator(name, address)
        emulator.log = self.make_log()
        emulator.tile = ttk.Radiobutton(self.tiles, value=address, variable=self.shown, compound="left",
                                        style="Emulator.TRadiobutton", command=lambda: self.select(emulator))
        try:
            won = emulator.state.won_account()
        except RuntimeError as e:
            emulator.status, emulator.color, emulator.detail = "Check this emulator", RED, str(e)
        else:
            if won:
                emulator.status, emulator.color, emulator.detail = "Goal reached!", GREEN, won
        self.refresh(emulator)

    def place_tiles(self):
        """Put the tiles in order, and keep one of them chosen."""
        order = sorted(self.emulators.values(), key=lambda e: (len(e.address), e.address))
        self.emulators = {emulator.address: emulator for emulator in order}
        gap = self.px(4)
        for i, emulator in enumerate(order):
            emulator.tile.grid(row=i // TILE_COLUMNS, column=i % TILE_COLUMNS, sticky="nsew", padx=gap, pady=gap)
        if order:
            self.no_tiles.grid_remove()
        else:
            self.no_tiles.grid()
        if self.current not in order:
            self.select(order[0] if order else None)

    def select(self, emulator):
        self.current = emulator
        self.shown.set(emulator.address if emulator else "")
        self.jump_to.set("")
        self.show_current()

    # --- Showing them ------------------------------------------------------------------------

    def refresh(self, emulator):
        """Show what changed about an emulator: on its tile, and on the page if it is the chosen one."""
        text = emulator.status
        if emulator.bot and not emulator.question and emulator.section:
            text += f" · {section_label(emulator.section)}"
        elif not emulator.bot and not emulator.online:
            text = "Emulator closed"
        emulator.tile.configure(text=f"{emulator.name}\n{text}",
                                image=self.dots[emulator.color or (GOLD if emulator.bot else FAINT)])
        if emulator is self.current:
            self.show_current()
        else:
            self.show_buttons()

    def show_buttons(self):
        def show(button, on):
            button["state"] = "normal" if on else "disabled"
        emulator, everyone = self.current, self.emulators.values()
        show(self.start_button, emulator and emulator.online and not emulator.busy())
        show(self.stop_button, emulator and emulator.busy())
        show(self.start_all_button, any(e.online and not e.busy() for e in everyone))
        show(self.stop_all_button, any(e.busy() for e in everyone))

    def show_current(self):
        """Everything on the Run page that is about the chosen emulator."""
        emulator = self.current
        self.show_buttons()
        for log in self.log_card.grid_slaves(row=1, column=0):
            if not emulator or log is not emulator.log:
                log.grid_remove()
        if not emulator:
            self.status.configure(text="No emulator", foreground="")
            self.detail["text"] = ""
            self.start_at["state"] = "disabled"
            self.pause_box.grid_remove()
            return
        if not emulator.log.winfo_ismapped():
            emulator.log.grid(row=1, column=0, sticky="nsew")
            emulator.log["yscrollcommand"] = self.log_bar.set
            self.log_bar["command"] = emulator.log.yview
            self.root.update_idletasks()          # it needs its size before it can scroll
            emulator.log.see("end")
        self.status.configure(text=emulator.status, foreground=emulator.color)
        self.show_detail()
        self.start_at["state"] = "disabled" if emulator.busy() else "readonly"
        self.start_at.current(emulator.start_at)
        if emulator.step is None:
            self.section_label["text"] = "Starting" if emulator.bot else "Progress"
            self.step_label["text"] = "" if emulator.bot else f"{len(STEPS)} steps in a roll"
        else:
            self.section_label["text"] = section_label(STEPS[emulator.step][0])
            self.step_label["text"] = f"Step {emulator.step + 1} of {len(STEPS)}"
        self.progress.set(emulator.step or 0)
        if emulator.question:
            self.pause_title["text"] = f"The bot on {emulator.name} needs you"
            self.pause_text["text"] = emulator.question
            self.pause_box.grid()
        else:
            self.pause_box.grid_remove()

    def show_detail(self):
        emulator = self.current
        text = f"running for {clock(time.time() - emulator.started)}" if emulator.bot else emulator.detail
        self.detail["text"] = f"{emulator.name}: {text}" if text else emulator.name

    def set_status(self, emulator, text, color=""):
        emulator.status, emulator.color = text, color
        self.refresh(emulator)

    # --- Starting, stopping and answering ----------------------------------------------------

    def choose_start(self, event):
        self.start_at.selection_clear()
        if self.current:
            self.current.start_at = self.start_at.current()

    def start(self, emulators, everyone=False):
        """Start the bot on these emulators, as far as it does not run there yet. An account that
        reached the goal is only reset when its emulator is started by itself, never by Start all."""
        emulators = [e for e in emulators if e and e.online and not e.busy()]
        if not emulators or not self.save_goal(quiet=True) or not self.save_settings(quiet=True):
            return
        resets = [e for e in emulators if SECTIONS[e.start_at] == "reset"]
        try:
            won = {e: text for e in resets if (text := e.state.won_account())}
        except RuntimeError as e:
            messagebox.showerror("Cannot start", str(e))
            return
        if won and not everyone:
            question = (f"This account reached your goal:\n\n{won[emulators[0]]}\n\nResetting deletes it for good. "
                        "Reset it anyway?")
            if not messagebox.askyesno("Reset this account?", question, default="no", icon="warning"):
                return
        else:
            kept = "".join(f"\n{e.name}: {text}" for e, text in won.items())
            if kept:
                kept = f"\n\nNot started, because the account there reached your goal:{kept}"
            emulators = [e for e in emulators if e not in won]
            clearing = ", ".join(e.name for e in resets if e not in won)
            if clearing:
                question = (f"This clears the game's data in: {clearing}. A guest account that is loaded there now "
                            f"is gone for good. Start?{kept}")
                if not messagebox.askyesno("Reset the accounts?", question, icon="warning"):
                    return
            elif kept:
                messagebox.showinfo("Start", kept.strip())
        emulators = [e for e in emulators if not e.busy()]       # still: a question was open in the meantime
        for turn, emulator in enumerate(emulators):
            extra = ["--discard-won"] if emulator in won else []
            if turn:
                emulator.waiting = self.root.after(turn * START_GAP * 1000, self.start_bot, emulator, extra)
                emulator.detail = f"starts {turn * START_GAP} seconds after the first one"
                self.set_status(emulator, "Waiting to start")
            else:
                self.start_bot(emulator, extra)

    def start_bot(self, emulator, extra):
        emulator.waiting = None
        try:
            emulator.bot = BotProcess(["--device", emulator.address, "--start", SECTIONS[emulator.start_at], *extra])
        except OSError as e:
            self.set_status(emulator, "Not running")
            messagebox.showerror("Cannot start", str(e))
            return
        emulator.stopping, emulator.section, emulator.step, emulator.last_line = False, None, None, ""
        emulator.started = time.time()
        emulator.log.configure(state="normal")
        emulator.log.delete("1.0", "end")
        emulator.log.configure(state="disabled")
        emulator.running_text = "Running"
        self.set_status(emulator, "Running")

    @staticmethod
    def confirm_stop(emulators):
        """Between a summon and reading its results, a won monster is not marked yet."""
        summoning = ", ".join(e.name for e in emulators if e.bot and e.section == "mystical")
        return not summoning or messagebox.askyesno(
            "Stop now?", f"The bot is summoning on: {summoning}. If you stop now, it may not notice a monster you "
            "want, and the next start would reset the account. Stop anyway?", default="no", icon="warning")

    def stop(self, emulators):
        emulators = [e for e in emulators if e and e.busy()]
        if self.confirm_stop(emulators):
            for emulator in emulators:
                if emulator.waiting:
                    self.root.after_cancel(emulator.waiting)
                    emulator.waiting, emulator.detail = None, ""
                    self.set_status(emulator, "Stopped")
                if emulator.bot:                  # it can end while the question is open
                    emulator.stopping = True
                    emulator.bot.stop()

    def show_pause(self, emulator, message):
        """The tile turns amber. The page does not switch to it: a click meant for the emulator that
        is shown now would then land on this one."""
        emulator.question = re.sub(r"\b([Pp])ress Enter\b", r"\1ress Continue", message)
        self.set_status(emulator, "Paused: needs you", AMBER)
        self.tabs.select(self.run_tab)
        self.root.deiconify()
        self.root.lift()

    def answer_pause(self, emulator, text):
        if not emulator or not emulator.question:
            return
        if emulator.bot:
            emulator.bot.answer(text)
        emulator.question = None
        self.jump_to.set("")
        self.set_status(emulator, emulator.running_text)

    def jump(self):
        emulator, number = self.current, self.jump_to.current()
        if number < 0:
            messagebox.showinfo("Jump", "Choose a step from the list first.")
        elif STEPS[number][0] != "reset" or messagebox.askyesno(
                "Reset this account?", "This step is part of the reset, which deletes the current account. "
                "Jump there?", default="no", icon="warning"):
            self.answer_pause(emulator, str(number))

    # --- Following the bots ------------------------------------------------------------------

    def tick(self):
        """Every 0.1 s: handle new output of the bots, and update the clock."""
        try:
            while True:
                self.update_emulators(self.found.get_nowait())
        except queue.Empty:
            pass
        for emulator in list(self.emulators.values()):
            try:
                while emulator.bot:
                    line = emulator.bot.lines.get_nowait()
                    if line is None:
                        self.ended(emulator)
                    else:
                        self.handle_line(emulator, line)
            except queue.Empty:
                pass
        if self.current and self.current.bot:
            self.show_detail()
        self.root.after(100, self.tick)

    def handle_line(self, emulator, line):
        text = re.sub(r"^\d\d:\d\d:\d\d ", "", line)
        tag = ""
        if match := re.match(r"===== Roll (\d+)$", text):
            tag = "heading"
            emulator.running_text = f"Roll {match[1]}"
            self.set_status(emulator, emulator.running_text)
        elif re.match(r"===== Roll \d+ finished", text):
            tag = "heading"
        elif match := re.match(r"== section (\w+) ", text):
            tag, emulator.section = "heading", match[1]
            self.refresh(emulator)
        elif match := re.match(r"\[(\d+)\] ", text):
            emulator.step = int(match[1])
            self.refresh(emulator)
        elif text.startswith("*** "):
            tag = "pause"
            self.show_pause(emulator, text[4:])
        elif text.startswith("Stuck: "):
            tag = "pause"
        elif text.startswith("Got ") or "5★" in text and text.startswith("  Mystical"):
            tag = "good"
        if text.strip():
            emulator.last_line = text.strip()
        self.write_log(emulator.log, line, tag)
        if tag == "pause":
            self.root.update_idletasks()          # the question takes space from the log: scroll after that
            emulator.log.see("end")

    @staticmethod
    def write_log(log, line, tag=""):
        at_end = log.yview()[1] >= 0.999          # do not scroll away from what the user reads
        log.configure(state="normal")
        time_end = 9 if re.match(r"\d\d:\d\d:\d\d ", line) else 0
        log.insert("end", line[:time_end], "time", line[time_end:] + "\n", tag)
        extra = int(log.index("end-1c").split(".")[0]) - MAX_LOG_LINES
        if extra > 0:
            log.delete("1.0", f"{extra + 1}.0")
        log.configure(state="disabled")
        if at_end:
            log.see("end")

    def ended(self, emulator):
        code = emulator.bot.process.returncode
        emulator.bot, emulator.section, emulator.question = None, None, None
        status, color, emulator.detail = "Stopped", "", emulator.last_line
        if emulator.stopping:
            emulator.detail = ""
            self.write_log(emulator.log, "Stopped by you.")
        elif emulator.last_line.startswith("Got "):
            status, color = "Goal reached!", GREEN
        elif code:
            status, color = "Stopped by an error", RED
            emulator.detail = emulator.last_line.removeprefix("Stopped by an error: ")
        self.set_status(emulator, status, color)

    # --- Monsters tab ------------------------------------------------------------------------

    def build_goal(self):
        tab, px = self.goal_tab, self.px
        tab.columnconfigure(0, weight=1)
        self.page_title(tab, "Monsters", "The New Summoner 5★ list: every 5★ the bot can summon. "
                                         "Click the ones you want.")

        card = self.card(tab, 1)
        self.chosen = {}                          # (element, name) -> BooleanVar
        for row, (element, names) in enumerate(SUMMONER_LIST.items()):
            wanted = {name_key(name) for name in self.settings["desired_monsters"].get(element, [])}
            ttk.Label(card, text=element.capitalize(), style="Head.TLabel", foreground=ELEMENT_COLORS[element]).grid(
                row=row, column=0, sticky="w", padx=(0, px(12)))
            for column, name in enumerate(names, 1):
                variable = self.chosen[element, name] = tk.BooleanVar(value=name_key(name) in wanted)
                on, off = (self.theme.portraits.get(element, name, 92, look) for look in ("on", "off"))
                ttk.Checkbutton(card, text=name, variable=variable, image=(off, "selected", on), compound="top",
                                style="Tile.TCheckbutton", command=self.save_goal).grid(
                    row=row, column=column, sticky="nsew", padx=px(2), pady=px(2))
                card.columnconfigure(column, weight=1, uniform="tile")

        bottom = self.card(tab, 2, pady=0)
        self.count = tk.StringVar(value=self.settings["desired_count"])
        line = ttk.Frame(bottom)
        line.pack(anchor="w")
        for widget in (ttk.Label(line, text="Stop when one account has at least"),
                       ttk.Spinbox(line, from_=1, to=len(self.chosen), width=4, textvariable=self.count),
                       ttk.Label(line, text="of the chosen monsters")):
            widget.pack(side="left", padx=(0, px(8)))
        self.goal_message = ttk.Label(bottom, text="Every change is saved at once.", style="Gray.TLabel")
        self.goal_message.pack(anchor="w", pady=(px(6), 0))
        self.count.trace_add("write", lambda *args: self.save_goal())

    def save_goal(self, quiet=False):
        """Check and save the monsters; True if they are fine. Every click does this, and shows what is
        wrong next to the number. Start does it too (quiet), and shows that in a message."""
        desired = {element: [name for name in names if self.chosen[element, name].get()]
                   for element, names in SUMMONER_LIST.items()}
        total = sum(map(len, desired.values()))
        try:
            if not total:
                raise ValueError("Choose at least one monster")
            count = self.whole_number(self.count.get(), "The number")
            if count > total:
                raise ValueError(f"Choose {count} monsters or more, or lower the number")
            Goal(desired, count)
        except ValueError as e:
            self.goal_message.configure(text=f"Not saved: {e}", foreground=AMBER)
            if quiet:
                self.tabs.select(self.goal_tab)
                messagebox.showerror("Check the monsters", str(e))
            return False
        return self.store({"desired_monsters": desired, "desired_count": count}, self.goal_message, quiet)

    def show_goal_summary(self):
        self.goal_label["text"] = f"Goal: at least {self.settings['desired_count']} of these"
        self.goal_strip.show([monster for monster, variable in self.chosen.items() if variable.get()],
                             "No monsters chosen yet.")

    # --- Settings tab ------------------------------------------------------------------------

    def build_settings(self):
        tab, px = self.settings_tab, self.px
        tab.columnconfigure(0, weight=1)
        self.page_title(tab, "Settings", "The screen of the emulators, and the programs the bot uses.")
        card = self.card(tab, 1)
        card.columnconfigure(1, weight=1)
        size = self.settings["resolution"]
        self.fields = {
            "resolution": tk.StringVar(value=f"{size[0]}x{size[1]}" if size else ANY_SIZE),
            "adb_path": tk.StringVar(value=self.settings["adb_path"]),
            "tesseract_path": tk.StringVar(value=self.settings["tesseract_path"]),
        }
        labels = {"resolution": "Emulator screen", "adb_path": "adb.exe",
                  "tesseract_path": "tesseract.exe"}
        for row, (key, variable) in enumerate(self.fields.items()):
            ttk.Label(card, text=labels[key], style="Gray.TLabel").grid(
                row=row, column=0, sticky="w", pady=px(6), padx=(0, px(20)))
            if key == "resolution":
                ttk.Combobox(card, textvariable=variable, values=SIZES, width=16).grid(
                    row=row, column=1, sticky="w", pady=px(5))
            else:
                ttk.Entry(card, textvariable=variable).grid(row=row, column=1, sticky="ew", pady=px(5))
            if key.endswith("_path"):
                ttk.Button(card, text="Browse...", command=lambda v=variable: self.browse(v)).grid(
                    row=row, column=2, padx=(px(8), 0))
        ttk.Label(card, text="When stuck", style="Gray.TLabel").grid(
            row=len(self.fields), column=0, sticky="w", pady=px(6), padx=(0, px(20)))
        self.restart = tk.BooleanVar(value=self.settings["restart_when_stuck"])
        ttk.Checkbutton(card, text="Start a new roll by itself. This deletes the account it was stuck on.",
                        variable=self.restart, style="Switch.TCheckbutton", command=self.save_restart).grid(
            row=len(self.fields), column=1, columnspan=2, sticky="w", pady=px(5))
        bottom = ttk.Frame(card)
        bottom.grid(row=len(self.fields) + 1, column=0, columnspan=3, sticky="e", pady=(px(14), 0))
        self.settings_message = ttk.Label(bottom)
        self.settings_message.pack(side="left", padx=px(12))
        ttk.Button(bottom, text="Save", style="Accent.TButton", command=self.save_settings).pack(side="left")

    @staticmethod
    def browse(variable):
        path = filedialog.askopenfilename(filetypes=[("Programs", "*.exe")],
                                          initialdir=os.path.dirname(variable.get()))
        if path:
            variable.set(os.path.normpath(path))

    @staticmethod
    def whole_number(text, what):
        if not text.strip().isdecimal() or int(text) < 1:
            raise ValueError(f"{what} must be a whole number of 1 or more.")
        return int(text)

    def save_restart(self):
        self.store({"restart_when_stuck": self.restart.get()}, self.settings_message, quiet=False)

    def save_settings(self, quiet=False):
        """Check and save the settings; True if they are fine. Start does this too (quiet)."""
        values = {key: variable.get().strip() for key, variable in self.fields.items()}
        try:
            for key in ("adb_path", "tesseract_path"):
                if not os.path.isfile(values[key]):
                    raise ValueError(f"This file does not exist:\n{values[key]}")
            if values["resolution"] == ANY_SIZE:
                values["resolution"] = None
            else:
                match = re.fullmatch(r"(\d+) ?x ?(\d+)", values["resolution"])
                size = [int(match[1]), int(match[2])] if match else None
                if not size or not size[0] or size[0] * 9 != size[1] * 16:
                    raise ValueError("The emulator screen must be 16:9 landscape, for example 1920x1080.")
                values["resolution"] = size
        except ValueError as e:
            self.tabs.select(self.settings_tab)
            messagebox.showerror("Check the settings", str(e))
            return False
        return self.store(values, self.settings_message, quiet)

    # --- Saving and closing ------------------------------------------------------------------

    def store(self, changes, message, quiet):
        settings = {**self.settings, **changes}
        if settings != self.settings:
            temp = reroll_bot.SETTINGS_FILE + ".tmp"
            try:
                with open(temp, "w", encoding="utf-8") as f:
                    json.dump(settings, f, indent=2, ensure_ascii=False)
                os.replace(temp, reroll_bot.SETTINGS_FILE)
            except OSError as e:
                messagebox.showerror("Could not save", str(e))
                return False
            self.settings = settings
            self.show_goal_summary()
        text = "" if quiet else "Saved, for the next start" if any(e.bot for e in self.emulators.values()) else "Saved"
        message.configure(text=text, foreground=GREEN)
        return True

    def close(self):
        running = [e for e in self.emulators.values() if e.bot]
        if running:
            if any(e.section == "mystical" for e in running):
                sure = self.confirm_stop(running)
            else:
                sure = messagebox.askyesno("Close?", f"The bot is running on {len(running)} emulator(s). Closing "
                                                     "this window stops it. Close?")
            if not sure:
                return
            for emulator in running:
                if emulator.bot:
                    emulator.bot.stop()
        self.root.destroy()


def finish_window(root):
    """The size of the window, and its dark title bar."""
    scale = root.winfo_fpixels("1i") / 96
    room = root.winfo_screenwidth() - 40, root.winfo_screenheight() - 120
    width, height, least_width, least_height = (
        min(round(size * scale), room[i % 2]) for i, size in enumerate((1110, 780, 940, 640)))
    root.geometry(f"{width}x{height}")
    root.minsize(least_width, least_height)
    Theme.dark_title_bar(root)


def run_bot():
    """The .exe as the bot of one emulator. Its messages go to the window that started it."""
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        if stream is None:
            sys.exit(2)                                  # started by hand: there is nothing to talk to
        stream.reconfigure(encoding="utf-8", errors="replace")
    sys.stdout.reconfigure(line_buffering=True)
    try:
        reroll_bot.main()
    except SystemExit as e:
        if isinstance(e.code, str):                      # a message, not an exit code
            print(e.code)
            sys.exit(1)
        raise


def main():
    if sys.argv[1:2] == ["--bot"]:
        del sys.argv[1]
        run_bot()
        return
    ctypes.windll.shcore.SetProcessDpiAwareness(1)       # sharp text on a scaled screen
    root = tk.Tk()
    root.withdraw()                                      # until it is complete
    try:
        App(root)
    except ValueError as e:                              # settings.json is damaged
        messagebox.showerror("Cannot open", str(e))
        return
    finish_window(root)
    root.deiconify()
    root.mainloop()


if __name__ == "__main__":
    main()
