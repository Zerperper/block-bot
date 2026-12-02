# Block puzzle bot (Block Blast, Triumph Block Party, look-alikes)

Finds the 8x8 board by itself (Triumph's layout is built in; any other game's empty
board is found by flood fill). On the first move in a new game it measures how the
game drags pieces and saves that to `dragmaps.json`, so later games start right away.

Plays Block Party practice games on your iPhone from the PC. It uses the same phone
link as the Space Man bot (pymobiledevice3 11.65.0, admin tunnel, `screen_server.py`)
and shares that bot's Python environment, so no extra install is needed on this PC.

## Play
1. Plug in the iPhone, unlock it, and set Auto-Lock to Never (a locked phone drops the screen link).
2. Double-click `start.bat` (accept the admin prompt if it shows one).
3. Press **Begin**, then open a game. It plays whatever board is on screen. From the Triumph lobby's Practice tab it starts the game for you.

## How it works
| File | Job |
|---|---|
| `bp_vision.py` | Reads the 8x8 board (a cell is filled when it's fully lit; half-lit means a clear animation is playing) and the 3 tray pieces (28 px mini cells). Also detects the lobby with Practice selected, and GAME OVER. |
| `solver.py` | Bitboard search: every order of the tray pieces and every legal spot, with line clears. Scores line clears, streaks, empty space, roughness, holes, and whether a 3x3 or 1x5 still fits. |
| `player.py` | Waits for a settled board (unchanged for 0.3 s), plays the best first move, checks the result, and repeats. |
| `dragmap.json` | Drag calibration. Once lifted, the piece is drawn 120 px above the finger and moves faster than the finger: a finger move of d px moves it d + 0.00049·d·abs(d) px. `player.finger_for` inverts this. |
| `calib.py` | Re-measures that calibration (hold a piece over a grid of positions). |
| `app.py` / `start.bat` | The window app. |

First clean test game: score 7,868, 196 blocks, 88 lines, longest streak 20.

## Loader (BlockBot.exe) and keys

Run the bot on any PC without installing Python:

1. Download `BlockBot.zip` from the latest GitHub release, unzip it anywhere and run `BlockBot.exe`.
2. The first time, it shows this PC's ID. On the main PC run `Make Key.bat`, paste that ID, and copy the `BB1-...` key it prints into the loader. The key is saved in `%APPDATA%\BlockBot\license.key`, so it's only asked for once.
3. Press **⬇ Set up this PC (download everything)** (in the key window and in the bot window). It downloads the iPhone driver (Apple Devices, from the Microsoft Store), adds the firewall rule that lets the phone's video in, puts a "Block Bot" shortcut on the desktop, and checks the phone is plugged in, trusted and in Developer Mode, saying what to do if not. Windows asks for admin: click Yes. Then press Connect iPhone (one more admin prompt, for the phone tunnel).

Keys are signed with `license\private_key.pem`, which only exists on the main PC and is never committed or bundled. Keep a backup of that folder: if it's lost, no new keys can be made and every PC needs a rebuilt exe and new keys. `keygen.py any 0` makes a key that works on every PC.

Build: `python -m PyInstaller blockbot.spec --noconfirm` gives `dist\BlockBot\` (zip that folder for a release).
