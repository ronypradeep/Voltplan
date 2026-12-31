"""Read blue L-## labels without an external OCR executable."""
from functools import lru_cache
import numpy as np
import pymupdf as pdf
from PIL import Image
from scipy import ndimage


def vector(binary):
    y, x = np.nonzero(binary)
    crop = binary[y.min():y.max()+1, x.min():x.max()+1]
    glyph = Image.fromarray(crop.astype('uint8') * 255).resize((22, 32), Image.Resampling.BILINEAR)
    a = np.asarray(glyph, dtype=np.float32).ravel()
    return a / max(1, np.linalg.norm(a))


@lru_cache(maxsize=1)
def alphabet():
    bank = []
    with pdf.open() as doc:
        for font in ('helv', 'hebo', 'cour', 'tibo'):
            for size in (16, 30, 52):
                for i, char in enumerate('L0123456789'):
                    p = doc.new_page(width=72, height=72)
                    p.insert_text((5, 55), char, fontname=font, fontsize=size)
                    pix = p.get_pixmap(colorspace=pdf.csGRAY)
                    ink = np.frombuffer(pix.samples, np.uint8).reshape(72,72) < 155
                    bank.append(vector(ink))
    return np.stack(bank).reshape(-1, 11, 704)


def scan(bgr, limit):
    b, g, r = np.moveaxis(bgr, 2, 0)
    mask = (b > 105) & (r < limit*b) & (g < .89*b) & (g >= .62*r)
    labels, count = ndimage.label(mask, np.ones((3,3)))
    if count > 80000:
        return
    boxes = []
    for i, (ys, xs) in enumerate(ndimage.find_objects(labels), 1):
        h, w = ys.stop-ys.start, xs.stop-xs.start
        if 1 <= h <= 140 and w <= 145:
            boxes.append((xs.start, ys.start, w, h, i))
    boxes.sort()
    def match(box):
        x,y,w,h,i = box
        return (alphabet() @ vector(labels[y:y+h,x:x+w] == i)).max(axis=0)
    for j, first in enumerate(boxes):
        x,y,w,h,_ = first
        if h < 8 or not .32 < w/h < 1:
            continue
        row = [first]
        for other in boxes[j+1:j+100]:
            u,v,a,d,_ = other
            if u > x + 4.7*h or len(row)==4:
                break
            if u < row[-1][0]+row[-1][2]-1 or u > row[-1][0]+row[-1][2]+.72*h:
                continue
            if len(row)==1:
                if .16*h <= a <= .91*h and d < .4*h and .33*h < v+d/2-y < .87*h:
                    row.append(other)
            elif .72*h <= d <= 1.25*h and .14*h < a < h and abs(v+d/2-y-h/2)<.22*h:
                row.append(other)
        if len(row)!=4:
            continue
        prefix = match(first)[0]
        digits = np.stack([match(k)[1:] for k in row[2:]])
        best = digits.argmax(axis=1)
        top = np.sort(digits,axis=1)
        strength = min(prefix,top[:, -1].min())
        if strength < .72:
            continue
        gap = (top[:,-1]-top[:,-2]).min()
        score = min(.98, float(strength), .74 + 3*float(gap))
        right = row[-1][0]+row[-1][2]
        yield 'L-'+''.join(map(str,best)), (right+x)//2, y+h//2, round(score*100)


def read_blue(bgr):
    hits = []
    for limit in (.72, .53):
        for name,x,y,score in scan(bgr,limit):
            for i, (old,u,v,previous) in enumerate(hits):
                if abs(x-u)<8 and abs(y-v)<8:
                    if old != name:
                        hits[i] = (old,u,v,min(75,previous))
                    break
            else:
                hits.append((name,x,y,score))
    return hits
