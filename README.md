# valorant_clips

[![tests](https://github.com/tony070201-source/valorant_clips/actions/workflows/tests.yml/badge.svg)](https://github.com/tony070201-source/valorant_clips/actions/workflows/tests.yml)

Finds your own kills in Valorant recordings and cuts them into highlight clips at original quality. Nothing is re-encoded, and the recordings are only read, never changed.

中文说明在[最后](#中文说明)。

## How it works

1. Read a picture every 0.25 to 0.6 seconds from the whole recording, and the two seconds around each kill at 60 per second. This happens once per recording; the result is kept in a small file, so new timing or new rules never mean reading the originals again.
2. Find your own kills: the rows with a yellow outline in the kill feed, top right. A row stays for 4.75 seconds, moves up and may be hidden for a moment; it still counts once.
3. Split the kills into rounds. From the third kill of a round on, the game puts III, IV, V… beside your portrait, so the count checks itself. Where there is no number, the score at the top decides.
4. Choose what to cut. For a recording you renamed, words such as `4k`, `ace` or `1v4` say how many kills to look for. A recording that still has its automatic name is searched for [highlights](#highlights-in-recordings-without-a-name).
5. Keep 6 seconds before each kill, 5.5 after it and 6 after the last one. Kills up to 10 seconds apart stay connected, so a fight feels continuous; if they are further apart, the middle is cut out. A clip of a single kill takes 5 seconds.
6. Join the pieces at keyframes, without re-encoding, then read the finished clip once more. It gets its name only if the picture is whole and no piece has lost its end.

## Highlights in recordings without a name

| Highlight | Rule | In my 344 recordings |
| :-- | :-- | :-- |
| Four kills or more | in one round | 126 rounds |
| Three kills | in one round with something special in it: two kills within 2 seconds, three within 10, a kill [against the odds](#against-the-odds), a headshot with the Marshal or a pistol, or any of the highlights below | 114 of 117 rounds |
| Flick | the view turns 20° or more in the third of a second before the shot, at a speed that covers 20° in a tenth of a second. From 10° on it counts if one or two bullets were enough | 41 kills |
| One tap | one bullet and a headshot; shotguns, knives and sniper rifles other than the Marshal do not count | 80 kills |
| Spray transfer | the second enemy falls before the trigger is released | 7 times |
| Two with one bullet | | twice |
| Hard sniper kill | 50 points or more, see below | 37 of 81 kills |

The first two rows are cut as a whole. The rows after them count only kills outside those rounds.

File names help to check these rules too. Of the 31 recordings I had named `1tap`, 30 contain one by this rule, and the last one is a kill with the knife. The word `flick` is more a matter of taste: in the 33 recordings named that way the largest turn is anywhere between 2° and 74°, and half of them stay below 16°. The size is therefore a setting.

Looking at the pictures of each kill, all 24 one taps drawn at random and 34 of the 35 large flicks were right. In the wrong one somebody ran past right in front of the camera, which looks like a turn.

### Against the odds

A kill counts as made against the odds if more enemies than players of the own side were alive just before it. Four against five does not count: one player down is ordinary at the start of a round.

The portraits beside the score show who is alive. They fill up from the middle outwards and disappear when somebody falls, so it is enough to find the last place that has one. A portrait is full of detail and has a health bar below it, an empty place is a smooth strip of colour. The pictures of a third of a second are averaged first: that blurs the scenery behind the strip and leaves the portraits sharp. To choose the threshold I looked at the pictures of about 100 of the least certain among 1,824 kills. Until then the rim of a sniper scope and bright edges in the scenery had sometimes been taken for a player.

### How hard was a sniper kill?

A flick through a scope is easy, so the angle alone says little. A sniper kill gets points for several things at once:

| | Points |
| :-- | :-- |
| Time the enemy had been visible | 40 at 0.2 seconds or less, falling to 0 at 0.6 |
| How far the crosshair travelled in that time | 0 at 3°, rising to 40 at 30°; less if he had been in view for more than half a second |
| How fast he moved | 0 at 10° per second, rising to 20 at 60° |
| How small he was | 10 at 2° wide, none from 6° |
| Blinded by a flash or inside smoke during the last second | 20 |
| Not visible at all when the shot was fired, behind a wall or smoke | 100 in total |

Degrees are measured on the screen, so a person looks larger and faster through the scope. To find out when he came into view, the program starts at the shot, where he is on the crosshair, and follows his red outline backwards picture by picture. The turn of the view is known, so it knows where to look next.

I looked at the pictures of 74 single sniper kills. For 67 of them the moment he came into view is right within a tenth of a second. Most of the others go wrong while I was still scoping in: he had been in view before, but without the zoom his outline is only a pixel or two wide.

## Results

Measured on 160 real recordings, most of them 4K at 120 fps. 117 have a kill count in their file name, and that count is the answer key.

| Version | Change | Recordings read | Own kills found | Kill count matches the name |
| :-- | :-- | --: | --: | --: |
| `v0.1-baseline` | First script | 144 of 160 | 122 of 160 | 62 of 117 (53%) |
| `v1.1` | Reading and saving | 160 of 160 | 157 of 160 | 93 of 117 (79%) |
| `v1.2` | Recognising kills and rounds | 160 of 160 | 157 of 160 | 111 of 117 (95%) |

Version 1.3 adds recordings without a name and leaves these numbers as they are.

The three recordings still without kills have none to find: two show the game's replay viewer, which does not mark your own kills, and one has no kill in it. One of those replays is also among the six counts that differ. In the other five, the numbers the game shows agree with the program and not with the file name.

The same check runs on recordings without a telling name. In all 485 recordings the program finds 1,891 kills, and 379 rounds have at least one number from the game. The count agrees with it in 364. Thirteen of the others begin before the readable part of the recording, and two are from one deathmatch.

## What real recordings taught

- **ShadowPlay recordings can begin with damaged video.** 25 of 147 H.264 recordings do, for 54 seconds in the median case and 63 at worst. The recorder had already overwritten that part with newer video, so each packet holds pieces of other frames, and a decoder that starts there may stop for good. The few pictures that still decode show the game about 100 seconds later. The damage shows in the packet headers, so it is found and skipped without decoding.
- **A decoder can stop early without failing.** The first version accepted any result with at least one picture and lost the rest of the recording. Now the keyframes listed in the file are the checklist.
- **AV1 needs the GPU here.** The bundled Windows ffmpeg has no dav1d, and its CPU decoder returned nothing when asked for keyframes only. The GPU reads 600 keyframes in about 5 seconds.
- **A kill notice is easier to follow by its place than by its picture.** Its left edge stays within two pixels for as long as it is on screen. Names and portraits look different once a statistics overlay covers them.
- **Turning the view is easy to measure once the picture is unrolled.** Valorant's horizontal view is fixed at 103°. Projected onto a cylinder, a turn becomes a plain shift, and comparing two pictures gives it to a fraction of a degree without recognising anything in them.
- **Red alone does not make an enemy.** Orange walls, red flags and the scope of some weapon skins are red too, and the first version followed them happily. An outline is a thin line in a pure red; filled areas and orange go first, and so does whatever stays in place while the view turns.
- **Picture and sound of the same moment lie up to a second apart in the file.** ffmpeg stopped reading a piece at the first packet beyond its end, whichever track that belonged to, so the other track lost its last part. Three of four joins froze for a quarter of a second, and some clips ended 0.9 seconds early. The program now reads two seconds further and drops what lies outside the piece.
- **An assist looks almost like a kill.** Your portrait is there with a yellow frame, but the frame is half as high. Checking that both halves of the row are yellow separates the two completely.
- **Recordings can contain recordings.** Watching an earlier clip in the overlay shows its kill feed again, smaller. A real notice always touches the right edge of the screen.
- **`-max_error_rate` does not help.** It only changes ffmpeg's exit code. On a file with 92% of its packets damaged, ffmpeg returned the same 50 pictures with and without it.
- **Google Drive opens every new file in a synced folder at once**, subfolders included. Windows then refuses to rename it (`WinError 32`). Temporary files therefore go next to the recordings folder, not inside it.

## Use

On Windows, double-click `make-highlights.bat`. It finds Python by itself, downloads ffmpeg on the first run and asks what to cut. It then looks at every recording, says how much it will cut and whether that fits on the disk, and starts. Closing the window is safe; the next start goes on where it stopped and tries failed recordings again. To cut a single recording, drop its file on `make-highlights.bat`. Or:

```bash
python valorant_highlights.py [recordings folder or one recording] [--named | --all | --scan] [--dry-run]
```

| Option | Does |
| :-- | :-- |
| `--named` | Cut only recordings you have renamed |
| `--all` | Also look for highlights in recordings that still have their automatic name |
| `--scan` | Cut nothing; keep the small pictures too (about 12 MB per recording), to improve recognition later without reading the originals again |
| `--dry-run` | Cut nothing; write what would be cut, and how large it is, to `_scan/plan.csv` |

Clips go to `Highlights` inside the recordings folder, with a contact sheet per clip and `report.csv` in `Highlights/_check`. A clip that exists is never replaced; delete it to have it cut again.

### Settings

Copy `local_config.example.json` to `local_config.json`. That file stays on your computer.

| Setting | Meaning |
| :-- | :-- |
| `captures` | The recordings folder |
| `more_captures` | Further folders with recordings. Their clips go to the same place |
| `output` | Where clips go: a name inside the recordings folder, or a full path. If a cloud service syncs that folder, a full path elsewhere keeps the clips out of it |
| `store` | Where recognition results are kept |
| `skip_words` | Recordings with these words in their name are left alone, such as those of friends. A date and time leaves out a single recording |
| `timing` | Seconds before a kill, after it and after the last one; `join` is how far apart two kills may be and still stay connected; `short_before` and `short_after` are for clips of one kill |
| `plain_3k` | Whether three ordinary kills in a round are cut as well |
| `flick_degrees`, `small_flick_degrees` | How far a flick must turn, and how far if one or two bullets were enough |
| `one_tap` | Whether one taps are cut |
| `snipe_points` | How many points a sniper kill needs; 0 cuts all of them, 999 none |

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
| `clipper/shapes.txt` | Numbers, weapons and symbols of the game, as readable text |
| `clipper/rounds.py` | Split kills into rounds |
| `clipper/moves.py` | Count the bullets and measure how far the view turned |
| `clipper/enemy.py` | Follow the enemy back from a sniper shot |
| `clipper/alive.py` | Count who is still alive on each side |
| `clipper/pick.py` | Choose the highlights |
| `clipper/scan.py` | Read a recording once and keep the result |
| `clipper/cutter.py` | Choose cut points, cut, make the contact sheet |
| `clipper/highlights.py` | One recording from start to finish |
| `clipper/files.py` | Settings; find recordings; save safely while other programs hold files |
| `clipper/cli.py` | Work through all recordings with several processes |

## 中文说明

从 Valorant 录像里找出你自己的击杀，按原画质剪成高光。不重新编码，原片只读。

- 双击 `make-highlights.bat`，按窗口里的提示选要剪哪些。想停就直接关掉，下次双击会接着做，出过错的也会再试。
- 只想剪一个录像：把它的文件拖到 `make-highlights.bat` 上。
- 改过名的录像：名字里写 `4k`、`ace`、`1v4`，就找够数的那一回合；没写几杀就剪最后有击杀的那一回合。
- 没改过名的录像：一回合 4 杀以上都剪；3 杀的要有亮点才剪：甩枪、连续击杀、扫射转移、一枪爆头、难打的狙、小狙或手枪的爆头，或者是以少打多（1 打 3、3 打 4 都算，4 打 5 不算）；单独一杀的看甩枪、一枪爆头和难打的狙，只留 5 秒。
- 狙击枪开了镜甩枪不难，所以按难度打分：敌人露头多久、跑多快、准星追了多远、看起来多小、之前有没有被闪或者在烟里。50 分以上才剪。
- 每次击杀前留 6 秒、后留 5.5 秒，最后一杀后留 6 秒。两杀隔 10 秒以内一直连着，隔得更久就把中间剪掉。
- 成品在录像文件夹的 `Highlights` 里，截图和清单在里面的 `_check`。已经有的成品不会被覆盖，想重剪就先删掉它。
- 把 `local_config.example.json` 复制成 `local_config.json`，可以改录像文件夹（可以有好几个）、成品放哪儿、留几秒、甩多少度才算甩枪、狙要多少分、哪些名字的录像不剪。
