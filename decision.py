def decide(hit):
    """Use the displayed score. Keep ambiguous evidence in the review queue."""
    if hit["reason"].startswith(("Faint", "Ambiguous", "Conflicting")):
        hit["score"] = min(hit["score"] or 0, 80)
    accepted = (hit["score"] or 0) > 80
    hit["confirmed"] = accepted
    if accepted:
        hit["reason"] = "Auto-accepted"
    elif not hit["reason"]:
        hit["reason"] = "Check " + hit["kind"].lower()
    return hit
