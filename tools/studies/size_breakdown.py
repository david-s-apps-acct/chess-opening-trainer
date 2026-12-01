"""Where a part 2 chapter's size comes from: each move of the proposed chapter is counted under the reason for the
branch it belongs to (the user's own moves, or the change that added its branch, from changes.json).

  tools/.venv/bin/python -I tools/studies/size_breakdown.py jxlUhfFU
"""
import io, json, os, sys, collections
import chess, chess.pgn

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import DATA as HERE
D = os.path.join(HERE, sys.argv[1] + '.part2')
changes = json.load(open(os.path.join(D, 'changes.json')))
before = {}
pg = io.StringIO(open(os.path.join(D, 'before.pgn')).read())
while (g := chess.pgn.read_game(pg)) is not None: before[g.headers['ChapterName']] = g

def keys(game):
    out = set()
    def w(n, k):
        for c in n.variations:
            kk = k + [c.san()]; out.add(' '.join(kk)); w(c, kk)
    w(game, []); return out

def reason(chapter, line, move):
    for c in changes:
        if c['chapter'] == chapter and c['line'] == line and c['move'] == move and c['kind'] in ('add', 'mistake', 'mistake-format'):
            d = c['detail']
            if c['kind'].startswith('mistake'): return 'mistake branches (with refutations)'
            if 'master games' in d and 'alternative' in d: return 'one-move alternatives'
            if 'master games' in d: return "masters' replies (10%+) and their lines"
            if 'not rarely reached' in d: return 'club replies (not rarely reached) and their lines'
            if 'testing' in d: return 'testing club replies and their lines'
            if 'main move' in d: return 'your main moves, extending your lines'
    return 'other added'

for name in sorted(os.listdir(D)):
    if not name.endswith('.pgn') or name == 'before.pgn': continue
    new = chess.pgn.read_game(open(os.path.join(D, name)))
    chapter = new.headers.get('Event')
    side = chess.WHITE if before[chapter].headers.get('Orientation') == 'white' else chess.BLACK
    old = keys(before[chapter])
    moves, positions = collections.Counter(), collections.Counter()
    def w(n, b, k, why):
        for c in n.variations:
            kk = k + [b.san(c.move)]; key = ' '.join(kk)
            r = why
            if r is None:
                r = 'your existing moves' if key in old else reason(chapter, chess.Board().variation_san(b.move_stack) if b.move_stack else '(start)', b.san(c.move))
                if key in old: r_child = None
                else: r_child = r
            else: r_child = r
            moves[r] += 1
            if b.turn == side: positions[r] += 1
            b.push(c.move); w(c, b, kk, r_child); b.pop()
    w(new, chess.Board(), [], None)
    print(f'\n{chapter}: {sum(moves.values())} moves, {sum(positions.values())} of your positions')
    for r, n in moves.most_common():
        print(f'  {positions[r]:4} positions  {n:4} moves   {r}')
