"""Separate drawing annotations from equipment and verify interior marks."""

import math
import cv2 as cv
import numpy as np


def letter_runs(gray):
    # Keep this pass independent of Tesseract for scans and outlined CAD text.
    for a, vertical in [(gray, False), (gray.T.copy(), True)]:
        stats = cv.connectedComponentsWithStats((a < 118).astype(np.uint8))[2]
        lines = {}
        for x, y, w, h, count in stats[1:].tolist():
            if (
                7 <= h <= 144
                and 0.1 * h <= w <= 1.42 * h
                and 0.09 * w * h < count < 0.98 * w * h
            ):
                lines.setdefault((y + h // 2) // 5, []).append((x, y, w, h))
        for row, chars in lines.items():
            neighbors = sorted(
                [c for k in range(row - 2, row + 3) for c in lines.get(k, [])]
            )
            run = []
            for c in neighbors + [None]:
                if run:
                    x, y, w, h = run[-1]
                    aligned = (
                        c
                        and 0.69 * h < c[3] < 1.42 * h
                        and abs(c[1] + c[3] / 2 - y - h / 2) < 0.21 * h + 1
                        and -0.1 * h <= c[0] - x - w <= 0.65 * h
                    )
                    if not aligned:
                        if len(run) >= 3 and any(e[2] < 0.9 * e[3] for e in run):
                            for u, v, r, s in run:
                                yield (v, u, s, r) if vertical else (u, v, r, s)
                        run = []
                if c:
                    run.append(c)


def text_mask(gray, boxes=()):
    mask = np.zeros(gray.shape, np.uint8)
    for x, y, w, h in set(letter_runs(gray)):
        cv.rectangle(mask, (x - 1, y - 1), (x + w, y + h), 255, -1)
    for x, y, w, h in boxes:
        cv.rectangle(mask, (x, y), (x + w - 1, y + h - 1), 255, -1)
    return mask


def diagonal_lamps(gray, mask):
    """Look outward from a hollow ring for four separate diagonal strokes."""
    binary = (gray < 181).astype(np.uint8)
    contours, tree = cv.findContours(binary, cv.RETR_TREE, cv.CHAIN_APPROX_NONE)
    if tree is None:
        return
    angles = np.deg2rad(np.arange(0, 360, 2, dtype=np.float32))
    distances = np.linspace(1.25, 1.7, 11, dtype=np.float32)[:, None]
    dx = distances * np.cos(angles)
    dy = distances * np.sin(angles)
    sectors = [
        np.where(abs(angles - np.deg2rad(d)) < np.deg2rad(18))[0]
        for d in (45, 135, 225, 315)
    ]
    for i, c in enumerate(contours):
        if len(c)<5 or tree[0, i, 3] < 0 or tree[0, i, 2] >= 0:
            continue
        x, y, w, h = cv.boundingRect(c)
        if not (
            9 <= w <= 160
            and 0.76 < w / h < 1.31
            and 0.58 < cv.contourArea(c) / (w * h) < 0.86
        ):
            continue
        (cx, cy), (a, b), _ = cv.fitEllipse(c)
        radius = (a + b) / 4
        u, v = round(cx), round(cy)
        if not 0.75 < a / b < 1.33 or mask[v, u] or gray[v, u] < 181:
            continue
        radial = cv.remap(
            gray,
            cx + dx * radius,
            cy + dy * radius,
            cv.INTER_LINEAR,
            borderMode=cv.BORDER_CONSTANT,
            borderValue=255,
        )
        support = (radial < 192).mean(axis=0)
        if (support > 0.45).mean() > 0.35:
            continue
        if all(support[s].max() >= 0.64 for s in sectors):
            yield dict(
                kind="Light",
                x=u,
                y=v,
                size=round(radius * 2.28),
                score=round(100 * float(np.mean([support[s].max() for s in sectors]))),
                name="Four-tick light",
                reason="Verify hollow light with four diagonal marks",
                end=None,
                confirmed=False,
            )
