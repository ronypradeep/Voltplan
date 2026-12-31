from pathlib import Path


def next_version(db, project, source):
    """Call inside the write transaction so competing uploads cannot share a number."""
    if not project:
        base = Path(source).stem.strip()[:70] or 'Drawing'
        project = base
        suffix = 1
        while db.execute("SELECT 1 FROM sheets WHERE project=?", (project,)).fetchone():
            suffix += 1
            project = f"{base} ({suffix})"
    rows = db.execute("SELECT id,rev FROM sheets WHERE project=? ORDER BY id DESC", (project,)).fetchall()
    used = {row[1] for row in rows}
    number = len(used)+1
    while f"R{number}" in used:
        number += 1
    return project, f"R{number}", rows[0][0] if rows else None
