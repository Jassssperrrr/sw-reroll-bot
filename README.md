# SW Reroll Bot

A Windows bot that rerolls Summoners War accounts in MuMu Player until one of them has the 5★ monsters you want. It
plays the tutorial, collects 30 Mystical Scrolls, summons them, reads the results, and starts over with a new guest
account if the monsters are not there. It works on several emulators at once.

![The window of the bot](docs/window.png)

> [!WARNING]
> **Starting a roll deletes the game's data in that emulator.** A guest account that is loaded there is gone for good.
> Link every account you want to keep to Hive first, or use an emulator without one.

## What you need

- Windows 10 or 11, 64-bit
- [MuMu Player](https://www.mumuplayer.com/), with a 16:9 landscape screen such as 1280x720 or 1920x1080. Its
  performance setting **Low** is recommended for multiple instances; otherwise 2 cores and 2 GB is good enough
- Summoners War from Google Play in each emulator, in English, opened once so that its resources are downloaded
- [Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki) with its English language data (part of the normal
  installation); the bot reads the screen with it

## Getting started

1. Download `SW-Reroll-Bot.exe` from the [latest release](https://github.com/Jassssperrrr/sw-reroll-bot/releases/latest)
   and put it in a folder of its own, not in `Program Files`: it saves its settings next to itself. Python is not needed.
2. Start your emulators in MuMu, then open the bot. The exe is not signed, so Windows may show a SmartScreen warning the
   first time.
3. **Settings**: check the places of `adb.exe` (it comes with MuMu Player) and `tesseract.exe`. The normal installation
   folders are filled in already.
4. **Monsters**: click the ones you want, and set how many of them one account needs.
5. **Run**: press **Start** for the chosen emulator, or **Start all**.

The bot stops on an emulator as soon as its account reaches the goal. Open the game there and link the account to Hive.

## Using it

- **An amber tile** means the bot does not know how to go on. Click the tile, fix what it asks on the emulator, and press
  **Continue**, or choose the step to go on at and press **Jump**.
- **When stuck**, on the Settings page, makes the bot start a new roll by itself instead of waiting for you. That deletes
  the account it was stuck on, unless that one reached the goal.
- **Start at** begins the first roll at another section, for an account that is already past the tutorial, for example.
  Every section but *Reset* keeps the account that is loaded.
- **An account that reached the goal** is remembered. **Start all** skips it, and **Start** asks before resetting it.
- **Stopping during the summons** can make the bot miss a monster it just summoned; it warns you about that.
- Closing the window stops every bot.

### Which monsters

The bot summons with the *New Summoner 5★ Summon* list on. Every 5★ is then one of these 15, so only these can be chosen:

| Element | Monsters |
|---|---|
| Fire | Occult Girl, Polar Queen, Totemist, Phoenix, Archangel |
| Water | Dragon, Battle Angel, Dragon Knight, Sage, Lightning Emperor |
| Wind | Phoenix, Panda Warrior, Druid, Art Master, Demon |

Only wind Phoenix is chosen at first. A 5★ has a chance of 0.5% per scroll, so with 30 scrolls a roll has about a 1%
chance of one particular monster, and about 9.5% of at least one of ten. More chosen monsters means fewer rolls; more
needed on one account means many more.

### What it does in the game

- It logs in as a guest on the **Europe** server, chooses "16 or older", accepts the two required terms and refuses push
  notifications.
- It names the account `reset` followed by 9 random digits.
- It spends what a new account gets: the New Summoner Token on 20 Mystical Scrolls, and mana for the tutorial and the
  summons. It closes the offers for sale and never buys them.

## Problems

| What you see | What to do |
|---|---|
| "No emulator is running" | Start one in MuMu; it appears by itself. |
| "This file does not exist" | Correct the place of `adb.exe` or `tesseract.exe` in Settings. |
| The screen size does not work | Give the emulator a 16:9 landscape size, such as 1920x1080. |
| "Screenshots: over ADB (slow)" | The bot works, only slower. It could not use MuMu's own screen capture. |
| The game often hangs or freezes at the start | The bot opens it again by itself. If it keeps happening on Low, give each emulator 2 cores and 2 GB, or run fewer. |
| It pauses at a download | The game has an update. Download it in the emulator, then continue. |
| A game update moved a button | The bot needs a change; see [docs/DEVELOPMENT.md](docs/DEVELOPMENT.md). |

To go back to the default settings, delete `settings.json`, next to the exe.

## Running from source

This needs Python 3.15 (for Tk 9) besides MuMu Player and Tesseract.

```powershell
py -V:3.15 -m pip install -r requirements.txt
py -V:3.15 reroll_gui.pyw
```

The bot also works in a terminal, without the window:

```powershell
py -V:3.15 reroll_bot.py                            # roll until the goal (Ctrl-C stops)
py -V:3.15 reroll_bot.py --list --steps             # the sections, and every step with its number
py -V:3.15 reroll_bot.py --start mission            # start the first roll at a section or step number
py -V:3.15 reroll_bot.py --device 127.0.0.1:16416   # on another emulator
```

[docs/DEVELOPMENT.md](docs/DEVELOPMENT.md) explains how the code is organised, how to build the exe, and how releases are
made.

## Disclaimer

This is an unofficial fan project. It is not made or supported by Com2uS or MuMu Player. Summoners War, its names and its
pictures belong to Com2uS. Automating the game may be against its terms of service and can get an account banned: using
the bot is at your own risk.
