Fixes for getting stuck, mostly when the game is slow or many emulators run at once.

- Waits longer for the tutorial's text and arrow, instead of tapping before the game is ready
- Checks that the account name was accepted
- Opens Summoner's Way reliably, also when the check-in calendar shows up late
- Collects daily missions until their reward is ready, also when the game ignores a tap
- Finds the Summonhenge when a monster stands in front of it
- Refuses notifications before the game starts: Android's question about them often hung the login
- Opens a game that froze at the start again sooner
- Checks the screen 10 times a second instead of 25, for less work per emulator
- Sends taps through one open ADB connection instead of starting ADB for each tap, which is faster

**You still need** MuMu Player with Summoners War installed, and
[Tesseract OCR](https://github.com/UB-Mannheim/tesseract/wiki). See the
[README](https://github.com/Jassssperrrr/sw-reroll-bot#readme) to get started.

**Starting a roll deletes the game's data in that emulator.** Link an account you want to keep to Hive first.

The exe is not signed, so Windows may show a SmartScreen warning.
