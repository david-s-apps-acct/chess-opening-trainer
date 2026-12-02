"""A file for the app's Merge backup (SPEC.md, Opening studies: data goes one way, from the studies to the app;
the study tools never read the app's data). It carries the study tools' saved Lichess statistics (at the user's
setting), masters statistics and Stockfish evaluations, and optionally moves the practice history of a chapter
that was moved or split (the history transfer), from a fresh backup the user saved.

  tools/.venv/bin/python -I tools/studies/merge_for_app.py pgn/merge-<date>.json
  tools/.venv/bin/python -I tools/studies/merge_for_app.py pgn/merge-<date>.json --backup trainer-….json \
      --transfer jxlUhfFU/PQMxxqxO=IKc8z1Gk

The app's merge keeps whichever copy of each position's statistics or evaluation is newer, and adds history
without replacing anything, so loading the file is safe at any time. Statistics are used by the app only while its
setting matches (1200–1800, blitz and rapid).
"""
import datetime, io, json, os, sys
import chess, chess.pgn
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import Cache
import lichess_api as L

GAMES_KEY = '1200,1400,1600,1800|blitz,rapid'  # the app's key for the user's setting (gamesKey in index.html)
ENGINE_V = 1                                    # the app's ENGINE.v: evaluations are kept as its own
def ms(date): return int(datetime.datetime.fromisoformat(date).timestamp() * 1000)

def statistics():
    move_stats = {}
    for name, part in (('lichess-cache.json', 'lichess'), ('masters-cache.json', 'masters')):
        for epd, v in Cache(name).items.items():
            if not isinstance(v['data'], dict) or 'moves' not in v['data']: continue
            entry = {**v['data'], 'at': ms(v['at'])}
            if part == 'lichess': entry['games'] = GAMES_KEY
            move_stats.setdefault(epd, {})[part] = entry
    return move_stats

def evaluations():
    evals = {}
    for key, v in Cache('engine-cache.json', engine='Stockfish 19').items.items():
        fen, kind = key.rsplit('|', 1)
        if kind != '3' or v.get('engine') != 'Stockfish 19' or not v['data']: continue
        sign = 1 if fen.split()[1] == 'w' else -1
        if any(abs(x[1]) >= 9.5 for x in v['data']): continue  # a mate: its distance isn't saved
        lines = [{'cp': round(sign * x[1] * 100), 'pv': x[2]} for x in v['data']]
        epd = chess.Board(fen).epd()
        evals[epd] = {'depth': 20, 'lines': lines, 'engine': 'Stockfish 19', 'v': ENGINE_V, 'at': ms(v['at'])}
    return evals

def transfer(backup, spec):
    """The old chapter's history keys re-labeled with each new chapter containing that position (shared opening
    moves go to every new chapter)."""
    old, new_study = spec.split('=')
    pg = io.StringIO(L.study_pgn(new_study)); trees = {}
    while (g := chess.pgn.read_game(pg)) is not None:
        cid = g.headers['ChapterURL'].rsplit('/', 1)[1]; keys = set()
        def walk(n, moves):
            for c in n.variations: m = moves + [c.san()]; keys.add(' '.join(m)); walk(c, m)
        walk(g, []); keys.add(''); trees[f'{new_study}/{cid}'] = keys
    out = {'positions': {}, 'lines': {}}
    for part in ('positions', 'lines'):
        for key, attempts in backup['history'][part].items():
            chapter, moves = key.split('|', 1)
            if chapter != old: continue
            bare = moves.replace(' (black)', '').replace(' (white)', '')
            for new, keys in trees.items():
                if bare in keys: out[part][f'{new}|{moves}'] = attempts
    return out

if __name__ == '__main__':
    if len(sys.argv) < 2: sys.exit(__doc__)
    out_path, args = sys.argv[1], sys.argv[2:]
    history, account = {'positions': {}, 'lines': {}}, None
    if '--backup' in args:
        backup = json.load(open(args[args.index('--backup') + 1])); account = backup.get('account')
        for spec in [args[i + 1] for i, a in enumerate(args) if a == '--transfer']:
            t = transfer(backup, spec)
            for part in history:   # several old chapters can share a position (e.g. the first moves): keep all their tries, the last 10
                for k, v in t[part].items():
                    both = history[part].get(k, []) + v
                    when = (lambda a: a.get('at') or 0) if part == 'positions' else (lambda a: a or 0)
                    history[part][k] = sorted({json.dumps(a, sort_keys=True): a for a in both}.values(), key=when)[-10:]
    merge = {'app': 'chess-opening-trainer', 'version': 7, 'exportedAt': datetime.datetime.now(datetime.timezone.utc).isoformat(),
             **({'account': account} if account else {}), 'history': history, 'moveStats': statistics(), 'evals': evaluations()}
    json.dump(merge, open(out_path, 'w'))
    print(f"{out_path}: statistics for {len(merge['moveStats'])} positions, evaluations for {len(merge['evals'])}, "
          f"history for {len(history['positions'])} positions and {len(history['lines'])} lines")
