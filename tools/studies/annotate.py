"""Builds the annotated chapter from its moves (<chapter>.pgn) and comments (<chapter>.comments.json, keyed by
the moves from the start in SAN; "" is the description, before the first move): <chapter>.annotated.pgn.
Every comment's moves must exist in the chapter, and every move to comment is reported if it has none.

  tools/.venv/bin/python -I tools/studies/annotate.py pgn/caro-kann-classical.pgn
"""
import json, sys
import chess.pgn

PGN = sys.argv[1]
comments = json.load(open(PGN.replace('.pgn', '.comments.json')))
targets = json.load(open(PGN.replace('.pgn', '.targets.json')))
game = chess.pgn.read_game(open(PGN))

nodes = {}
def walk(node, moves):
    for child in node.variations:
        key = ' '.join(moves + [child.san()])
        nodes[key] = child
        walk(child, moves + [child.san()])
walk(game, [])

unknown = [k for k in comments if k and k not in nodes]
if unknown: sys.exit('Comments on moves not in the chapter:\n' + '\n'.join(unknown))
game.comment = comments.get('', '')
for key, text in comments.items():
    if key: nodes[key].comment = text
missing = [k for k in targets if k not in comments]
out = PGN.replace('.pgn', '.annotated.pgn')
open(out, 'w').write(str(game) + '\n')
print(f'{len(comments) - ("" in comments)} comments and the description written to {out}')
if missing: print('Moves to comment without one:\n' + '\n'.join(missing))
