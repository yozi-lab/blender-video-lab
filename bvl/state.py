from datetime import datetime, timezone

from .storage import write_json


def status(folder, state, **details):
    info = dict(state=state, updated=datetime.now(timezone.utc).isoformat(), **details)
    write_json(folder / 'status.json', info)
    return info
