"""Relative timelines. Elapsed time is supplied by the caller from a monotonic clock."""


def sample_timeline(events: list[dict], elapsed_seconds: float) -> dict:
    """Interpolate linear gains between keyframes.

    Each event is ``{"t": seconds, "gains": {id: linear_gain}, "master_gain": float | None, "stop": bool}``.
    """
    if not events:
        return {"gains": {}, "master_gain": None, "stop": False}
    ordered = sorted(events, key=lambda item: float(item["t"]))
    if elapsed_seconds <= float(ordered[0]["t"]):
        first = ordered[0]
        return {
            "gains": dict(first.get("gains", {})),
            "master_gain": first.get("master_gain"),
            "stop": bool(first.get("stop")) and elapsed_seconds >= float(first["t"]),
        }
    if elapsed_seconds >= float(ordered[-1]["t"]):
        last = ordered[-1]
        return {
            "gains": dict(last.get("gains", {})),
            "master_gain": last.get("master_gain"),
            "stop": bool(last.get("stop")),
        }
    for left, right in zip(ordered, ordered[1:], strict=False):
        t0 = float(left["t"])
        t1 = float(right["t"])
        if t0 <= elapsed_seconds <= t1:
            span = t1 - t0 or 1.0
            mix = (elapsed_seconds - t0) / span
            keys = set(left.get("gains", {})) | set(right.get("gains", {}))
            gains = {}
            for key in keys:
                start = float(left.get("gains", {}).get(key, 0.0))
                end = float(right.get("gains", {}).get(key, 0.0))
                gains[key] = start + (end - start) * mix
            master = None
            if left.get("master_gain") is not None and right.get("master_gain") is not None:
                master = float(left["master_gain"]) + (float(right["master_gain"]) - float(left["master_gain"])) * mix
            return {"gains": gains, "master_gain": master, "stop": False}
    return {"gains": {}, "master_gain": None, "stop": False}
