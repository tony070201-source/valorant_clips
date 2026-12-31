# valorant_clips

[![tests](https://github.com/tony070201-source/valorant_clips/actions/workflows/tests.yml/badge.svg)](https://github.com/tony070201-source/valorant_clips/actions/workflows/tests.yml)

Finds your own kills in Valorant recordings and cuts them into highlight clips at original quality. The picture is never re-encoded, and of the sound less than a second, where [a cut](#between-two-fights) or [the end](#the-end-of-a-clip) stays loud. The recordings are only read, never changed.

中文说明在[最后](#中文说明)。

## How it works

1. Read a picture every 0.25 to 0.6 seconds from the whole recording, and the two seconds around each kill at 60 per second. This happens once per recording; the result is kept in a small file, so new timing or new rules never mean reading the originals again. From the sound it keeps how loud it is in every tenth of a second, and when somebody [is talking](#hearing-speech).
2. Find your own kills: the rows with a yellow outline in the kill feed, top right. A row stays for 4.75 seconds, moves up and may be hidden for a moment; it still counts once.
3. Split the kills into rounds. From the third kill of a round on, the game puts III, IV, V… beside your portrait, so the count checks itself. Where there is no number, the [score](#reading-the-score) at the top decides.
4. Choose what to cut. For a recording you renamed, words such as `4k`, `ace` or `1v4` say how many kills to look for. Two numbers, as in `4k+2k`, speak of two rounds, and each becomes a clip of its own. A recording that still has its automatic name is searched for [highlights](#highlights-in-recordings-without-a-name), and every round that has some becomes a clip of its own.
5. Keep 6 seconds before each kill and 5.5 after it. After the last one the clip goes on until [the next round begins](#the-end-of-a-clip). Kills up to 10 seconds apart stay connected, so a fight feels continuous; if they are further apart, the [walking between them](#between-two-fights) is cut out at a calm moment. A clip of [a single kill](#a-single-kill) takes 6 seconds. Some things [stay in one piece](#what-stays-in-one-piece) for longer.
6. Join the pieces at keyframes, without re-encoding, and fade the sound where a join or the end is still loud. Then read the finished clip once more. It gets its name only if the picture is whole and no piece has lost its end.

## Highlights in recordings without a name

| Highlight | Rule | Found in my 336 recordings | Cut |
| :-- | :-- | --: | --: |
| Four kills or more | in one round | 121 | 121 |
| Three kills | in one round with something special in it: two kills within 2 seconds, three within 10, a kill [against the odds](#against-the-odds), a headshot with the Marshal or a pistol, or any of the highlights below | 111 of 112 | 111 |
| Clutch | the last one alive kills at least two of two or more, or wins the round with a single kill. Rounds with three kills or more are counted above | 30 | 30 |
| Flick | the view turns 20° or more in the third of a second before the shot, at a speed that covers 20° in a tenth of a second. From 10° on it counts if one or two bullets were enough | 32 | 19 |
| One tap | one bullet and a headshot; shotguns, knives and sniper rifles other than the Marshal do not count | 62 | 35 |
| Spray transfer | the second enemy falls before the trigger is released | 6 | 6 |
| Two with one bullet | | 2 | 2 |
| Hard sniper kill | 50 points or more, see below | 34 of 61 | 27 |

The first three rows are cut as a whole. The rows after them count only kills outside those rounds.

A recording like this is the last few minutes before I pressed save, so the reason for saving it is usually in its last round, and the rounds before are only there by chance. The single moments of an earlier round are therefore left out if a later round has something to cut. That is most of the difference between the last two columns; `leftovers` keeps them all. Rounds that are cut as a whole are kept wherever they are. Different rounds are never joined into one clip: 18 of my recordings gave two clips and one gave three.

In modes without rounds, such as deathmatch, several kills in a row are ordinary. Only the single moments count there, the rows from *Flick* on, and of those only the last one: it is why the recording was saved, and the ones before are there by chance. `leftovers` keeps them all. The same holds for a recording you renamed, unless its name says how many kills to look for. If it has no such moment at all, its last kills are cut, as in any other renamed recording.

If a script has given many of your recordings a name, list them in `_scan/names.csv`: a heading, then a line for each with the old name and the new one. You did not choose these names, so the recordings are searched like those with an automatic name. Change such a name yourself, and the recording counts as renamed. The results in `_scan` have the names of the recordings; rename both, and nothing has to be read again. A clip that exists under the old name is not known under the new one, so rename it as well.

File names help to check these rules too. Of the 31 recordings I had named `1tap`, 30 contain one by this rule, and the last one is a kill with the knife. The word `flick` is more a matter of taste: in the 33 recordings named that way the largest turn is anywhere between 2° and 74°, and half of them stay below 16°. The size is therefore a setting.

Looking at the pictures of each kill, all 24 one taps drawn at random and 34 of the 35 large flicks were right. In the wrong one somebody ran past right in front of the camera, which looks like a turn.

### Between two fights

After a kill the clip stays until 2 seconds after the last shot, which is also when the kill's own banner has gone, and it comes back 2 seconds before the first shot of the next fight. Shots less than 2 seconds apart belong to one fight, and a fight is shown to its end. Before this rule the clip always stayed for 5.5 seconds and came back 6 seconds before the next kill, and much of that was walking.

The bullets left are read in every small picture, about four times a second. A smaller number than in the picture before means shots, unless the spare bullets beside it changed too: then it is another gun. The shots that killed are read from the 60 pictures a second around each kill. For 1,542 of the 1,570 kills in my clips the shots are known; the others were made with a knife or an ability, or the number was hidden. Around those the old 5.5 and 6 seconds are kept, because the program cannot tell when the fight began. To see whether anything is lost, I compared my health at the beginning and the end of the 269 stretches this leaves out: it fell in one of them.

If no more than 6 seconds could go, nothing is cut: a jump that short looks like a fault in the recording. Two kills only a little further apart also stay connected if there were more shots between them. In longer gaps such shots are left out. In 46 of the 53 gaps that have some my health did not fall: most of them go into smoke.

The cut itself waits for a calm moment, so that no sentence and no ability breaks off in the middle. For this the clip may stay up to 3.5 seconds longer, and come back up to 3.5 seconds earlier. Of the keyframes in that time the program takes the pair with the least to be heard in the 0.3 seconds beside the cut, outside of any ability and not in the middle of [a sentence](#hearing-speech); one more second of walking has to make it at least 3 dB quieter. Where something has to break off, an ability or a sentence counts like 30 dB, and a reload like 10. If no moment is calm and not much would go, nothing is cut, unless I died in between: then it only shows how I wait to come back. Loudness is measured against the loud moments of the same recording. Abilities are seen in two places. In the four bars at the bottom of the screen, a part of one turns from green to grey when the ability is used. And the list of weapons on the right appears for a few seconds whenever something else is taken in hand: if nothing in it is lit, the hands are busy with an ability, with planting or with defusing. An ultimate that is held like a weapon, Jett's knives or Neon's, counts from when it is drawn until it is put away. A reload counts as well, from 1.75 seconds before the number of bullets goes up. Without this rule 157 of the 186 cuts in my clips broke off an ability, a reload, a sentence or a sound louder than −15 dB. With it 51 of 173 do.

Of those, 40 are still louder than −15 dB on one side. There the sound goes down within 0.4 seconds and comes up again within 0.25, so that it does not break off like a fault. For this the 30 or so packets of sound around the join, 1,024 samples each, are decoded, turned down and encoded again. Each new packet is made exactly as long as the old one, with the padding that AAC has for this, and written into its place. Everything else in the file stays as it is: the picture, the rest of the sound and all times.

### A single kill

A clip of a single kill shows 3 seconds before it and 3 after it.

### The end of a clip

If you are alive at the end of the round, you see all of it. The clip goes on to the last picture before [the next round begins](#reading-the-clock), which is usually 7 seconds after the round was decided. After the last round of a game that is when VICTORY or DEFEAT has gone. If the round is not decided within 15 seconds of the last kill, the clip stops 6 seconds after that kill.

If somebody [is talking](#hearing-speech) when a clip is about to stop, it waits up to 5 seconds for the end of the sentence, even if this shows some of the next round. At least a second of that is shown then, even if it takes more than the 5 seconds, because a shorter glimpse looks like a fault; only a recording that ends sooner can cut it short. If somebody is talking again at the end of that second, the clip waits for them as well, but if they talk on and on it stops where the first one finished, so that no finished sentence is cut. When the last word is over just as the next round begins, nothing of that round is shown. In my clips somebody is waited for 107 times in 503, for 1.4 seconds in the median case. Whoever still talks after 5 seconds is not waited for: the clip stops at a quiet moment in the second half of that time.

A clip does not stop in the middle of a gunfight either. If it is louder than −6 dB at that moment, it goes on until the sound has dropped to −12 dB and nobody is halfway through a sentence, again for up to 5 seconds. In both cases the sooner it stops the better: one more second has to make it at least 3 dB quieter. Here, too, at least a second of the next round is shown or nothing of it. 41 clips go on like this, for 1.9 seconds in the median case. If it never gets that quiet, or if the loud thing was somebody who has just finished a sentence, the clip stops where it would have.

After your own death nothing is waited for: the clip stops [3.5 seconds later](#what-stays-in-one-piece).

A clip that is still louder than −15 dB when it stops fades out in its last 0.4 seconds, in the same way as [a loud join](#between-two-fights). 232 of the 503 do.

### Hearing speech

A voice is a stack of evenly spaced lines in the spectrum, 80 to 400 Hz apart, and the stack moves up and down while somebody talks. Shots and steps have no lines. A hum, a beep or the sound of an ability has lines too, but they stay where they are, so whatever has not moved for a second is taken out first. When shots cover the upper lines, those below 1,500 Hz are enough. Words less than half a second apart belong to one sentence, even if somebody else goes on.

The agents and the announcer speak as well, and the program does not tell them from teammates. At the beginning of nearly every round an agent says a line, and a clip that waits for a teammate may wait for that line too. An earlier version took words in the first second of a round for that line and stopped before them, but some of them were a teammate who had only taken a breath, and the clip broke off in the middle of what they said. Waiting for both makes 40 clips longer, by 1.5 seconds in the median case. In my recordings somebody talks 26% of the time, and half of the sentences take about a second or less. I compared this with the spectrograms of 24 places drawn at random. The first version looked only for a pitch, and took hums and steps for talking in half of a recording.

### What stays in one piece

- **A clutch.** While you are the last one alive there is something to see even when nobody falls, so kills up to 20 seconds apart stay connected, and so does the rest of the round if it is decided that soon after the last kill. If you were alone from the first of the two kills on and held one place all the while, 25 seconds are fine too. The name of the place above the minimap tells: it has to look the same in at least 80% of the pictures between the two kills in which it can be read. How much may differ goes by the height of the letters, because they shrink with the minimap, and then *A Site* and *B Site* are nearly alike. In my recordings 15 waits lie between 20 and 25 seconds, and 4 of them are like this; in the others I was on the move, or a teammate was still alive at the first of the two kills.
- **An ultimate that is a weapon**: Jett's knives, Neon's beam and Chamber's rifle. If one of the kills was made with it, the whole time it was in your hand is kept. The corner with the bullets shows it: the knives and the beam have a symbol of their own there, and Chamber's rifle never has bullets in reserve. Putting it away for less than 10 seconds does not end it. A long walk before the first kill is left out, though: if the ultimate came out more than 10 seconds before it, the clip begins 6 seconds before the kill, like any other, or when the ultimate came out once more in those 10 seconds.
- **Coming back to life.** With an ultimate like Clove's you can be killed, come back and kill somebody. Such a kill begins with your own death: the clip shows the 6 seconds before it, or 3 if this is its only kill, so you see how you died and how you came back. After a cut it may also come back 2 seconds before the first shot of the fight in which you die. This holds for the first kill with a gun within 14.8 seconds of the death; an ability can still kill somebody when you are dead for good. Clove's ultimate gives you 10 seconds to earn your life back, but they begin only when you are on your feet again: in the 11 cases in which I could read the countdown, it ran out 12.2 to 14.6 seconds after the death. I found 14 such kills, 3.6 to 11.4 seconds after the death. If it takes longer, a teammate most likely brought you back after a wait, and the clip begins before the kill as usual.

If you die after the last kill, the clip ends 3.5 seconds later. From then on it would only show a teammate's view, so it makes no difference whether the round is still won. Only a win within 4 seconds of that kill is shown to its end. In the kill feed your own death is the mirror image of a kill: red on the left, your portrait with its yellow frame on the right. A ring where the colours meet means that you fell during an ultimate that brings you back, which does not count.

### Reading the score

The end of a round matters for all of this: it separates the rounds, says how long to wait after the last kill, and whether a clutch was won. The first way of finding it compared the score before and after and took every difference for the end of a round. In 504 recordings it found 1,304 differences, and 470 of them were a flash, smoke or the scoreboard in front of the numbers. They made some clips up to 12 seconds too long. It also missed 28 of the 31 times that the step from 12 to 13 won the match, because those two look so much alike.

Now the program reads the two numbers. A round ends when one of them goes up by exactly one. Of the steps it reads in those recordings, 846 are of that kind and 9 are not, and no two ends are closer than 34 seconds. Deathmatch and other modes without rounds have no such numbers, which is also how the program knows them.

### Reading the clock

A round that is decided goes on for a few seconds, and then everybody is back at the start from one picture to the next. The clock at the top tells when: before a round it counts down from 0:29, and from 0:44 after 12 rounds, when the sides change, or after 24, when overtime begins. From there the program goes back to the picture in which everything changed. Of the 743 times that a round follows in my recordings it found 683 like this, nearly all of them between 6 and 7 seconds after the decision. In 41 others the new clock could not be read, but the change of the whole picture was clear enough. Such a change does not count if the clock of the old round goes on after it; a number that is read only once is a mistake. For the remaining 19 it takes 6.5 seconds.

The clock also corrects the score. Sometimes the numbers are hidden while the round ends, and when they appear again the clock already counts down to the next one. This moved the end of 44 rounds to an earlier time, by up to 25 seconds.

If I opened the menu or another window before the next round began, the clip stops before that. The score and the clock are hidden then, and the picture changes all at once and hardly moves from there on. This happened after 29 of the rounds. Coming back is a change of the whole picture too. If the clock says that the next round had already begun by then, that is not taken for its beginning.

### The same moment twice

Pressing save again a few seconds later, or running two recorders, leaves several recordings of one moment. Only the newest is cut, or the one you renamed. Two recordings are the same if every kill in the time both cover is the same one, down to the length of the names in the kill feed, and if the times the files were saved agree with that. An older one stays if it shows a kill that the newer clip leaves out, such as a flick in what is only an earlier round of the newer recording. In my recordings this found 8 spare ones, with no wrong pair.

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

The same check runs on recordings without a telling name. In all 510 recordings the program finds 1,954 kills, and 397 rounds have at least one number from the game. The count agrees with it in 382. Thirteen of the others begin before the readable part of the recording, and two are from one deathmatch.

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
| `--scan` | Cut nothing; keep the small pictures too (about 12 MB per recording), to improve recognition later without reading the whole originals again |
| `--dry-run` | Cut nothing; write what would be cut, and how large it is, to `_scan/plan.csv` |

Clips go to `Highlights` inside the recordings folder, with a contact sheet per clip and `report.csv` in `Highlights/_check`. If a recording gives several, their names say so: `… (1 of 2) - 3k.mp4` and `… (2 of 2) - 1tap.mp4`. A clip that exists is never replaced; delete it to have it cut again. It may lie in any folder inside `Highlights`, so you can sort clips by hand, or let the program do it.

### Folders by account and kills

With `"folders": ["account", "kills"]` every clip goes into a folder for the account it was played on, and inside that into one for its number of kills: `5杀`, `4杀` and so on. The other way round, or only one of the two, works as well. If a renamed recording gives one clip and its name speaks of more kills than were found, the folder follows the name, because the game sometimes counts the last one as an assist. If the name has several numbers, as in `almost ace 4k`, it is the smallest one that is enough.

Your own name in the kill feed tells the account. The program does not read it but compares pictures. The name has the same place in each of your rows, so the middle value of all rows in a recording keeps its white letters, and the game behind them fades away. This small picture is compared with those of the names seen before. I checked this with 487 recordings, every one against every other: the likeness of two pictures was at least 0.60 for the same name and at most 0.44 for different ones. Two names that differ in a single letter could be taken for one.

A name not seen before is called `帐号 1`, `帐号 2` and so on. Its picture goes into `_scan/accounts.txt`, drawn in letters like `shapes.txt`, so you can see what it says. Change the heading above it, and new clips go into a folder of that name; a folder that is there already has to be renamed by hand. Two names with the same heading share a folder. If you play with hidden names, the feed shows *Me* for every account. Then list the recordings of an account under `accounts`, which overrules the picture. Clips whose name cannot be read go into `没认出帐号`.

Clips cut before you chose folders are moved into theirs at the next start that includes their recordings, without being cut again. Those you have put into some folder stay there, and those cut with other settings stay outside, because the program no longer knows what is in them. The window says how many.

### Settings

Copy `local_config.example.json` to `local_config.json`. That file stays on your computer.

| Setting | Meaning |
| :-- | :-- |
| `captures` | The recordings folder |
| `more_captures` | Further folders with recordings. Their clips go to the same place |
| `output` | Where clips go: a name inside the recordings folder, or a full path. If a cloud service syncs that folder, a full path elsewhere keeps the clips out of it |
| `store` | Where recognition results are kept |
| `skip_words` | Recordings with these words in their name are left alone, such as those of friends. A date and time leaves out a single recording |
| `folders` | How clips are [sorted into folders](#folders-by-account-and-kills): `["account", "kills"]`, one of them, or `[]` for a single folder |
| `accounts` | Which recordings belong to an account whose name cannot be seen or was taken for another: `{"first": ["2026.01.01 jett 3k"]}` |
| `timing` | Seconds before a kill, after it, and after the last one if the end of the round is not seen; `join` is how far apart two kills may be and still stay connected, `clutch_join` the same in a clutch, and `clutch_stay` in a clutch in which you hold one place; `rest` is how long the clip stays after the last shot of a fight, and how early it comes back before the first shot of the next; `min_skip` is how much must go for the middle to be cut out at all, and `calm` how far either end of such a cut may move to find a calm moment; `fade` is how long the sound takes to go down where a join or the end stays loud, and 0 leaves it alone; `died` is how long the clip goes on after your own death, and `won` how soon after the last kill the round must be won for the clip to go on to the win all the same; `short_before` and `short_after` are for clips of one kill, and `talk` is how long any clip may wait at its end for somebody to finish a sentence, or for a gunfight to die down |
| `plain_3k` | Whether three ordinary kills in a round are cut as well |
| `flick_degrees`, `small_flick_degrees` | How far a flick must turn, and how far if one or two bullets were enough |
| `one_tap` | Whether one taps are cut |
| `snipe_points` | How many points a sniper kill needs; 0 cuts all of them, 999 none |
| `leftovers` | Whether the single moments of earlier rounds are cut even if a later round has something to cut, and in modes without rounds all of them instead of the last one |

## Tests

```bash
python -m pytest
```

The tests draw their own recordings, including damaged ones, so the repository holds no game footage. They run on Windows and Linux for every push.

## Code

| File | Part |
| :-- | :-- |
| `clipper/reader.py` | Read a recording completely and say what could not be read |
| `clipper/killfeed.py` | Recognise your own kills and deaths, read the number beside a kill, and take a picture of your name |
| `clipper/shapes.txt` | Numbers, weapons and symbols of the game, as readable text |
| `clipper/score.py` | Read the score: when a round was decided, and who won it |
| `clipper/clock.py` | Read the clock: when the next round began |
| `clipper/rounds.py` | Split kills into rounds, and say when the round of the last kill was over |
| `clipper/moves.py` | Count the bullets, see when shots are fired and when a gun is reloaded, and measure how far the view turned |
| `clipper/enemy.py` | Follow the enemy back from a sniper shot |
| `clipper/alive.py` | Count who is still alive on each side |
| `clipper/ability.py` | See when an ultimate is in the hand, and when the hands are busy with an ability or the spike |
| `clipper/places.py` | Tell from the name above the minimap whether you stayed in one place |
| `clipper/voice.py` | Measure how loud it is, and hear when somebody is talking |
| `clipper/pick.py` | Choose the highlights |
| `clipper/scan.py` | Read a recording once and keep the result |
| `clipper/twins.py` | Find recordings of the same moment |
| `clipper/cutter.py` | Choose cut points, cut, make the contact sheet |
| `clipper/fade.py` | Fade the sound at a join or at the end, without touching anything else in the clip |
| `clipper/folders.py` | Tell which account a recording was played on, and choose the folder of a clip |
| `clipper/highlights.py` | One recording from start to finish |
| `clipper/files.py` | Settings; find recordings; save safely while other programs hold files |
| `clipper/cli.py` | Work through all recordings with several processes |

## 中文说明

从 Valorant 录像里找出你自己的击杀，按原画质剪成高光。画面不重新编码，声音只有接口或者结尾太响的地方重新编码不到一秒，原片只读。

- 双击 `make-highlights.bat`，按窗口里的提示选要剪哪些。想停就直接关掉，下次双击会接着做，出过错的也会再试。
- 只想剪一个录像：把它的文件拖到 `make-highlights.bat` 上。
- 改过名的录像：名字里写 `4k`、`ace`、`1v4`，就找够数的那一回合；写了两个数的（`4k+2k`）是两个回合，一个回合一个成品；没写几杀就剪最后有击杀的那一回合。
- 没改过名的录像：一回合 4 杀以上都剪；3 杀的要有亮点才剪：甩枪、连续击杀、扫射转移、一枪爆头、难打的狙、小狙或手枪的爆头，或者是以少打多（1 打 3、3 打 4 都算，4 打 5 不算）；残局都剪：一个人对着两个以上打死至少两个，或者一杀就赢下来；单独一杀的看甩枪、一枪爆头和难打的狙，只留 6 秒。
- 用脚本给一批录像起了名字的，在 `_scan/names.csv` 里写清楚：第一行是标题，下面一行一个，原来的名字、现在的名字。这些名字不是你自己挑的，所以还是当没改过名的来挑高光；以后你自己又改了哪个，那个就算改过名的。`_scan` 里存着的结果和录像一个名字，一起改就不用再读一遍原片。
- 录像存的是最后几分钟，真正要的多半在最后一回合。后面的回合里有可剪的，前面回合里单独的几下（甩枪、一枪爆头、狙这些）就不剪了；要整个剪的三杀以上和残局，在哪个回合都留。不同的回合分开存，一个回合一个成品，不接在一起。
- 死斗这些没有回合的，只剪难的：甩枪、一枪爆头、扫射转移、一枪双杀、难打的狙，而且只要最后那一下，前面的是顺带录进来的。改过名的也一样，除非名字里写了几杀；一个难的都没有的，照旧剪最后那几杀。
- 同一段连着存了好几遍的，只剪最新的一份。
- 狙击枪开了镜甩枪不难，所以按难度打分：敌人露头多久、跑多快、准星追了多远、看起来多小、之前有没有被闪或者在烟里。50 分以上才剪。
- 每次击杀前留 6 秒、后留 5.5 秒。最后一杀以后一直留到下一回合开始以前，打完整场的留到 VICTORY、DEFEAT 放完；那以前开了菜单、切出去看别的，就停在那以前。要停的时候有人正说到一半，最多再等 5 秒让他说完；说个不停的，就在后一半时间里挑一个安静的地方停。还在开枪、很响的，往后放到静下来，也是最多 5 秒。这样放进下一回合的，至少放 1 秒，不会只闪一下；换回合的时候正好说完了的，就停在那里。还是有点响的，声音渐弱。两杀隔 10 秒以内一直连着；隔得更久的，中间走路的那段剪掉：打完 2 秒就剪，下次开枪以前 2 秒接上（看子弹数知道什么时候在开枪）。能剪掉的不超过 6 秒就不剪，省不了时间，看着还像卡了一下。残局里 20 秒以内都连着；从前一杀起就只剩自己、又一直守在同一个地方等人的，25 秒以内也连着（看小地图上面写的地名）。
- 中间剪掉的，剪的那一下会挑平静的时候：没在放技能、换弹、下包或者拆包，游戏的声音也停了；有人在说话的，等他说完、停下来的那一下再剪。为了等到这样的时候，前后最多各多留 3.5 秒。还是很响的，声音先弱下去再起来，不会突然掐断。哪里都不平静、省得又不多的就不剪了；中间自己死过的除外，那只是在等重生。
- 用大招（飞刀、Neon 的大招、Chamber 的大狙）打死的，整个大招都留着；拿出来 10 秒以后才打死第一个的，前面那段跑路不要。
- 死了开大招活过来又打死人的（比如 Clove）：从死之前 6 秒开始放（只有这一杀的 3 秒），看得到是怎么死的、怎么活过来的；前面剪掉过一段的，从死之前那次交火的第一枪以前 2 秒接上。死后 14.8 秒以内用枪打死的才算：活过来以后还有 10 秒。技能打死的不算，那时人可能没有活过来。
- 杀完以后自己死了：死后 3.5 秒就停，后面是队友的视角，赢没赢都不留。只有最后一杀以后 4 秒以内就赢了的，才留到赢。
- 成品在录像文件夹的 `Highlights` 里，截图和清单在里面的 `_check`。一个录像剪出两个的，名字里写着 `(1 of 2)` 和 `(2 of 2)`。已经有的成品不会被覆盖，想重剪就先删掉它；放在 `Highlights` 里的哪个文件夹都算有。
- 想分文件夹放，就在设置里写 `"folders": ["account", "kills"]`：先按是哪个帐号打的，里面再按几杀。帐号看击杀提示里你自己的名字，没见过的先叫 `帐号 1`，在 `_scan/accounts.txt` 里改成你要的名字，几个写成一样的就放在一起；已经建好的文件夹要自己改名。游戏里隐藏了名字的都只写 Me，把那些录像写进 `accounts` 里。看不清名字的放在 `没认出帐号`。以前剪好的，下次运行会分进去，不重剪；按别的设置剪的留在外面，窗口里会说有几个。
- 把 `local_config.example.json` 复制成 `local_config.json`，可以改录像文件夹（可以有好几个）、成品放哪儿、留几秒、甩多少度才算甩枪、狙要多少分、哪些名字的录像不剪、要不要分文件夹。
