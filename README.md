# valorant_clips

[![tests](https://github.com/tony070201-source/valorant_clips/actions/workflows/tests.yml/badge.svg)](https://github.com/tony070201-source/valorant_clips/actions/workflows/tests.yml)

Finds your own kills in Valorant recordings and cuts them into highlight clips at original quality. Nothing is re-encoded, and the recordings are only read, never changed.

中文说明在[最后](#中文说明)。

## How it works

1. Read a picture every 0.25 to 0.6 seconds from the whole recording.
2. Find your own kills: the rows with a yellow outline in the kill feed, top right. A row stays for 4.75 seconds, moves up and may be hidden for a moment; it still counts once.
3. Split the kills into rounds. From the third kill of a round on, the game puts III, IV, V… beside your portrait, so the count checks itself. Where there is no number, the score at the top decides.
4. Pick the best round. A file name such as `4k`, `ace` or `1v4` says how many kills to look for.
5. Drop the quiet stretches and join the rest at keyframes, without re-encoding.
6. Read the finished clip once more and reject it if the picture is broken.

## Results

Measured on 160 real recordings, most of them 4K at 120 fps. 117 have a kill count in their file name, and that count is the answer key.

| Version | Change | Recordings read | Own kills found | Kill count matches the name |
| :-- | :-- | --: | --: | --: |
| `v0.1-baseline` | First script | 144 of 160 | 122 of 160 | 62 of 117 (53%) |
| `v1.1` | Reading and saving | 160 of 160 | 157 of 160 | 93 of 117 (79%) |
| `v1.2` | Recognising kills and rounds | 160 of 160 | 157 of 160 | 111 of 117 (95%) |

The three recordings still without kills have none to find: two show the game's replay viewer, which does not mark your own kills, and one has no kill in it. One of those replays is also among the six counts that differ. In the other five, the numbers the game shows agree with the program and not with the file name.

The same check runs on recordings without a telling name. In all 485 recordings the program finds 1,891 kills, and 379 rounds have at least one number from the game. The count agrees with it in 364. Thirteen of the others begin before the readable part of the recording, and two are from one deathmatch.

## What real recordings taught

- **ShadowPlay recordings can begin with damaged video.** 25 of 147 H.264 recordings do, for 54 seconds in the median case and 63 at worst. The recorder had already overwritten that part with newer video, so each packet holds pieces of other frames, and a decoder that starts there may stop for good. The few pictures that still decode show the game about 100 seconds later. The damage shows in the packet headers, so it is found and skipped without decoding.
- **A decoder can stop early without failing.** The first version accepted any result with at least one picture and lost the rest of the recording. Now the keyframes listed in the file are the checklist.
- **AV1 needs the GPU here.** The bundled Windows ffmpeg has no dav1d, and its CPU decoder returned nothing when asked for keyframes only. The GPU reads 600 keyframes in about 5 seconds.
- **A kill notice is easier to follow by its place than by its picture.** Its left edge stays within two pixels for as long as it is on screen. Names and portraits look different once a statistics overlay covers them.
- **An assist looks almost like a kill.** Your portrait is there with a yellow frame, but the frame is half as high. Checking that both halves of the row are yellow separates the two completely.
- **Recordings can contain recordings.** Watching an earlier clip in the overlay shows its kill feed again, smaller. A real notice always touches the right edge of the screen.
- **`-max_error_rate` does not help.** It only changes ffmpeg's exit code. On a file with 92% of its packets damaged, ffmpeg returned the same 50 pictures with and without it.
- **Google Drive opens every new file in a synced folder at once**, subfolders included. Windows then refuses to rename it (`WinError 32`). Temporary files therefore go next to the recordings folder, not inside it.

## Use

On Windows, double-click `make-highlights.bat`. It finds Python by itself and downloads ffmpeg on the first run. Or:

```bash
python valorant_highlights.py [recordings folder] [--named | --all | --scan]
```

| Option | Does |
| :-- | :-- |
| `--named` | Cut only recordings you have renamed |
| `--all` | Also cut recordings that still have their automatic name, if a round has three kills or more |
| `--scan` | Cut nothing; store a small data file per recording, to improve recognition without reading the originals again |

Clips go to `Highlights` inside the recordings folder, with a contact sheet per clip and `report.csv` in `Highlights/_check`.

To set the folder once, copy `local_config.example.json` to `local_config.json`. That file stays on your computer. `skip_words` lists words in file names that should be left alone, such as recordings of friends.

## Tests

```bash
python -m pytest
```

The tests draw their own recordings, including damaged ones, so the repository holds no game footage. They run on Windows and Linux for every push.

## Code

| File | Part |
| :-- | :-- |
| `clipper/reader.py` | Read a recording completely and say what could not be read |
| `clipper/killfeed.py` | Recognise your own kills and read the number beside them |
| `clipper/shapes.txt` | The shapes of those numbers, as readable text |
| `clipper/rounds.py` | Split kills into rounds and choose one |
| `clipper/cutter.py` | Choose cut points, cut, make the contact sheet |
| `clipper/files.py` | Find recordings; save safely while other programs hold files |
| `clipper/highlights.py` | One recording from start to finish |
| `clipper/scan.py` | The read-only scan |

## 中文说明

从 Valorant 录像里找出你自己的击杀，按原画质剪成高光。不重新编码，原片只读。

- 双击 `make-highlights.bat` 开始剪，成品在录像文件夹的 `Highlights` 里。
- 双击 `scan-recordings.bat` 只扫描，不剪。
- 把 `local_config.example.json` 复制成 `local_config.json`，可以设置录像文件夹，以及哪些名字的录像不剪。
