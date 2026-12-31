from circuits import read_blue
from decision import decide
import math
import re
import shutil
from pathlib import Path

import cv2 as cv
import numpy as np
import pymupdf as pdf

from wiring import trace, blue_ink
from recognition import diagonal_lamps,text_mask

tag = re.compile(r"L-[0-9]{2}")
cv.setNumThreads(2)


class Words(list):
    def __init__(self):
        super().__init__()
        self.boxes = []

    def add(self, t, x, y, w, h, conf):
        self.append((t, round(x + w / 2), round(y + h / 2), conf))
        if (
            conf >= 45
            and sum(ch.isalnum() for ch in t) >= 3
            and max(w, h) > 1.1 * min(w, h)
        ):
            self.boxes.append((round(x), round(y), round(w), round(h)))


def read_sheet(data, page, is_pdf):
    words, notes = Words(), []
    pages = 1
    if is_pdf:
        with pdf.open(stream=data, filetype="pdf") as doc:
            pages = len(doc)
            if not 1 <= page <= pages:
                raise ValueError(f"Choose a page from 1 to {pages}")
            p = doc[page - 1]
            zoom = min(2, 2400 / max(p.rect.width, p.rect.height))
            pix = p.get_pixmap(matrix=pdf.Matrix(zoom, zoom), colorspace=pdf.csRGB)
            img = cv.cvtColor(
                np.frombuffer(pix.samples, np.uint8).reshape(pix.height, pix.width, 3),
                cv.COLOR_RGB2BGR,
            )
            for x, y, r, b, t, *_ in p.get_text("words"):
                rect = pdf.Rect(x, y, r, b) * p.rotation_matrix
                words.add(
                    t,
                    rect.x0 * zoom,
                    rect.y0 * zoom,
                    rect.width * zoom,
                    rect.height * zoom,
                    99,
                )
    else:
        import io

        from PIL import Image, ImageOps

        with Image.open(io.BytesIO(data)) as src:
            if src.width * src.height > 40000000:
                raise ValueError("Image exceeds 40 megapixels")
            src.thumbnail((2400, 2400))
            rgba = ImageOps.exif_transpose(src).convert("RGBA")
            img = cv.cvtColor(
                np.asarray(
                    Image.alpha_composite(Image.new("RGBA", rgba.size, "white"), rgba)
                ),
                cv.COLOR_RGBA2BGR,
            )
    if not any(tag.fullmatch(t.upper()) for t, *_ in words):
        import os

        os.environ.setdefault("OMP_THREAD_LIMIT", "1")
        exe = shutil.which("tesseract") or os.getenv("TESSERACT_CMD")
        if not exe and Path(r"C:\Program Files\Tesseract-OCR\tesseract.exe").exists():
            exe = r"C:\Program Files\Tesseract-OCR\tesseract.exe"
        if exe:
            try:
                import pytesseract as ocr

                ocr.pytesseract.tesseract_cmd = exe
                d = ocr.image_to_data(
                    cv.cvtColor(img, cv.COLOR_BGR2GRAY),
                    config="--psm 11",
                    output_type=ocr.Output.DICT,
                    timeout=25,
                )
                for i, t in enumerate(d["text"]):
                    if t.strip():
                        words.add(
                            t,
                            d["left"][i],
                            d["top"][i],
                            d["width"][i],
                            d["height"][i],
                            float(d["conf"][i]),
                        )
            except Exception:
                notes.append("Optional OCR failed. Using the built-in label reader.")
        else:
            pass  # The built-in blue label reader runs on every sheet.
    return img, words, notes, pages


def item(kind, x, y, size, score, reason="", name="", end=None):
    return dict(
        kind=kind,
        x=int(x),
        y=int(y),
        size=int(size),
        score=round(float(score) * 100),
        reason=reason,
        name=name,
        end=end,
        confirmed=False,
    )


def dedup(hits, existing=()):
    keep = []
    for h in sorted(hits, key=lambda v: -(v["score"] or 0)):
        for k in [*existing, *keep]:
            if k["kind"] in ("Wire", "Circuit"):
                continue
            if math.hypot(h["x"] - k["x"], h["y"] - k["y"]) < 0.55 * max(
                h["size"], k["size"]
            ):
                if (
                    k in keep
                    and k["kind"] != h["kind"]
                    and (k["score"] or 0) - (h["score"] or 0) < 8
                ):
                    k["reason"] = "Ambiguous symbol"
                break
        else:
            keep.append(h)
            if len(keep) >= 400:
                break
    return keep


def normalize_letter(glyph):
    x,y,w,h=cv.boundingRect(glyph)
    if not w or not h:
        return None
    return cv.GaussianBlur(cv.resize(glyph[y:y+h,x:x+w],(32,42)),(5,5),1.2)

def s_template():
    data=(Path(__file__).parent/"static"/"guide.webp").read_bytes()
    guide=cv.imdecode(np.frombuffer(data,np.uint8),cv.IMREAD_GRAYSCALE)
    return normalize_letter((guide[381:423,493:523]<155).astype(np.uint8)*255)

reference_s=s_template()

