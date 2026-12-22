# -*- coding: utf-8 -*-
"""认右上角的击杀提示：带黄边、左边是自己头像的那一行，就是自己的击杀。"""
import numpy as np

W, H = 360, 280                              # 识别用的小图尺寸
ROW0, ROW_PITCH, ROW_H, ROWS = 4, 39, 34, 7
SAME = .62                                   # 两张图里是同一条击杀提示的最低相似度

#          红色  右端偏青  头像黄边  上下黄线  红色左边的青绿
STRICT = (.16, .10, .07, .28, .35)
LOOSE = (.06, .18, .025, .16, .22)           # 扫描时用：宁可多收几条，之后再细看


def masks(img):
    a = img.astype(np.float32)
    r, g, b = a[..., 0], a[..., 1], a[..., 2]
    mx, mn = a.max(-1), a.min(-1)
    d = np.maximum(mx - mn, 1e-3)
    s = d / np.maximum(mx, 1)
    hue = np.where(mx == r, ((g - b) / d) % 6,
                   np.where(mx == g, (b - r) / d + 2, (r - g) / d + 4)) * 60
    yellow = (hue > 47) & (hue < 73) & (s > .33) & (mx > 150)
    teal = (hue > 150) & (hue < 186) & (s > .27) & (mx > 85)
    red = ((hue < 14) | (hue > 350)) & (s > .45) & (mx > 160)
    return yellow, teal, red


def row_stats(img, y, t, r, k):
    """第 k 行击杀提示的几个特征"""
    a = ROW0 + ROW_PITCH * k
    band = slice(a + 4, a + ROW_H - 4)
    rc, tc, yc = r[band].mean(0), t[band].mean(0), y[band].mean(0)
    red = rc[-60:].mean()
    win = np.convolve(yc, np.ones(26), "valid") / 26       # 头像框约 28 像素宽
    win[W - 26 - 80:] = 0
    x = int(win.argmax())
    p = img[a:a + ROW_H].astype(np.float32)
    yl = np.minimum(p[..., 0], p[..., 1]) - p[..., 2]      # “偏黄”程度
    edge = (yl[0:2].mean(0) + yl[32:34].mean(0)) / 2       # 上下两条黄边
    inner = (yl[4:7].mean(0) + yl[27:30].mean(0)) / 2
    line = ((edge - inner)[x + 30:W - 4] > 12).mean()
    # 红色部分左边紧挨着的应该是队友的青绿色
    cum = np.convolve(rc, np.ones(10), "valid") / 10
    xs = np.where(cum[x + 30:] > .5)[0]
    xr = x + 30 + int(xs[0]) if len(xs) else W - 40
    teal = tc[max(xr - 26, 0):xr].mean()
    return red, tc[-24:].mean() - rc[-24:].mean(), float(win[x]), x, float(line), float(teal)


def find_rows(img, need=LOOSE):
    """一帧里，哪几行像是自己的击杀。返回 [(行号, 特征, 位置, 够不够严格)]"""
    lo = np.minimum(img[..., 0], img[..., 1]).astype(np.int16) - img[..., 2]
    if int((lo > 35).sum()) < 25:            # 一点黄色都没有，不用细看（大多数画面都是这样）
        return []
    y, t, r = masks(img)
    out = []
    for k in range(ROWS):
        red, tr, yel, x, line, teal = row_stats(img, y, t, r, k)

        def enough(n):
            return red >= n[0] and tr < n[1] and yel >= n[2] and line >= n[3] and teal >= n[4]
        if enough(need):
            a = ROW0 + ROW_PITCH * k
            p = img[a + 5:a + 29, -108:].astype(np.float32).mean(-1)
            p = p.reshape(12, 2, 36, 3).mean((1, 3)).ravel()
            out.append((k, (p - p.mean()) / (p.std() + 1e-3), x, enough(STRICT)))
    return out


def own_rows(img):
    """一帧里，哪几行确定是自己的击杀"""
    return find_rows(img, STRICT)


def track(times, rows):
    """按时间跟踪击杀提示，同一条只算一次。rows 是每个时间的 own_rows / find_rows 结果。
    返回 [(上一张图的时间, 首次看到的时间, 特征)]"""
    seen, kills, prev_t = [], [], None        # seen: [行号, 特征, 最后看到的时间]
    for t, now in zip(times, rows):
        t, used = float(t), set()
        for k, p in [x[:2] for x in now]:
            best, bi = 0, None
            for i, (sk, sp, st) in enumerate(seen):
                if i in used or sk < k or t - st > 8:
                    continue
                c = float((p * sp).mean())
                if c > best:
                    best, bi = c, i
            if best > SAME:
                seen[bi] = [k, p, t]
            else:
                kills.append((t if prev_t is None else prev_t, t, p))
                seen.append([k, p, t])
                bi = len(seen) - 1
            used.add(bi)
        prev_t = t
    return kills
