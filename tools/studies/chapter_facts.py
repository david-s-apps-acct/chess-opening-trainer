"""The facts behind a chapter's comments, for every position in its PGN: the opening name (data/openings.json),
Stockfish 19's best 3 moves with their evaluations and lines (White's view), the threat (what the side that
just moved would play if it could move again), and the masters statistics (from the chapter's .masters.json).
Written to <chapter>.facts.json, keyed by the moves from the start (SAN), so comments can be rewritten later
without analyzing again.

  tools/.venv/bin/python -I tools/studies/chapter_facts.py pgn/caro-kann-classical.pgn
"""
import json, os, shutil, sys
import chess, chess.engine, chess.pgn

PGN = sys.argv[1]
FACTS = PGN.replace('.pgn', '.facts.json')
MASTERS = json.load(open(PGN.replace('.pgn', '.masters.json')))
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import OPENINGS
NAMES = {epd: (eco, name) for eco, name, _, epd in json.load(open(OPENINGS))}
DEPTH = 22

facts = json.load(open(FACTS)) if os.path.exists(FACTS) else {}
engine = chess.engine.SimpleEngine.popen_uci(shutil.which('stockfish'))
engine.configure({'Threads': max(1, (os.cpu_count() or 2) - 2), 'Hash': 512})

def score(s):
    w = s.white()
    return {'mate': w.mate()} if w.is_mate() else {'cp': w.score()}

def lines(board, n):
    out = []
    for info in engine.analyse(board, chess.engine.Limit(depth=DEPTH), multipv=n):
        pv = info.get('pv', [])
        out.append({'move': board.san(pv[0]) if pv else None, **score(info['score']), 'line': board.variation_san(pv[:10]) if pv else ''})
    return out

def masters(board):
    r = MASTERS.get(board.epd())
    if not r: return None
    t = lambda m: m['white'] + m['draws'] + m['black']
    T = t(r)
    return {'games': T, 'moves': [{'san': m['san'], 'share': round(100 * t(m) / T) if T else 0,
                                   'whiteScore': round(100 * (m['white'] + m['draws'] / 2) / t(m)) if t(m) else None}
                                  for m in r['moves'][:5]]}

named = None
def walk(node, board, moves, last_name):
    for child in node.variations:
        board.push(child.move)
        key = ' '.join(moves + [child.san()])
        name = NAMES.get(board.epd())
        if key not in facts:
            f = {'ply': board.ply(), 'toMove': 'white' if board.turn else 'black',
                 'name': name and f'{name[1]} ({name[0]})', 'newName': bool(name and name[1] != last_name),
                 'best': lines(board, 3) if not board.is_game_over() else [],
                 'masters': masters(board)}
            if not board.is_check() and not board.is_game_over():
                null = board.copy(); null.push(chess.Move.null())
                f['threat'] = lines(null, 1)[0] if not null.is_game_over() else None
            facts[key] = f
            json.dump(facts, open(FACTS, 'w'), indent=1, ensure_ascii=False)
            print(len(facts), key, flush=True)
        walk(child, board, moves + [child.san()], name[1] if name else last_name)
        board.pop()

game = chess.pgn.read_game(open(PGN))
walk(game, chess.Board(), [], None)
engine.quit()
print(f'{len(facts)} positions in {FACTS}')
