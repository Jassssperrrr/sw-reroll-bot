"""How the window looks: colours, ttk styles, and the few widgets ttk does not have.

Nothing here knows about the bot. The rounded shapes are small SVG images that ttk stretches (Tk 9
reads SVG), drawn at the scale of the screen. Change the look by changing the colours below.
"""
import ctypes
import tkinter as tk
from tkinter import ttk

import cv2
import numpy as np

from monsters import image_file

BG, SIDE, CARD = "#12151e", "#0c0e15", "#1a1e2a"      # page, sidebar, the panels on a page
FIELD, HOVER, LINE = "#252b3a", "#30374a", "#343c50"  # inputs and buttons, under the mouse, borders
TEXT, GRAY, FAINT = "#eceef4", "#9ca5b9", "#717b92"
GOLD, GOLD_LIGHT, ON_GOLD = "#e9b949", "#f5cd6b", "#231a02"
GREEN, AMBER, RED = "#62d190", "#ff9f5a", "#ff7b72"
ELEMENT_COLORS = {"fire": "#ee5d4e", "water": "#4a9df0", "wind": "#e6b93c"}

FONT, SEMIBOLD, MONO = "Segoe UI", "Segoe UI Semibold", "Consolas"

ICONS = {       # drawn in a 20x20 box
    "run": '<path d="M6 3.5 L16 10 L6 16.5 Z" fill="{c}" stroke="{c}" stroke-width="1.5" stroke-linejoin="round"/>',
    "monsters": '<path d="M10 2.2 L12.4 7.3 L18 8 L13.9 11.9 L15 17.5 L10 14.7 L5 17.5 L6.1 11.9 L2 8 L7.6 7.3 Z" '
                'fill="none" stroke="{c}" stroke-width="1.6" stroke-linejoin="round"/>',
    "settings": '<path d="M2.5 6 L17.5 6 M2.5 14 L17.5 14" stroke="{c}" stroke-width="1.6" stroke-linecap="round"/>'
                '<circle cx="7" cy="6" r="2.5" fill="{c}"/><circle cx="13" cy="14" r="2.5" fill="{c}"/>',
}
LOGO = ('<rect width="32" height="32" rx="8" fill="#e9b949"/><path d="M16 5.5 L19 13 L26.5 16 L19 19 L16 26.5 '
        'L13 19 L5.5 16 L13 13 Z" fill="#231a02"/>')


