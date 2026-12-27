# Development

## Files

| File | What is in it |
|---|---|
| `reroll_gui.pyw` | the window; also the start of the exe |
| `gui_theme.py` | how the window looks: colours (at the top), styles, own widgets; needs Tk 9 |
| `reroll_bot.py` | default settings, command line, the roll loop |
| `script.py` | what one roll does: sections and their steps |
| `game.py` | the actions the steps use (tap and check, dialogue, battles, summoning, pausing) |
| `vision.py` | reading the screen: boxes, colours, OCR; no taps |
| `ocr.py` | Tesseract, loaded once inside the bot |
| `device.py` | ADB: screenshots, taps, scaling to the emulator's size, clearing the game's data |
| `capture.py` | fast screenshots through MuMu's own library; `device.py` falls back to ADB |
| `mumu.py` | which emulators are running, from MuMu's own `MuMuManager.exe` |
| `runner.py` | runs the steps: numbering, jumps, never resetting a finished account |
| `monsters.py` | the goal, reading summon results, and the finished accounts |
| `paths.py` | where the files are, from source and in the exe |
| `monster_names.json` | every 4★ and 5★ monster, to correct what OCR reads from the results |
| `monster_images/` | the pictures of the New Summoner 5★ list |
| `home_badge.png`, `scroll_icons/` | what the bot looks for on the screen |

The bot writes `settings.json`, `reroll_bot.lock` and, for an account that reached the goal,
`reroll_state_<emulator address>.json`. They are next to the source or the exe. It keeps no screenshots or log files.

## How it works

The window runs one hidden bot program per emulator: `reroll_bot.py` from source, or the exe itself with `--bot`. It
follows the bot by reading its log lines. When the text of a log line changes, check `handle_line` in `reroll_gui.pyw`.
Only one bot can run on an emulator; each locks its own byte of `reroll_bot.lock`.

One roll goes through these sections of `script.py`:

1. `reset`, `login`, `intro`: clear the game's data, log in as a new guest, type the name
2. `first_summons` to `tutorial_end`: the tutorial
3. `summon_lists`: recommended 4★ list on, New Summoner 5★ list on, New Monster Special Summon off
4. `support_shop`: two daily missions give a token and mana; the token buys 20 Mystical Scrolls. This has to come before
   the next section: after stage 7 the game locks every button until the Summoner's Way mission is collected
5. `garen_forest`: stages 3-7 on auto
6. `mission`: the first Summoner's Way mission gives 10 more scrolls
7. `mystical`: 3 x Summon 10, and read the results

### Clearing the data

The game's own Reset Game works once per 30 minutes, so the bot clears the app's data instead. `pm clear` would also
delete the downloaded resources (almost 8 GB), so `CLEAR_SCRIPT` in `device.py` renames their folder to
`<package>.keep` in the meantime. If that is cut off halfway, the next clear picks the folder up again. By hand: rename it
back before starting the game, or it downloads everything again.

## Changing it

- **Coordinates** are always for 1920x1080; `device.py` converts them to the size of the emulator.
- **A button moved**: change its `tap` in `script.py`, or its box in `vision.py` if it is read from the screen.
- **The New Summoner 5★ list changed**: change `SUMMONER_LIST` in `monsters.py`, and put a square picture of each new
  monster in `monster_images/`, named like `fire_occult_girl.png`.
- **A new offer for sale** shows after a 5★: add its title and X to `PACKS` in `vision.py`.
- **Another server**: change `SERVER_EUROPE` in `game.py` and `EUROPE_TICK` in `vision.py`.
- **Waiting**: watch the screen (`tap_until`, `wait_for`, or a loop over `self.screens(timeout)`), not a fixed time.
- **Tutorial steps** use `arrow(x, y, label)`: the game ignores a tap until its yellow arrow points at the button.
- **Anything that spends something** is tapped once (`mode=ONCE` or `once=True`) and only after its name is read.
- **An element that cannot be read** ("?") counts as a match for the goal: stopping too often is better than resetting a
  good account.
- **The login windows** are not drawn by the game, so their layout depends on the size of the emulator. They were last
  checked at 1280x720.

## Building the exe

```powershell
py -V:3.15 -m pip install -r requirements-build.txt
py -V:3.15 -m PyInstaller sw-reroll-bot.spec
```

The result is `dist\SW-Reroll-Bot.exe`. Python, OpenCV and the pictures are inside it; Tesseract and ADB are not.

## Releases

GitHub Actions (`.github/workflows/build.yml`) builds and tests the exe for every push to `main` and every pull request.
For a tag that starts with `v` it also publishes a release with the exe. To release a new
version, update `RELEASE_NOTES.md`, push that, and then push the tag:

```powershell
git tag -a v1.0.1 -m "v1.0.1"
git push origin v1.0.1
```
