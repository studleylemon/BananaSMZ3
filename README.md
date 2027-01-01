# SMZ3-DS

**Super Metroid and A Link to the Past, shuffled into one adventure, on your Anbernic RG DS.**

Play the [SMZ3](https://samus.link) randomizer in **single player**, or in **online multiworld games for up to 16 players**
through samus.link. The game runs on the top screen; maps, items, hints and chat are on the touch screen below.

**New to Super Metroid, A Link to the Past, or both?** Many of the app's features are designed to make SMZ3 more
approachable, such as live maps that show what you can reach, hints, and warnings for rooms you could get stuck in.

<p align="center">
  <img src="docs/images/start.gif" width="32%" alt="Starting the app, making a game and playing it">
  <img src="docs/images/tour.gif" width="32%" alt="The map's settings, items, activity, hints and players">
  <img src="docs/images/end.gif" width="32%" alt="Beating the game, and its summary">
</p>

[Get started](#get-started) · [Features](#features) · [Add music](#add-msu-1-music-optional) · [Hotkeys](#hotkeys) ·
[Help](#help) · [Full guide](docs/GUIDE.md) · [Credits](#credits) · [Donate](#support-the-project)

## Get started

**You need** an Anbernic RG DS with [Banana OS](https://github.com/Bananalinux/BananaLinux) 0.8.1 or newer, Wi-Fi, and your own
copies of the two games.

### 1. Copy your two games

Put both in the `roms/snes` folder on the card. Any file name works, as `.sfc`, `.smc` or `.zip`.

| Game | Version it must be | MD5 (without a copier header) |
|---|---|---|
| Super Metroid | Japan, USA | `21f3e98df4780ee1c667b84e57d88675` |
| Zelda no Densetsu: Kamigami no Triforce | Japan, 1.0 | `03a63945398191337e896e5771f77173` |

There are two ways to copy them:

- **Card in a computer:** turn the handheld off, put its card in your computer and copy the files over.
- **Over Wi-Fi:** on the handheld, turn on **Settings > Network > File sharing**. On your computer, open
  `\\<address>\banana` (Windows) or `smb://<address>/banana` (Mac), with the handheld's address. Unless you changed it,
  Banana OS's login is `banana` with the password `linux`.

No games come with this app, and it can't tell you where to get them.

### 2. Install SMZ3-DS

For now, SMZ3-DS installs by hand, as a port. It will hopefully be in Banana OS's Store soon.

1. Download **SMZ3-DS-(version).zip** from the
   [latest release](https://github.com/studleylemon/SMZ3-DS/releases/latest) and unpack it on your computer. You get a
   folder named `smz3ds`.
2. Open [SMZ3-DS.sh](SMZ3-DS.sh) and press **Download raw file**, the arrow at the top right of the file.
3. Copy both into the `roms/ports` folder on the card, the same way as the games. They belong side by side:

```
roms/ports/SMZ3-DS.sh
roms/ports/smz3ds/
```

**To update,** replace the `smz3ds` folder with the one from the newest release. Your games, saves and settings are
kept elsewhere, in the card's `smz3` folder.

### 3. Play

1. Open **SMZ3-DS** from the Ports shelf. If it isn't there yet, restart the handheld.
2. The title screen looks for your two games. Both should say **Ready**.
3. Choose one:
   - **New game:** pick single player, or multiworld for 2 to 16 players, and your options.
   - **Join a game:** type the code from the end of a friend's samus.link address.
4. Press **Play**. The app builds your game and starts it. The next time, it starts without Wi-Fi too.

In a multiworld, friends can join in two ways:

- **With SMZ3-DS on another handheld:** they choose **Join a game** and type in your code. It is under
  **Share the code**, behind the gear.
- **In a browser:** they scan the QR code on the top screen with a phone or another device that has a camera, and join at
  samus.link.

The first time, the maps take a few minutes to draw. You can play meanwhile. New to the app? Tap **Tutorial** on the touch
screen while the game is at its title screen.

## Add MSU-1 music (optional)

MSU-1 packs replace the games' music with recorded tracks. None come with the app.

1. Copy the pack's **zip** into `smz3/music` on the card, the same way as the games. Got a 7z or rar? Unpack it on a
   computer first and copy its folder instead.
2. In the app, open **Settings > Look and sound > Music**.
3. Press **Install** beside the zip, or choose the pack if you copied a folder.
4. Already playing? Press the gear, then **Reset**, to start with the new music. Save in the game first.

You can use one pack for both games, or a different one for each. It needs a seed of version 11.3.2 or later.

## Features

**Play**
- No computer needed: your handheld builds the game from your own two ROMs
- Start a game again without Wi-Fi once it has been built
- Single player, and online multiworld for up to 16 players on samus.link, in the app or in a browser
- Every samus.link seed option, on the handheld
- Items sent and received while you play, safe with save states and rewind
- Chat, a log of every find, and who is connected
- Race seeds, by racetime.gg's rules
- A history of your games with how far you are in each, and a summary and a celebration when you beat one

**Maps**
- Live maps of both games that follow you, with dungeons and caves
- Pinch or use the slider to zoom Zelda's maps
- Tap a bird on Zelda's map to fly there, once you have the flute and its bird (not in race seeds)
- Warps to the Dark World are gray until you can reach them, and the mirror's portal shows where you left it
- Doors, bombable walls and floors on the room maps are open or shut as they are in the game
- Each new sword and the Silver Arrows get a scene of their own, all over the touch screen
- The people of Hyrule stand and move on the room maps as they do in the game
- Tap a room on Super Metroid's map to see its name
- Out of Power Bombs, and no Bombs either? Get 5 more on the Items page, under Metroid (not in race seeds)
- What you can reach now, by samus.link's own rules for your seed
- A route to any Super Metroid item, boss, station or warp
- Warps between the games, elevators, save stations, bosses and their prizes
- An eye that shows which item lies where, if you want to know

<p align="center">
  <img src="docs/images/dungeon.gif" width="32%" alt="Finding the way in a dungeon">
  <img src="docs/images/route.gif" width="32%" alt="A route on Super Metroid's map, and Samus's items">
  <img src="docs/images/dark.gif" width="32%" alt="From the Light World to the Dark World">
</p>

**Help along the way**
- A tutorial of the touch screen
- Automatic tracking: items and finds update as you play, with nothing to mark by hand
- Item trackers for both games, and counts by area
- Tap an item to put it in Link's hand, or to turn it on or off for Samus (not in race seeds)
- Hints that say who should look where next, without saying what is there
- The full spoiler log, hidden until you ask for it (race seeds stay locked)
- Warnings for Super Metroid rooms you could get stuck in
- A red pulse while a boss wakes up and you can only wait

**Emulator**
- Save states, rewind, fast forward, pause and screenshots of both screens, by touch or hotkey
- Shaders and a pixel-perfect picture
- Hotkeys you can change

**Look and sound**
- Link and Samus sprites from samus.link
- MSU-1 music packs
- Colors that change with the game you are in
- Effects for traveling between worlds and by flute, and banners for items
- A few easter eggs: keep an eye on the touch screen as you play

<p align="center">
  <img src="docs/images/item.gif" width="32%" alt="An item for another player">
  <img src="docs/images/bird.gif" width="32%" alt="The flute's bird">
  <img src="docs/images/boss.gif" width="32%" alt="A boss wakes up">
</p>

<hr>

<p align="center">
  <img src="docs/images/glass.gif" width="32%" alt="The glass tunnel breaks">
  <img src="docs/images/lanmo.gif" width="32%" alt="A boss fight on both screens">
  <img src="docs/images/sword.gif" width="32%" alt="Finding the Master Sword">
</p>

<hr>

<p align="center">
  <img src="docs/images/fairy.gif" width="32%" alt="Healed by a fairy">
  <img src="docs/images/hand.gif" width="32%" alt="The hand from the ceiling">
  <img src="docs/images/catfish.gif" width="32%" alt="A surprise by the pond">
</p>

The [full guide](docs/GUIDE.md) explains each of these.

## Hotkeys

F is the function button. Change any of them under **Settings > Hotkeys**.

| | | | |
|---|---|---|---|
| F + R1 | Save state | F + A | Shader on/off |
| F + L1 | Load state | F + Up | Next shader |
| F + Left / Right | Slot | F + B | Pause |
| F + L2 | Rewind (hold) | F + X | RetroArch menu |
| F + R2 | Fast forward | F + Start | Close the game |
| F + Select | Screenshot | F + Y | FPS counter |
| F + Down | Next tab on the touch screen | | |

Press F first, then the other button. Buttons already held for the game don't count, and only one hotkey works at a time.
The FPS counter needs **Settings > Top screen messages** on.

## Help

- **A game says Not found:** check that it is the version in the table above and in `roms/snes`, then tap
  **Settings > Source games** to look again.
- **SMZ3-DS isn't on the Ports shelf, or closes at once:** check that `SMZ3-DS.sh` and the `smz3ds` folder are both
  directly in `roms/ports`, then restart.
- **Playing in a multiworld:** don't play the same player on the website at the same time.
- **Something else:** [open an issue](https://github.com/studleylemon/SMZ3-DS/issues). `smz3/companion.log` on the card says
  what went wrong; look through it before you post it.

Your games, saves and settings are in the card's `smz3` folder, and stay there if you remove the app.

## Credits

- **SMZ3-DS and its title art:** studleylemon
- **SMZ3 Randomizer and samus.link:** Total (tewtal, Thomas Backmark) and
  [its contributors](https://github.com/tewtal/SMZ3Randomizer)
- **A Link to the Past Randomizer:** Veetorp, KatDevsGames, Dessyreqt, Smallhacker, ChristosOwen and contributors
- **Super Metroid Randomizer:** Total, Andrew, Dessyreqt, Leodox, Personitis
- **MSU-1 support in SMZ3:** MattEqualsCoder
- **Banana OS:** JorreFog, jesussaves-ai, marlupatrocinio and [everyone who helps](https://github.com/Bananalinux/BananaLinux)
- **Emulation:** the BananaSNES, Snes9x, RetroArch and libretro teams
- **Sprites:** their authors, named in the game's own credits

I (studleylemon) created the title art by hand years ago, and I'm happy to be able to bring it to life in SMZ3-DS.

SMZ3-DS is not affiliated with any of these fine people. I am a major admirer of their work.

The app's **Credits** page has the full list. [THIRD_PARTY.md](THIRD_PARTY.md) has the licenses of what others made;
SMZ3-DS itself is [MIT](LICENSE).

Super Metroid and The Legend of Zelda: A Link to the Past are Nintendo's. This is an unofficial fan project, not made or
endorsed by Nintendo or samus.link.

## Support the project

SMZ3-DS is free. If you enjoy it, you can [buy me a coffee](https://www.paypal.com/donate/?hosted_button_id=6GRLLZUJ2FJ8E&source=qr). Thank you!
