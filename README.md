# SlangPlayer

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="logo/slangplayer_dark.png">
  <img src="logo/slangplayer_light.png" alt="SlangPlayer. The S is a green snake whose tail ends in a headphone plug." width="600">
</picture>

A small audio player for Anbernic handhelds running muOS (MustardOS). It plays web streams from addresses you enter, and music files on the SD cards, with a music library, playlists, favorites, an equalizer, visuals, album art and themes. It is designed for the RG35XX Pro and its 640x480 screen.

Current version: 0.4.7. There is also [SlangPlayer for Android](https://github.com/SYZYGY92/SlangPlayer-for-Android), which looks and works much the same.

## What it plays

- **Playlists and live streams:** .m3u, .m3u8, .pls, .asx and .hls
- **Audio:** .mp3, .aac, .m4a, .ogg, .opus, .flac, .wav, .wma, .aiff, .ape, .wv and others
- **Video files, sound only:** .mp4, .mkv, .webm, .mov

It uses the mpv player that comes with muOS.

## Installing

1. Download `SlangPlayer_0.4.7.muxapp` from the [Releases page](https://github.com/SYZYGY92/SlangPlayer/releases) and copy it into the `ARCHIVE` folder on the SD card.
2. Install it from Archive Manager on the handheld.
3. Open SlangPlayer from Applications.

To update, install the newer `.muxapp` over the old one. Your streams, library, playlists, themes and settings are in the app's `data` folder, which is not part of the package.

**Coming from Pocket Streams?** That was the name of this app up to 0.2.6. SlangPlayer installs next to it, and copies your streams, library, themes and settings the first time it starts. Once everything is there, you can delete the old `Pocket Streams` folder from `MUOS/application`.

## Adding many streams at once

Typing long addresses on a handheld is slow. Instead, make a text file on a computer with one address per line, and save it with a name ending in `.m3u`:

```
#EXTM3U
#EXTINF:-1,My station
https://example.com/live.mp3
#EXTINF:-1,Another station
https://example.com/radio.m3u8
```

Copy it to the top of the SD card, or into a folder there called `Playlists`. In SlangPlayer, press SELECT under Streams, choose "Import from .m3u", and pick the file. Streams you already have are not added twice. `.pls` files work too.

Playlists in other folders can be opened under Files. Press SELECT there and choose "Save all to Streams".

To save your own list as a file, press SELECT under Streams and choose "Export all to .m3u". It makes `SlangPlayer.m3u` on the first SD card, which other players can also open. It never replaces an older export: the next one is called `SlangPlayer 2.m3u`. SlangPlayer for Android can import it too, with its groups.

## Groups

Streams can be sorted into groups. Choose "New group" in the menu under Streams, name it, and tick its streams with A. START saves it. "Move to a group" in a stream's menu does it for one stream. Removing a group keeps its streams.

## Favorites

Press R2 on the playing screen to make what is playing a favorite. Pressing it again takes it out. In the lists, "Add to Favorites" in the menu does the same for the selected song or stream. A small heart, half heart and half snake, marks favorites in the lists.

Favorite songs are at the top of the Library and of Files, and favorite streams at the top of Streams.

## Library

1. Under Files, select a folder with music and press X.
2. Press L1 to go to the Library. Songs are sorted by artist, album, genre and title.

Folders inside it are included. The Library checks for new and changed files each time the app starts, and "Scan for changes" in the menu does it at once. Names come from the tags in the files. Files without tags are named after the file and folder. No music files are ever changed, moved or deleted.

To take something out of the Library, select a song, album, artist or genre, press SELECT and choose "Take out". The files stay on the card, and later scans leave them out. "Put back songs" in the same menu undoes it. For a whole folder, select it under Folders.

X searches streams, playlists, artists, albums and songs, and shows what it finds while you type.

## Playlists

Under Library, open Playlists and choose "New playlist" in the menu. After you name it, tick its songs with A, and press START. "Add to a playlist" in the menu of a song works too, and "Add all to a playlist" in that of an album, artist or genre. A playlist's own menu renames or deletes it, and a song's menu moves the song up or down. The music files are never changed.

## Album art

The app shows the picture stored in a music file. If there is none, it looks in the same folder for a picture named `cover`, `folder`, `front`, `album`, `albumart` or `artwork`, or for a single picture with any name. JPEG, PNG and WebP work.

"Album art" in the menu changes how it looks:

- **From theme:** as the theme has it
- **Full picture:** the picture itself, in all its colors
- **Dot matrix:** large dots in the colors of the theme's text and background, like the screen of an old handheld
- **Pixels:** large dots in a few colors, like an old arcade machine

This is only how it is shown. The files stay as they are.

## Shuffle and repeat

These are for songs only, as stations play without an end. On the playing screen, the twin snakes stand for shuffle, and the snake that eats its tail for repeat. They are lit while they are on. A 1 inside the snake means that one song repeats. Pressing the left stick turns shuffle on or off, and pressing the right stick changes repeat: all, one or off.

Going right back to a song within 10 seconds returns to the place where you were.

## Visuals

L2 changes what moves while something plays: 10 or 31 bands, a level meter with a decibel scale, a waveform, two oscilloscopes, or nothing.

- **Oscilloscope:** a ring that opens out of the middle as the music gets louder, with the left and the right side in two colors. In silence there is nothing.
- **Oscilloscope XY:** two lines that mirror each other. The sound moves them across, and the difference between left and right moves them up and down, so a mono recording is a flat line.

Y shows only the visual, on the whole screen and without the text, the cover and the bars around it. All other buttons do what they do on the playing screen, SELECT still opens the menu, and B or Y goes back. "Full screen" in the menu does the same.

## Equalizer

Choose Equalizer in the menu. It has a preamp and 10 bands, and each band has its own level, frequency, width and type. The curve shows what they do together.

| Button | In the equalizer |
|---|---|
| D-pad | Left and right choose a band, up and down change its level |
| L1, R1 | Lower or higher frequency |
| L2, R2 | Narrower or wider |
| Y | Type: peak, low shelf or high shelf |
| X | Set the level back to 0 |
| START | Equalizer on or off |
| A | Presets, where you can also save your own |

If raised bands could distort loud music, the page says so. "Lower the preamp" among the presets takes care of it.

## Bluetooth headphones

While Bluetooth headphones or a Bluetooth speaker are connected, the Bluetooth sign is at the top of the screen, next to the clock. Pair and connect them in the settings of muOS. Headphones with a cable are not shown.

## Background

In the menu, choose Background. "Show" has these choices:

- **From theme:** the plain color or picture of the theme
- **Album art:** the cover of the song that is playing. Web streams have none, so they show the theme's background.
- **My picture:** open any picture under Files to use it. The app keeps its own copy.

Blur softens the picture, also one that comes with a theme. Fade is for album art and your own picture. It mixes in the theme's background color, so raise it if text is hard to read. "Move and zoom" makes the picture part of a theme of your own, where you choose what is seen of it.

## Themes

Choose Theme in the menu. Moving through the list shows each theme. There are ten built in: Snake, which is used at first, Midnight, Black, Paper, Amber Terminal, Pocket Green, Sunset, Forest, Frost and High Contrast.

### Making your own on the handheld

At the end of the list, choose "Make my own". It changes a copy, so the built-in themes stay as they are. You can set every color, the transparency of each part, the corners and a background picture, and a preview shows how it looks. START saves the theme.

"Transparency" and "Background picture" go straight there. L1 and R1 zoom the picture, the right stick moves it, and it can be blurred as much as you like.

"Save as a file" is there while one of your own themes is in use. It puts the theme into the `Themes` folder on the SD card, to pass on or to use on another device. "Copy the stock themes to the SD card" does that with the ten built-in ones.

### Making your own in a web browser

Buttons are a slow way to pick colors, while any web browser is a good place for it. That is what the Theme Maker is for. It shows a theme on a handheld and on a phone, and the same file works on both.

1. Download the Theme Maker from the [Releases page](https://github.com/SYZYGY92/SlangPlayer/releases) and open it in a web browser. It works without the internet.
2. Pick colors and transparency, and a background picture if you like, which can be moved, zoomed and blurred.
3. Save the theme, and copy the `.pstheme` file into a folder called `Themes` on the SD card (make the folder if there is none).
4. In SlangPlayer, open the menu and choose Theme. Every theme in that folder is in the list. Press A to use one.

You can also open a `.pstheme` file from any other folder under Files.

In the Theme list, X deletes a theme you added or made. Importing a theme with the same name replaces the older one.

## Controls

| Control | In the lists | While playing |
|---|---|---|
| D-pad or left stick | Up and down move, left and right switch tabs | Left and right skip 10 seconds, up and down skip 1 minute |
| A | Play or open | Pause |
| B | Back, or up a folder | Back to the list, or out of the full screen |
| X | Streams: add. Library: search. Files: add folder to Library | Stop, and clear the song and its cover |
| Y | Show what is playing | Only the visual, on the whole screen |
| L1, R1 | Switch between Streams, Library and Files | Previous and next |
| L2 | Page up | Next visual |
| R2 | Page down | Add to Favorites, or take out |
| Left stick, pressed | | Shuffle on or off |
| Right stick, pressed | | Repeat all, one or off |
| START | Pause | Pause |
| START, held for a second | Stop, and clear the song and its cover | Stop, and clear the song and its cover |
| SELECT | Menu | Menu |
| MENU | Quit | Quit |

The menu begins with what can be done with the selected line, or with what is playing. After that come shuffle, repeat, search, equalizer, visual, full screen, theme, background, album art, sleep timer and screen settings. "Stop and clear" is there too while a song is on the screen. About is at the end of it. The bottom of the screen shows what the main buttons do.

While sound plays, the screen turns off after 2 minutes to save the battery. Any button except volume lights it again. The time can be changed in the menu. While only the visual is on the screen, it stays on.

## Known limits

- Copy-protected (DRM) streams, and pages such as YouTube or Spotify, do not play. The address must be the stream itself.
- Web streams do not show art.
- Names in Chinese, Japanese and Korean show as boxes, because the font does not have those letters.

## Reporting a problem

Quit the app, then open `MUOS/application/SlangPlayer/data/launch.log`. It is replaced each time the app starts. It can contain stream addresses, so check it before sharing.

## Building

Run `python source/build.py`. It makes the `.muxapp` file and `Theme Maker.html`, which gets its built-in themes from `themes.json` and `snake.pstheme` in `source/SlangPlayer/streams`. SlangPlayer for Android has the same page. The logo and app icons are drawn by `source/logo.py`, and the snake signs in the app by `source/signs.py`. The version number is in `source/SlangPlayer/streams/__init__.py`.

## Credits

Developed by [SYZYGY92](https://github.com/SYZYGY92/SlangPlayer).

The font is DejaVu Sans, which is free to share ([license](source/SlangPlayer/fonts/LICENSE.txt)).

## License

SlangPlayer is under the [MIT License](LICENSE). The font has its own license, linked above.
