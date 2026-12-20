"""Compact active release for scanner and adapter tests."""


def release(version, date, note):
    return {"version": version, "released_time": date, "release_note": {"en": note}, "arb": None, "active": True}
