from versions import next_version
import json
import math
import sqlite3
from collections import Counter
from contextlib import closing
from io import BytesIO
from pathlib import Path

import cv2 as cv
import numpy as np
from flask import Flask, abort, request, send_file
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill

from vision import analyze, tag, read_sheet
from quality import soft_regions
from wiring import modes, trace

root = Path(__file__).parent
database = root / "guide.sqlite"
kinds = ("Light", "Switch", "Circuit", "Wire")
app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = 25 * 1024 * 1024


def connect():
    db = sqlite3.connect(database)
    db.row_factory = sqlite3.Row
    return db


def init():
    with closing(connect()) as db:
        db.executescript("""
        CREATE TABLE IF NOT EXISTS sheets(
          id INTEGER PRIMARY KEY, project TEXT, rev TEXT, source TEXT, page INTEGER,
          width INTEGER,height INTEGER, image BLOB, notes TEXT, parent INTEGER,
          scale REAL, expected TEXT DEFAULT '{}', version INTEGER DEFAULT 1,
          created TEXT DEFAULT CURRENT_TIMESTAMP, UNIQUE(project,rev));
        CREATE TABLE IF NOT EXISTS detections(
          sheet INTEGER, pos INTEGER, kind TEXT, x INTEGER,y INTEGER,size INTEGER,
          score INTEGER, reason TEXT,name TEXT, endpoint TEXT, confirmed INTEGER,
          PRIMARY KEY(sheet,pos));
        CREATE TABLE IF NOT EXISTS review_regions(sheet INTEGER, pos INTEGER, x INTEGER,y INTEGER,w INTEGER,h INTEGER,reason TEXT,checked INTEGER,PRIMARY KEY(sheet,pos));
        CREATE TABLE IF NOT EXISTS bom(
          sheet INTEGER, material TEXT, quantity REAL, unit TEXT, pending INTEGER,
          PRIMARY KEY(sheet,material));
        """)


def load(db, key):
    row = db.execute(
        "SELECT id,project,rev,source,page,width,height,notes,parent,scale,expected,version,created FROM sheets WHERE id=?",
        (key,),
    ).fetchone()
    if not row:
        abort(404)
    s = dict(row)
    for field in ("notes", "expected"):
        s[field] = json.loads(s[field])
    s["items"] = []
    for row in db.execute(
        "SELECT kind,x,y,size,score,reason,name,endpoint,confirmed FROM detections WHERE sheet=? ORDER BY pos",
        (key,),
    ):
        a = dict(row)
        a["end"] = json.loads(a.pop("endpoint"))
        s["items"].append(a)
    return s


def counts(items):
    c = Counter(a["kind"] for a in items)
    c["Circuit"] = len({a["name"] for a in items if a["kind"] == "Circuit"})
    return {k: c[k] for k in kinds}


def checks(s):
    items = s["items"]
    errors = []
    c = counts(items)
    for k, n in s["expected"].items():
        if c[k] != n:
            errors.append(f"{k} count is {c[k]}, expected {n}")
    devices = [a for a in items if a["kind"] in kinds[:2]]
    joints = Counter(
        tuple(p) for a in items if a["end"] for p in [(a["x"], a["y"]), a["end"]]
    )
    for i, a in enumerate(items):
        if a["end"] and a["reason"] != "Manual":
            for point in [(a["x"], a["y"]), a["end"]]:
                if joints[tuple(point)] < 2 and not any(
                    math.dist(point, [d["x"], d["y"]]) < 6 for d in devices
                ):
                    errors.append(f"Check disconnected wire #{i + 1}")
                    break
        for j, b in enumerate(items[:i]):
            if a["kind"] != b["kind"]:
                continue
            if a["end"]:
                if distance(a, b) < 6:
                    errors.append(f"Possible duplicate runs #{j + 1} and #{i + 1}")
            elif math.hypot(a["x"] - b["x"], a["y"] - b["y"]) < max(5, a["size"] * 0.3):
                errors.append(f"Possible duplicates #{j + 1} and #{i + 1}")
            if len(errors) >= 15:
                return errors
    return errors


