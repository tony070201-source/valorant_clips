# valorant_clips

Lossless Valorant kill-highlight auto-clipper for high-bitrate 4K 120fps recordings (no re-encoding).

## How It Works
1. Decodes keyframes to locate the top-right killfeed banner with the yellow "own kill" highlight border.
2. Tracks top scoreboard digit changes to split kills into rounds.
3. Selects the best round (optionally guided by filename hints like `4k`, `5k`, `ace`, `1v4`).
4. Trims idle gaps and concatenates segments losslessly via FFmpeg `concat` demuxer with PTS/DTS alignment.

## Optimization Journey (Git Branch Tree)
This repository tracks the step-by-step evolution from the initial baseline script to a robust, high-accuracy pipeline, benchmarked against a real corpus of **160 named 4K 120fps ShadowPlay recordings** (H.264 + AV1).

| Milestone | Branch / Tag | Cut | Decode Fail | WinError 32 | Missed (0 kills) | Notes |
| :--- | :--- | :---: | :---: | :---: | :---: | :--- |
| Baseline | `v0.1-baseline` | 111 / 160 (69.4%) | 16 | 11 | 22 | Original script; AV1 fails, hwaccel aborts early on corrupt DVR starts, `.part.mp4` triggers Windows lock, strict `yel` threshold misses some agents |

*(Table will be updated at each milestone branch merge.)*

## Usage
```bash
python valorant_highlights.py [captures_dir] [--named | --all]
```
Or double-click `make-highlights.bat` on Windows.
