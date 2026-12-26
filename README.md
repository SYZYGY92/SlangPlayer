# SlangPlayer

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="logo/slangplayer_dark.png">
  <img src="logo/slangplayer_light.png" alt="SlangPlayer. The S is a green snake whose tail ends in a headphone plug." width="600">
</picture>

A small audio player for Anbernic handhelds running muOS (MustardOS). It plays web streams from addresses you enter, and music files on the SD cards, with a music library, album art and themes. It is designed for the RG35XX Pro and its 640x480 screen.

Current version: 0.3.3

## What it plays

- **Playlists and live streams:** .m3u, .m3u8, .pls and .hls
- **Audio:** .mp3, .aac, .m4a, .ogg, .opus, .flac, .wav, .wma, .aiff and others
- **Video files, sound only:** .mp4, .mkv, .webm, .mov

It uses the mpv player that comes with muOS.

## Installing

1. Download `SlangPlayer_0.3.3.muxapp` from the [Releases page](https://github.com/SYZYGY92/SlangPlayer/releases) and copy it into the `ARCHIVE` folder on the SD card.
2. Install it from Archive Manager on the handheld.
3. Open SlangPlayer from Applications.

To update, install the newer `.muxapp` over the old one. Your streams, library, themes and settings are in the app's `data` folder, which is not part of the package.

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

To save your own list as a file, press SELECT under Streams and choose "Export all to .m3u". It makes `SlangPlayer.m3u` on the first SD card, which other players can also open. It never replaces an older export: the next one is called `SlangPlayer 2.m3u`.

## Library

1. Under Files, select a folder with music and press X.
2. Press L1 to go to the Library. Songs are sorted by artist, album, genre and title.

Folders inside it are included. The Library checks for new and changed files each time the app starts, and "Scan for changes" in the menu does it at once. Names come from the tags in the files. Files without tags are named after the file and folder. No music files are ever changed, moved or deleted.

To take something out of the Library, select a song, album, artist or genre, press SELECT and choose "Take out". The files stay on the card, and later scans leave them out. "Put back songs" in the same menu undoes it. For a whole folder, select it under Folders.

## Album art

The app shows the picture stored in a music file. If there is none, it looks in the same folder for a picture named `cover`, `folder`, `front`, `album`, `albumart` or `artwork`, or for a single picture with any name. JPEG, PNG and WebP work.

## Background

In the menu, choose Background:

- **From theme:** the plain color or picture of the theme
- **Album art:** the cover of the song that is playing. Web streams have none, so they show the theme's background.
- **My picture:** open any picture under Files to use it. The app keeps its own copy.

Blur softens the picture, also one that comes with a theme. Fade is for album art and your own picture. It mixes in the theme's background color, so raise it if text is hard to read.

## Themes

Choose Theme in the menu. Moving through the list shows each theme. There are ten built in: Snake, which is used at first, Midnight, Black, Paper, Amber Terminal, Pocket Green, Sunset, Forest, Frost and High Contrast.

To make your own:

1. Download the Theme Maker from the [Releases page](https://github.com/SYZYGY92/SlangPlayer/releases) and open it in a web browser on a computer. It works without the internet.
2. Pick colors, and a background picture if you like. The preview shows how it will look.
3. Save the theme, and copy the `.pstheme` file into a folder called `Themes` on the SD card (make the folder if there is none).
4. In SlangPlayer, open the menu and choose Theme. Every theme in that folder is in the list. Press A to use one.

You can also open a `.pstheme` file from any other folder under Files.

In the Theme list, X deletes a theme you added. Importing a theme with the same name replaces the older one.

## Controls

| Control | In the lists | While playing |
|---|---|---|
| D-pad or left stick | Move | Left and right skip 10 seconds, up and down skip 1 minute |
| A | Play or open | Pause |
| B | Back, or up a folder | Back to the list |
| X | Streams: add. Library: search. Files: add folder to Library | Stop, and clear the song and its cover |
| Y | Show what is playing | Back to the list |
| L1, R1 | Switch between Streams, Library and Files | Previous and next |
| L2, R2 | Page up and down | Change the visual |
| START | Pause | Pause |
| SELECT | Menu | Menu |
| MENU | Quit | Quit |

The menu has rename, change address, reorder, delete, shuffle, repeat, theme, background, visual, sleep timer and screen settings. "Stop and clear" is there too while a song is on the screen. About is at the end of it.

While sound plays, the screen turns off after 2 minutes to save the battery. Any button except volume lights it again. The time can be changed in the menu.

## Known limits

- Copy-protected (DRM) streams, and pages such as YouTube or Spotify, do not play. The address must be the stream itself.
- Tags in .wma files are not read, so those songs are named after the file.
- Web streams do not show art.
- Names in Chinese, Japanese and Korean show as boxes, because the font does not have those letters.

## Reporting a problem

Quit the app, then open `MUOS/application/SlangPlayer/data/launch.log`. It is replaced each time the app starts. It can contain stream addresses, so check it before sharing.

## Building

Run `python source/build.py`. It makes the `.muxapp` file and `Theme Maker.html`, which gets its built-in themes from `themes.json` and `snake.pstheme` in `source/SlangPlayer/streams`. The logo and app icons are drawn by `source/logo.py`. The version number is in `source/SlangPlayer/streams/__init__.py`.

## Credits

Developed by [SYZYGY92](https://github.com/SYZYGY92/SlangPlayer).

The font is DejaVu Sans, which is free to share ([license](source/SlangPlayer/fonts/LICENSE.txt)).

## License

SlangPlayer is under the [MIT License](LICENSE). The font has its own license, linked above.