def save_items(db, key, items, scale):
    db.execute("DELETE FROM detections WHERE sheet=?", (key,))
    db.execute("DELETE FROM bom WHERE sheet=?", (key,))
    for i, a in enumerate(items):
        db.execute(
            "INSERT INTO detections VALUES (?,?,?,?,?,?,?,?,?,?,?)",
            (
                key,
                i,
                a["kind"],
                a["x"],
                a["y"],
                a["size"],
                a["score"],
                a["reason"],
                a["name"],
                json.dumps(a["end"]),
                bool(a["confirmed"]),
            ),
        )
    for kind, n in counts(items).items():
        group = [a for a in items if a["kind"] == kind]
        pending = sum(bool(a["reason"]) and not a["confirmed"] for a in group)
        unit = {"Wire": "segments", "Circuit": "IDs"}.get(kind, "pcs")
        db.execute("INSERT INTO bom VALUES (?,?,?,?,?)", (key, kind, n, unit, pending))
        if kind == "Wire" and scale:
            length = sum(math.dist([a["x"], a["y"]], a["end"]) for a in group)
            db.execute(
                "INSERT INTO bom VALUES (?,?,?,?,?)",
                (key, "Route length", round(length * scale, 2), "m", pending),
            )


def distance(a, b):
    p, q = (a["x"], a["y"]), (b["x"], b["y"])
    if a["end"] and b["end"]:
        return min(
            max(math.dist(p, q), math.dist(a["end"], b["end"])),
            max(math.dist(p, b["end"]), math.dist(q, a["end"])),
        )
    return math.dist(p, q)


def compare(old, s):
    before = old["items"]
    after = s["items"]
    for a in before:
        for axis in ("x", "y"):
            dim = "width" if axis == "x" else "height"
            a[axis] = round(a[axis] * s[dim] / old[dim])
        if a["end"]:
            a["end"] = [
                round(v * s[d] / old[d]) for v, d in zip(a["end"], ("width", "height"))
            ]
    pairs = sorted(
        (distance(a, b), i, j)
        for i, a in enumerate(before)
        for j, b in enumerate(after)
        if a["kind"] == b["kind"]
    )
    used, seen = set(), set()
    changes = []
    for d, i, j in pairs:
        if i in used or j in seen or d > s["width"] * 0.045:
            continue
        used.add(i)
        seen.add(j)
        if d > max(4, s["width"] * 0.003) or before[i]["name"] != after[j]["name"]:
            changes.append(dict(status="Modified", old=before[i], new=after[j]))
    changes.extend(
        dict(status="Added", new=b) for j, b in enumerate(after) if j not in seen
    )
    changes.extend(
        dict(status="Removed", old=a) for i, a in enumerate(before) if i not in used
    )
    return changes


def details(db, key):
    s = load(db, key)
    s["bom"] = [
        dict(r)
        for r in db.execute("SELECT * FROM bom WHERE sheet=? ORDER BY rowid", (key,))
    ]
    s["checks"] = checks(s)
    s["regions"] = [
        dict(r)
        for r in db.execute(
            "SELECT pos,x,y,w,h,reason,checked FROM review_regions WHERE sheet=? ORDER BY pos",
            (key,),
        )
    ]
    s["changes"] = []
    s["locked"] = bool(
        db.execute("SELECT 1 FROM sheets WHERE parent=?", (key,)).fetchone()
    )
    if s["parent"]:
        old = load(db, s["parent"])
        s["previous"] = old["rev"]
        s["changes"] = compare(old, s)
    return s


