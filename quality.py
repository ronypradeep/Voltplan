
import cv2 as cv
import numpy as np


def soft_regions(img):
    gray = cv.cvtColor(img, cv.COLOR_BGR2GRAY)
    ink = 255 - gray
    edge = cv.Laplacian(gray, cv.CV_32F)
    smooth = np.zeros(gray.shape, np.uint8)
    for y in range(0, len(gray) - 47, 24):
        for x in range(0, gray.shape[1] - 47, 24):
            tile = ink[y : y + 48, x : x + 48]
            if tile.max() < 26 or tile.std() < 6 or (tile > 20).sum() < 50:
                continue
            response = edge[y : y + 48, x : x + 48]
            if (
                response.var() / (tile.var() + 1) < 0.065
                and np.abs(response).max() < 65
            ):
                smooth[y : y + 48, x : x + 48] = 255
    contours, _ = cv.findContours(smooth, cv.RETR_EXTERNAL, cv.CHAIN_APPROX_SIMPLE)
    return [
        dict(
            x=x + w // 2,
            y=y + h // 2,
            w=w,
            h=h,
            reason="Possible local blur",
            checked=False,
        )
        for x, y, w, h in sorted(cv.boundingRect(c) for c in contours)
    ]