def circular_devices(gray,mask):
    binary=cv.threshold(gray,193,255,cv.THRESH_BINARY_INV)[1]
    contours,tree=cv.findContours(binary,cv.RETR_TREE,cv.CHAIN_APPROX_SIMPLE)
    if tree is None:
        return
    children=np.bincount(tree[0,:,3]+1,minlength=len(contours)+1)
    for i,c in enumerate(contours):
        x,y,w,h=cv.boundingRect(c)
        if not (12<w<=320 and .86<w/h<1.16 and .60<cv.contourArea(c)/(w*h)<.85):
            continue
        u,v=x+w//2,y+h//2
        if mask[v,u] or children[i+1] not in (1,4):
            continue
        patch=cv.resize(binary[y:y+h,x:x+w],(61,61))
        if any(patch[a,b]>130 for a,b in [(4,4),(4,56),(56,4),(56,56)]):
            continue
        if children[i+1]==4:
            # Require an X through the centre and clear cardinal directions.
            if patch[27:34,27:34].max()<150:
                continue
            if any(patch[j-2:j+3,k-2:k+3].mean()>115 for j,k in [(15,30),(45,30),(30,15),(30,45)]):
                continue
            if not all(patch[j-3:j+4,k-3:k+4].max()>140 for j in (16,44) for k in (16,44)):
                continue
            # Fraction of both diagonals supported by ink near the expected X.
            checks = [patch[j-2:j+3,k-2:k+3].max()>140
                      for j in range(13,48) for k in (j,60-j)]
            kind,name,score="Light","Crossed-circle light",float(np.mean(checks))
        else:
            inside=patch[10:51,10:51].copy()
            yy,xx=np.ogrid[-20:21,-20:21]
            inside[xx*xx+yy*yy>20**2]=0
            glyph=(inside>130).astype(np.uint8)*255
            a,b,gw,gh=cv.boundingRect(glyph)
            if not(15<=gh<=40 and .38<gw/gh<1.02 and abs(a+gw/2-20)<6 and abs(b+gh/2-20)<6):
                continue
            score=float(cv.matchTemplate(normalize_letter(glyph),reference_s,cv.TM_CCOEFF_NORMED)[0,0])
            if score<.62:
                continue
            kind,name="Switch","Circled S"
        faint=gray[y:y+h,x:x+w].std()<52
        reason="Faint or blurred symbol" if faint else ("Verify circled S" if score and score<.79 else "")
        result=item(kind,u,v,w,score or 0,reason,name)
        if score is None: result["score"]=None
        yield result

def analyze(img, words, notes, mode="Blue"):
    gray = cv.cvtColor(img, cv.COLOR_BGR2GRAY)
    if min(gray.shape) < 600 or cv.Laplacian(gray, cv.CV_32F).var() < 70:
        notes.append("Low resolution or possible blur. Check the entire sheet.")
    blue=blue_ink(img)
    gray[cv.inRange(cv.cvtColor(img,cv.COLOR_BGR2HSV),(94,64,96),(131,255,255))>0]=255
    mask=text_mask(gray,getattr(words,"boxes",()))
    devices=dedup(list(diagonal_lamps(gray,mask))+list(circular_devices(gray,mask)))
    # Recover low-contrast devices using a second binarization.
    enhanced = cv.convertScaleAbs(gray, alpha=1.43, beta=-110)
    enhanced[gray < 80] = 0
    extra = list(diagonal_lamps(enhanced,mask)) + list(circular_devices(enhanced,mask))
    for hit in dedup(extra, devices):
        hit.update(reason="Faint symbol on contrast pass", score=min(80,hit["score"] or 0))
        devices.append(hit)
    devices = devices[:400]
    if len(devices)>=400:
        notes.append("400 device limit reached. Split the sheet.")
    circuits = []
    for t, x, y, conf in words:
        name = t.strip(".,:()").upper()
        if tag.fullmatch(name) and blue[max(0,y-8):y+9,max(0,x-24):x+25].sum()>=8:
            circuits.append(
                item("Circuit", x, y, 35, max(0, conf) / 100, "Check circuit ID", name)
            )
    for name,x,y,score in read_blue(img):
        nearby = next((c for c in circuits if math.hypot(c["x"]-x,c["y"]-y)<20), None)
        if nearby is None:
            circuits.append(item("Circuit",x,y,35,score/100,"Check circuit ID",name))
        elif nearby["name"] != name:
            nearby["reason"] = "Conflicting circuit labels"
        else:
            nearby["score"] = max(score,nearby["score"])
        if len(circuits)>=400:
            notes.append("Circuit limit reached. Split the drawing.")
            break
    lines = trace(img, devices, mode)
    if len(lines) >= 750:
        notes.append("Wire limit reached. Split the plan into smaller areas.")
    for kind, found in [
        ("lights", [d for d in devices if d["kind"] == "Light"]),
        ("switches", [d for d in devices if d["kind"] == "Switch"]),
        ("circuit tags", circuits),
        ("wire segments", lines),
    ]:
        if not found:
            notes.append("No " + kind + " identified. Inspect manually.")
    return [decide(a) for a in devices + circuits] + lines
