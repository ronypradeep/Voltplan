# VoltPlan | Local lighting takeoff

## Start on Windows

Extract the ZIP completely. Open the folder containing app.py in VS Code. Use the Python environment where your earlier VoltPlan installation ran. Run `python app.py` or double-click `start.bat`. Open http://127.0.0.1:5050 and stop the server with Ctrl+C.

Startup never runs pip. The threaded local server uses Python's built-in wsgiref. It is intended for local testing and demonstrations only. The recognition, export and web libraries are still required. This archive does not bundle Python or wheels.

## First installation on a clean PC

Use Python 3.12. With a working trusted package connection, run these PowerShell commands from the extracted folder.

```powershell
python -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe app.py
```

## Working with drawings

New drawing creates a separate record even when names match. To compare an updated plan, choose Update in Save as. Versions are assigned automatically. Keep sheets aligned and at the same scale for comparisons. The PDF page field appears for PDFs. One page is analyzed at a time.

The local SQLite file guide.sqlite stores sheets, detections, review state and BOMs. Back it up while the app is stopped. To continue an existing history, copy the old guide.sqlite into the new folder before first launch. This retains all old records, including any earlier examples. Reanalyze an old drawing to apply the updated reader.

## Recognition
Use blue L-00 through L-99 tags, solid blue wires, circled S switches and circles with an X or four external diagonal strokes. PDF text and a built-in blue glyph matcher work without Tesseract. Tesseract adds optional OCR. The glyph matcher expects horizontal, separate letters, hyphen and digits. Small, merged, angled or faint labels can be missed. Crop out legends and unrelated sheets. Multiple occurrences of one circuit ID count once.

Matching scores describe visual evidence, not the probability of correctness. Scores over 80 are accepted automatically. Conflicts and faint fallback hits are capped at 80. Unscored routes and lower scores require review. Inspect local blur warnings separately. The draft BOM includes unresolved candidates. Confirm, correct or delete them before relying on totals. Wire counts refer to straight segments. Calibrate the sheet to estimate drawn length.

## Verification and scope
From the activated environment run python -m unittest discover -v. Tests use temporary data. Check performance on independently annotated company drawings before deployment. This is a local single-user application. It has no user accounts or public hosting configuration. Keep it on localhost. Do not use unverified estimates for procurement.
