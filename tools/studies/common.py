"""Shared by the study tools (SPEC.md, Opening studies): where the data lives, and the saved lookups.

The tools are in the repository (tools/studies/); everything about the user's studies (exports, backups, proposed
chapters, reports) and the saved lookups are in pgn/, which is kept out of git.

Saved lookups (pgn/*-cache.json) are dated: each entry is {"at": "YYYY-MM-DD", "data": ...}, and one older than
MAX_AGE_DAYS is fetched again (statistics change slowly; about yearly, like the bundle). Stockfish's analyses also
record the engine ("engine": e.g. "Stockfish 19"), and one from another engine is redone.
"""
import datetime, json, os

ROOT = os.path.normpath(os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', '..'))
DATA = os.path.join(ROOT, 'pgn')
OPENINGS = os.path.join(ROOT, 'data', 'openings.json')
MAX_AGE_DAYS = 365
FIRST_DATE = '2026-12-01'  # entries saved before lookups were dated

def today(): return datetime.date.today().isoformat()

class Cache:
    """A saved lookup file in pgn/, keyed by position (EPD or FEN)."""
    def __init__(self, name, engine=None, save_every=1):
        self.path = os.path.join(DATA, name)
        self.engine, self.save_every, self.unsaved = engine, save_every, 0
        raw = json.load(open(self.path)) if os.path.exists(self.path) else {}
        self.items = {k: v if isinstance(v, dict) and 'at' in v and 'data' in v else {'at': FIRST_DATE, 'data': v, **({'engine': 'Stockfish 19'} if engine else {})}
                      for k, v in raw.items()}
        if any(not (isinstance(v, dict) and 'at' in v and 'data' in v) for v in raw.values()): self.save()  # dated from now on
    def get(self, key):
        v = self.items.get(key)
        if v is None: return None
        if (datetime.date.fromisoformat(today()) - datetime.date.fromisoformat(v['at'])).days > MAX_AGE_DAYS: return None
        if self.engine and v.get('engine') != self.engine: return None
        return v['data']
    def put(self, key, data):
        self.items[key] = {'at': today(), 'data': data, **({'engine': self.engine} if self.engine else {})}
        self.unsaved += 1
        if self.unsaved >= self.save_every: self.save()
        return data
    def save(self):
        tmp = f'{self.path}.{os.getpid()}.tmp'   # one per process, so two tools saving at once can't collide
        json.dump(self.items, open(tmp, 'w')); os.replace(tmp, self.path); self.unsaved = 0
    def __len__(self): return len(self.items)