class Theme:
    def __init__(self, root):
        self.root = root
        self.scale = root.winfo_fpixels("1i") / 96
        self.images = []                          # Tk forgets an image nobody refers to
        self.portraits = Portraits(self)
        root.configure(bg=BG)
        root.iconphoto(True, self.svg(32, 32, LOGO))
        self.build_styles()

    def px(self, size):
        return round(size * self.scale)

    def svg(self, width, height, body):
        image = tk.PhotoImage(master=self.root, format=f"svg -scale {self.scale}", data=(
            f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}">{body}</svg>'))
        self.images.append(image)
        return image

    def icon(self, name, color):
        return self.svg(20, 20, ICONS[name].format(c=color))

    def dot(self, color):
        """The light on the tile of an emulator."""
        return self.svg(22, 12, f'<circle cx="6" cy="6" r="5" fill="{color}"/>')

    def box(self, fill, line=None, radius=7, size=(240, 48)):
        """A rounded rectangle that ttk can stretch. ttk does that by repeating the middle of the image, and
        every repeat is slow to draw: `size` must be about as large as the widget, or the window lags."""
        width, height = size
        return self.svg(width, height, f'<rect x="0.5" y="0.5" width="{width - 1}" height="{height - 1}" '
                                       f'rx="{radius}" fill="{fill}" stroke="{line or fill}" stroke-width="1"/>')

    def build_styles(self):
        px = self.px
        style = self.style = ttk.Style(self.root)
        style.theme_use("clam")
        style.configure(".", background=CARD, foreground=TEXT, font=(FONT, 10), borderwidth=0, focuscolor=CARD,
                        insertcolor=TEXT, selectbackground=GOLD, selectforeground=ON_GOLD)

        def boxed(name, *images, padding=0):
            """Element `name`: a stretched box, with other images for other states."""
            style.element_create(name, "image", *images, border=px(10), padding=padding, sticky="nsew",
                                 width=px(28), height=px(28))      # the least size, not that of the image

        # Frames and labels. The background of a box is what shows around its round corners.
        style.configure("Page.TFrame", background=BG)
        style.configure("Side.TFrame", background=SIDE)
        for name, line in (("Card", CARD), ("Alert", AMBER)):
            boxed(f"{name}.box", self.box(CARD, line, 10, (900, 600)))
            style.layout(f"{name}.TFrame", [(f"{name}.box", {"sticky": "nsew"})])
            style.configure(f"{name}.TFrame", background=BG)
        for name, options in {
            "Title": {"background": BG, "font": (SEMIBOLD, 20)},
            "Page": {"background": BG, "foreground": GRAY},
            "Dot": {"background": BG, "font": (FONT, 14)},
            "Head": {"font": (SEMIBOLD, 11)},
            "Gray": {"foreground": GRAY},
            "Alert": {"foreground": AMBER, "font": (SEMIBOLD, 11)},
            "Brand": {"background": SIDE, "font": (SEMIBOLD, 12)},
        }.items():
            style.configure(f"{name}.TLabel", **options)

        # Buttons: (fill, border, text) at rest, and the fill under the mouse
        for name, fill, line, text, hover in (("", FIELD, LINE, TEXT, HOVER),
                                              ("Accent.", GOLD, GOLD, ON_GOLD, GOLD_LIGHT),
                                              ("Danger.", "#3a2229", "#7a3a3d", RED, "#4d2a31")):
            boxed(f"{name}Button.box", self.box(fill, line), ("disabled", self.box(CARD, FIELD)),
                  ("pressed", self.box(line, line)), ("active", self.box(hover, line)),
                  ("focus", self.box(fill, TEXT)))
            style.layout(f"{name}TButton", [(f"{name}Button.box", {"sticky": "nsew", "children": [
                ("Button.padding", {"sticky": "nsew", "children": [("Button.label", {"sticky": "nsew"})]})]})])
            style.configure(f"{name}TButton", foreground=text, padding=(px(16), px(7)), anchor="center",
                            font=(SEMIBOLD, 10))
            style.map(f"{name}TButton", foreground=[("disabled", FAINT)], background=[])
        style.configure("Page.Accent.TButton", background=BG)
        style.configure("Page.Danger.TButton", background=BG)

        # The sidebar
        boxed("Nav.box", self.box(SIDE), ("selected", self.box(FIELD)), ("active", self.box(CARD)),
              ("focus", self.box(SIDE, LINE)))
        style.layout("Nav.TRadiobutton", [("Nav.box", {"sticky": "nsew", "children": [
            ("Radiobutton.padding", {"sticky": "nsew", "children": [("Radiobutton.label", {"sticky": "nsew"})]})]})])
        style.configure("Nav.TRadiobutton", background=SIDE, foreground=GRAY, padding=(px(12), px(9)),
                        font=(SEMIBOLD, 10))
        style.map("Nav.TRadiobutton", background=[], foreground=[("selected", TEXT), ("active", TEXT)])

        # An emulator to choose on the Run page
        tile = 210, 60
        boxed("Emulator.box", self.box(CARD, LINE, size=tile), ("selected", self.box(FIELD, GOLD, size=tile)),
              ("active", self.box(HOVER, LINE, size=tile)), ("focus", self.box(CARD, TEXT, size=tile)))
        style.layout("Emulator.TRadiobutton", [("Emulator.box", {"sticky": "nsew", "children": [
            ("Radiobutton.padding", {"sticky": "nsew", "children": [("Radiobutton.label", {"sticky": "w"})]})]})])
        style.configure("Emulator.TRadiobutton", foreground=GRAY, padding=(px(12), px(8)), font=(SEMIBOLD, 9))
        style.map("Emulator.TRadiobutton", background=[], foreground=[("selected", TEXT), ("active", TEXT)])

        # Inputs
        field = [self.box(FIELD, LINE), ("disabled", self.box(CARD, FIELD)), ("focus", self.box(FIELD, GOLD)),
                 ("active", self.box(HOVER, LINE))]
        boxed("Flat.field", *field)

        def arrow(name, points, width, height):
            def draw(color):
                return self.svg(width, height, f'<path d="{points}" fill="none" stroke="{color}" stroke-width="1.6" '
                                               'stroke-linecap="round" stroke-linejoin="round"/>')
            style.element_create(name, "image", draw(GRAY), ("disabled", draw(FAINT)), ("active", draw(TEXT)),
                                 sticky="")

        arrow("Flat.downarrow", "M8 11 L12 15 L16 11", 26, 24)
        arrow("FlatSpin.uparrow", "M8 9 L12 5 L16 9", 26, 12)
        arrow("FlatSpin.downarrow", "M8 3 L12 7 L16 3", 26, 12)
        style.layout("TEntry", [("Flat.field", {"sticky": "nsew", "children": [
            ("Entry.padding", {"sticky": "nsew", "children": [("Entry.textarea", {"sticky": "nsew"})]})]})])
        style.layout("TCombobox", [("Flat.field", {"sticky": "nsew", "children": [
            ("Flat.downarrow", {"side": "right", "sticky": "ns"}),
            ("Combobox.padding", {"sticky": "nsew", "children": [("Combobox.textarea", {"sticky": "nsew"})]})]})])
        style.layout("TSpinbox", [("Flat.field", {"sticky": "nsew", "children": [
            ("null", {"side": "right", "sticky": "", "children": [
                ("FlatSpin.uparrow", {"side": "top"}), ("FlatSpin.downarrow", {"side": "bottom"})]}),
            ("Spinbox.padding", {"sticky": "nsew", "children": [("Spinbox.textarea", {"sticky": "nsew"})]})]})])
        for name in ("TEntry", "TCombobox", "TSpinbox"):
            style.configure(name, padding=(px(10), px(6)), foreground=TEXT, background=CARD)
            style.map(name, foreground=[("disabled", FAINT)], background=[],
                      # a chosen list item is not a text selection: do not colour it like one
                      selectbackground=[("readonly", FIELD), ("!focus", FIELD)],
                      selectforeground=[("disabled", FAINT), ("readonly", TEXT), ("!focus", TEXT)])
        for name in ("TEntry", "TCombobox", "TSpinbox"):      # these take no font from a style
            self.root.option_add(f"*{name}.font", (FONT, 10))
        for option, value in (("background", FIELD), ("foreground", TEXT), ("selectBackground", GOLD),
                              ("selectForeground", ON_GOLD), ("borderWidth", 0), ("highlightThickness", 0),
                              ("font", (FONT, 10))):
            self.root.option_add(f"*TCombobox*Listbox.{option}", value)

        # A monster to choose: its picture shows whether it is chosen, so there is no box to tick
        tile = 180, 160
        boxed("Tile.box", self.box(CARD, size=tile), ("active", self.box(FIELD, size=tile)),
              ("focus", self.box(CARD, LINE, size=tile)))
        style.layout("Tile.TCheckbutton", [("Tile.box", {"sticky": "nsew", "children": [
            ("Checkbutton.padding", {"sticky": "nsew", "children": [("Checkbutton.label", {"sticky": ""})]})]})])
        style.configure("Tile.TCheckbutton", padding=px(4), anchor="center", foreground=GRAY, font=(SEMIBOLD, 9))
        style.map("Tile.TCheckbutton", background=[], foreground=[("selected", TEXT), ("active", TEXT)])

        # A switch: a round knob, left for off and right for on
        def switch(fill, knob, x):
            return self.svg(50, 22, f'<rect x="0.5" y="0.5" width="39" height="21" rx="10.5" fill="{fill}" stroke="{LINE}"/>'
                                    f'<circle cx="{x}" cy="11" r="7" fill="{knob}"/>')
        style.element_create("Switch.knob", "image", switch(FIELD, GRAY, 11), ("selected", switch(GOLD, ON_GOLD, 29)),
                             sticky="w")
        style.layout("Switch.TCheckbutton", [("Switch.knob", {"side": "left"}), ("Checkbutton.label", {"side": "left"})])
        style.map("Switch.TCheckbutton", background=[])

        def thumb(color):
            return self.svg(10, 20, f'<rect x="3" y="0" width="6" height="20" rx="3" fill="{color}"/>')
        style.element_create("Flat.thumb", "image", thumb(LINE), ("disabled", thumb(CARD)), ("pressed", thumb(GRAY)),
                             ("active", thumb(FAINT)), border=(0, px(5)), sticky="ns")
        style.layout("Vertical.TScrollbar", [("Vertical.Scrollbar.trough", {"sticky": "ns", "children": [
            ("Flat.thumb", {"expand": True, "sticky": "nsew"})]})])
        style.configure("Vertical.TScrollbar", troughcolor=CARD, bordercolor=CARD, background=CARD,
                        lightcolor=CARD, darkcolor=CARD, troughrelief="flat")

    @staticmethod
    def dark_title_bar(root):
        """Windows draws the title bar itself; ask for its dark one, in the colours of the window.
        Windows 10 does not know the colours (35, 36) and ignores them."""
        root.update_idletasks()
        window = ctypes.c_void_p(int(root.wm_frame(), 16))
        for attribute, value in ((20, 1), (35, int.from_bytes(bytes.fromhex(SIDE[1:]), "little")),
                                 (36, int.from_bytes(bytes.fromhex(TEXT[1:]), "little"))):
            value = ctypes.c_int(value)
            ctypes.windll.dwmapi.DwmSetWindowAttribute(window, attribute, ctypes.byref(value), ctypes.sizeof(value))


class Portraits:
    """The pictures of monster_images/, with round corners and a border in the element's colour."""

    def __init__(self, theme):
        self.theme = theme
        self.made = {}

    def get(self, element, name, width, look=""):
        """The picture, `width` wide before scaling. An empty tile if there is none.
        look: "on" (a gold border and a tick) or "off" (faded), for a monster to choose."""
        key = element, name, width, look
        if key not in self.made:
            self.made[key] = self.draw(element, name, self.theme.px(width), look)
        return self.made[key]

    def draw(self, element, name, width, look):
        try:
            picture = cv2.imdecode(np.fromfile(image_file(element, name), np.uint8), cv2.IMREAD_COLOR)
        except (OSError, cv2.error):
            picture = None
        if picture is None:
            picture = np.full((8, 8, 3), self.bgr(FIELD), np.uint8)
        color = self.bgr(GOLD if look == "on" else ELEMENT_COLORS.get(element, GRAY))
        if look == "off":
            gray = cv2.cvtColor(cv2.cvtColor(picture, cv2.COLOR_BGR2GRAY), cv2.COLOR_GRAY2BGR)
            card = np.full_like(picture, self.bgr(CARD))
            picture = cv2.addWeighted(cv2.addWeighted(picture, 0.4, gray, 0.6, 0), 0.45, card, 0.55, 0)
            color = self.bgr(LINE)
        # Draw four times too large and shrink, for smooth edges
        size = width * 4, width * 4
        big = np.full((size[1], size[0], 3), color, np.uint8)
        line, radius = 4 * max(2, self.theme.px(3 if look == "on" else 2)), 4 * self.theme.px(8)
        inner = self.rounded(size, line, radius - line)
        big = np.where(inner[..., None] > 0, cv2.resize(picture, size, interpolation=cv2.INTER_CUBIC), big)
        if look == "on":
            r = 4 * self.theme.px(11)
            x = y = size[0] - r - line
            cv2.circle(big, (x, y), r, self.bgr(ON_GOLD), -1)
            cv2.circle(big, (x, y), round(r * 0.86), self.bgr(GOLD), -1)
            tick = np.array([(x - r * 0.42, y), (x - r * 0.1, y + r * 0.32), (x + r * 0.45, y - r * 0.32)], np.int32)
            cv2.polylines(big, [tick], False, self.bgr(ON_GOLD), round(r * 0.22), cv2.LINE_AA)
        image = np.dstack([big, self.rounded(size, 0, radius)])
        data = cv2.imencode(".png", cv2.resize(image, (width, width), interpolation=cv2.INTER_AREA))[1].tobytes()
        return tk.PhotoImage(master=self.theme.root, data=data, format="png")

    @staticmethod
    def bgr(color):
        return tuple(int(color[i:i + 2], 16) for i in (5, 3, 1))

    @staticmethod
    def rounded(size, inset, radius):
        mask = np.zeros((size[1], size[0]), np.uint8)
        x0, y0, x1, y1 = inset, inset, size[0] - inset - 1, size[1] - inset - 1
        cv2.rectangle(mask, (x0 + radius, y0), (x1 - radius, y1), 255, -1)
        cv2.rectangle(mask, (x0, y0 + radius), (x1, y1 - radius), 255, -1)
        for x in (x0 + radius, x1 - radius):
            for y in (y0 + radius, y1 - radius):
                cv2.circle(mask, (x, y), radius, 255, -1)
        return mask


class Pages(ttk.Frame):
    """A sidebar with one button per page."""

    def __init__(self, parent, theme, title):
        super().__init__(parent, style="Page.TFrame")
        self.theme = theme
        self.columnconfigure(1, weight=1)
        self.rowconfigure(0, weight=1)
        px = theme.px
        self.side = ttk.Frame(self, style="Side.TFrame", padding=(px(12), px(20)))
        self.side.grid(row=0, column=0, sticky="ns")
        ttk.Label(self.side, text=f"  {title}", style="Brand.TLabel", image=theme.svg(32, 32, LOGO), compound="left",
                  padding=(px(6), 0, px(14), 0)).pack(anchor="w", pady=(0, px(22)))
        self.shown = tk.StringVar()
        self.pages = {}

    def add(self, title, icon):
        page = ttk.Frame(self, style="Page.TFrame", padding=self.theme.px(24))
        self.pages[title] = page
        ttk.Radiobutton(self.side, text=f"   {title}", value=title, variable=self.shown, style="Nav.TRadiobutton",
                        image=(self.theme.icon(icon, GRAY), "selected", self.theme.icon(icon, GOLD)), compound="left",
                        command=lambda: self.select(page)).pack(fill="x", pady=(0, self.theme.px(4)))
        return page

    def select(self, page):
        for title, other in self.pages.items():
            if other is page:
                self.shown.set(title)
                other.grid(row=0, column=1, sticky="nsew")
            else:
                other.grid_remove()


class Track(tk.Canvas):
    """Progress as one bar per section, filled as far as the bot is."""

    def __init__(self, parent, theme, sizes):
        super().__init__(parent, height=theme.px(8), bg=CARD, highlightthickness=0)
        self.theme, self.sizes, self.done = theme, sizes, 0
        self.bind("<Configure>", lambda event: self.draw())

    def set(self, done):
        """done: the number of steps that are finished."""
        self.done = done
        self.draw()

    def draw(self):
        self.delete("all")
        gap, height = self.theme.px(4), self.theme.px(8)
        width = (self.winfo_width() + gap) / len(self.sizes)
        left = self.done
        for i, size in enumerate(self.sizes):
            x0, x1 = round(i * width), round((i + 1) * width) - gap
            self.create_rectangle(x0, 0, x1, height, fill=FIELD, width=0)
            if left > 0:
                self.create_rectangle(x0, 0, x0 + (x1 - x0) * min(1, left / size), height, fill=GOLD, width=0)
            left -= size


class Strip(tk.Canvas):
    """Monsters as pictures with their names, on one row; says how many do not fit."""

    WIDTH, GAP, PICTURE = 78, 6, 60

    def __init__(self, parent, theme):
        super().__init__(parent, bg=CARD, highlightthickness=0, height=1)
        self.theme, self.monsters, self.empty = theme, [], ""
        self.bind("<Configure>", lambda event: self.draw())

    def show(self, monsters, empty=""):
        """monsters: [(element, name)]. empty: the text if there are none."""
        self.monsters, self.empty = list(monsters), empty
        self.draw()

    def draw(self):
        self.delete("all")
        px = self.theme.px
        if not self.monsters:
            self.create_text(0, px(10), text=self.empty, anchor="w", fill=GRAY, font=(FONT, 10))
            self.fit(px(22))
            return
        step, tile, picture = px(self.WIDTH + self.GAP), px(self.WIDTH), px(self.PICTURE)
        columns = max(1, (self.winfo_width() + px(self.GAP)) // step)
        shown = self.monsters
        if len(shown) > columns:
            shown = shown[:columns - 1]
        bottom = 0
        for i, (element, name) in enumerate(shown):
            x = i * step
            self.create_image(x + tile / 2, 0, image=self.theme.portraits.get(element, name, self.PICTURE), anchor="n")
            y = picture + px(3)
            for text, color in ((name, TEXT), (element, GRAY)):
                item = self.create_text(x + tile / 2, y, text=text, anchor="n", fill=color, font=(FONT, 8),
                                        width=tile + px(4), justify="center")
                y = self.bbox(item)[3]
            bottom = max(bottom, y)
        if len(shown) < len(self.monsters):
            self.create_text(len(shown) * step + tile / 2, picture / 2,
                             text=f"+{len(self.monsters) - len(shown)} more", fill=GRAY, font=(SEMIBOLD, 10))
        self.fit(bottom)

    def fit(self, height):
        if int(self["height"]) != height:
            self.configure(height=height)