def insert(db, data, source, project, page, mode="Blue"):
    img, words, notes, pages = read_sheet(data, page, source.lower().endswith(".pdf"))
    if pages > 1:
        notes.append(f"Analyzed page {page} of {pages} only.")
    items=analyze(img,words,notes,mode)
    h, w = img.shape[:2]
    if not db.in_transaction:
        db.execute("BEGIN IMMEDIATE")
    project, rev, prior = next_version(db, project, source)
    key = db.execute(
        "INSERT INTO sheets(project,rev,source,page,width,height,image,notes,parent) VALUES (?,?,?,?,?,?,?,?,?)",
        (
            project,
            rev,
            source,
            page,
            w,
            h,
            cv.imencode(".png", img)[1].tobytes(),
            json.dumps(notes),
            prior,
        ),
    ).lastrowid
    for i, r in enumerate(soft_regions(img)):
        db.execute(
            "INSERT INTO review_regions VALUES (?,?,?,?,?,?,?,0)",
            (key, i, r["x"], r["y"], r["w"], r["h"], r["reason"]),
        )
    save_items(db, key, items, None)
    return key


@app.get("/")
def index():
    return app.send_static_file("index.html")


@app.get("/api/sheets")
def history():
    with closing(connect()) as db:
        return [
            dict(r)
            for r in db.execute("SELECT id,project,rev FROM sheets ORDER BY id DESC")
        ]


@app.post("/api/sheets")
def upload():
    f = request.files["file"]
    if not f.filename:
        return "Choose a drawing.", 400
    project = request.form.get("project","").strip()[:80]
    try:
        with closing(connect()) as db, db:
            key = insert(
                db,
                f.read(),
                f.filename,
                project,
                int(request.form.get("page",1)),
                request.form.get("layer", "Blue"),
            )
            return details(db, key)
    except sqlite3.IntegrityError:
        return "Could not save this version. Reload and retry.", 409
    except ValueError as e:
        return str(e), 400
    except Exception:
        app.logger.exception("Drawing failed")
        return "Cannot read drawing. Try an unlocked PDF, PNG or JPG.", 400


@app.get("/api/<int:key>")
def get(key):
    with closing(connect()) as db:
        return details(db, key)


def image_bytes(key):
    with closing(connect()) as db:
        row = db.execute("SELECT image FROM sheets WHERE id=?", (key,)).fetchone()
        if not row:
            abort(404)
        return row[0]


@app.get("/api/<int:key>/image")
def image(key):
    return send_file(BytesIO(image_bytes(key)), mimetype="image/png")


@app.post("/api/<int:key>/trace")
def retrace(key):
    mode = request.json.get("layer")
    if mode not in modes:
        return "Choose Blue or Off.",400
    with closing(connect()) as db:
        s = details(db, key)
    if s["locked"] or s["version"] != request.json.get("version"):
        return "Open the latest revision.", 409
    img = cv.imdecode(np.frombuffer(image_bytes(key), np.uint8), 1)
    devices = [a for a in s["items"] if a["kind"] in kinds[:2]]
    lines = trace(img, devices, mode)
    retained = [a for a in s["items"] if a["end"] and a["confirmed"]]
    return [a for a in lines if not any(distance(a, b) < 6 for b in retained)]


@app.put("/api/<int:key>")
def update(key):
    s = request.json
    with closing(connect()) as db, db:
        db.execute("BEGIN IMMEDIATE")
        old = load(db, key)
        if db.execute("SELECT 1 FROM sheets WHERE parent=?", (key,)).fetchone():
            return "Earlier revisions are read-only.", 409
        if s["version"] != old["version"]:
            return "Drawing changed in another tab. Refresh first.", 409
        try:

            def inside(x, y):
                return 0 <= int(x) < old["width"] and 0 <= int(y) < old["height"]

            if len(s["items"]) > 1500:
                raise ValueError
            for a in s["items"]:
                if a["kind"] not in kinds or not inside(a["x"], a["y"]):
                    raise ValueError
                if a["kind"] == "Wire":
                    if (
                        not inside(*a["end"])
                        or math.dist([a["x"], a["y"]], a["end"]) < 2
                    ):
                        raise ValueError
                elif a["end"] is not None:
                    raise ValueError
                if a["kind"] == "Circuit" and not tag.fullmatch(a["name"].strip()):
                    raise ValueError
            if s["scale"] is not None and not 0 < s["scale"] < 10000:
                raise ValueError
            if any(
                k not in kinds or not isinstance(v, int) or v < 0
                for k, v in s["expected"].items()
            ):
                raise ValueError
            for region in s.get("regions", []):
                db.execute(
                    "UPDATE review_regions SET checked=? WHERE sheet=? AND pos=?",
                    (bool(region["checked"]), key, region["pos"]),
                )
            save_items(db, key, s["items"], s["scale"])
            db.execute(
                "UPDATE sheets SET scale=?,expected=?,version=version+1 WHERE id=?",
                (s["scale"], json.dumps(s["expected"]), key),
            )
            return details(db, key)
        except (KeyError, TypeError, ValueError, OverflowError):
            return "Check the selection, circuit label, calibration and counts.", 400


