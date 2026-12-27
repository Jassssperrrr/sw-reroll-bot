# Builds dist/SW-Reroll-Bot.exe:  pyinstaller sw-reroll-bot.spec

a = Analysis(
    ["reroll_gui.pyw"],
    datas=[
        ("home_badge.png", "."),
        ("monster_names.json", "."),
        ("monster_images", "monster_images"),
        ("scroll_icons", "scroll_icons"),
    ],
)
exe = EXE(
    PYZ(a.pure),
    a.scripts,
    a.binaries,
    a.datas,
    name="SW-Reroll-Bot",
    console=False,
    upx=False,
)