@app.get("/api/<int:key>/excel")
def excel(key):
    with closing(connect()) as db:
        s = details(db, key)
    book = Workbook()
    book.remove(book.active)

    def table(title, rows):
        ws = book.create_sheet(title)
        for row in rows:
            ws.append(
                [
                    (
                        "'" + v
                        if isinstance(v, str) and v.startswith(("=", "+", "-", "@"))
                        else v
                    )
                    for v in row
                ]
            )
        for c in ws[1]:
            c.fill = PatternFill("solid", fgColor="163747")
            c.font = Font(color="FFFFFF", bold=True)
            ws.column_dimensions[c.column_letter].width = 26
        ws.freeze_panes = "A2"

    table(
        "BOM",
        [["Material", "Quantity", "Unit", "Flagged"]]
        + [
            [r[k] for k in ("material", "quantity", "unit", "pending")]
            for r in s["bom"]
        ],
    )
    table(
        "Route segments",
        [
            [
                "Layer or label",
                "Start X",
                "Start Y",
                "End X",
                "End Y",
                "Length px",
                "Length m",
                "Review",
                "Checked",
            ]
        ]
        + [
            [
                a["name"],
                a["x"],
                a["y"],
                *a["end"],
                round(d, 2),
                round(d * s["scale"], 3) if s["scale"] else None,
                a["reason"],
                bool(a["confirmed"]),
            ]
            for a in s["items"]
            if a["end"]
            for d in [math.dist((a["x"], a["y"]), a["end"])]
        ],
    )
    table(
        "Device types",
        [["Kind", "Label", "Count"]]
        + [
            [k, label, n]
            for (k, label), n in Counter(
                (a["kind"], a["name"] or "Standard")
                for a in s["items"]
                if a["kind"] in kinds[:2]
            ).items()
        ],
    )
    table(
        "Review",
        [
            ["Sheet", "Revision", "File", "Page", "Metres per px", "Previous"],
            [
                s["project"],
                s["rev"],
                s["source"],
                s["page"],
                s["scale"],
                s.get("previous"),
            ],
            ["Draft • verify before procurement"],
            *[[v] for v in s["notes"] + s["checks"]],
            ["Expected counts", json.dumps(s["expected"])],
        ],
    )
    table(
        "Detections",
        [["No", "Kind", "ID", "X", "Y", "End", "Match %", "Reason", "Checked"]]
        + [
            [
                i,
                a["kind"],
                a["name"],
                a["x"],
                a["y"],
                str(a["end"] or ""),
                a["score"],
                a["reason"],
                bool(a["confirmed"]),
            ]
            for i, a in enumerate(s["items"], 1)
        ],
    )
    table(
        "Changes",
        [["Change", "Kind", "Before (px)", "After (px)"]]
        + [
            [
                c["status"],
                (c.get("old") or c["new"])["kind"],
                *[str(c.get(k, "")) for k in ("old", "new")],
            ]
            for c in s["changes"]
        ],
    )
    table(
        "Review areas",
        [["Area", "Reason", "Centre X", "Centre Y", "Width px", "Height px", "Checked"]]
        + [
            [
                r["pos"] + 1,
                r["reason"],
                r["x"],
                r["y"],
                r["w"],
                r["h"],
                bool(r["checked"]),
            ]
            for r in s["regions"]
        ],
    )
    out = BytesIO()
    book.save(out)
    out.seek(0)
    return send_file(out, download_name=f"VoltPlan-{key}.xlsx", as_attachment=True)


if __name__ == "__main__":
    init()
    from local_server import run
    run(app)
