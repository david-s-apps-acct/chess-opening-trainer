"""Applies a proposed chapter to Lichess safely (SPEC.md, Opening studies, Applying changes):

  1. saves the study as it is now (pgn/backups/<studyId>-<date>-<time>.pgn);
  2. stops if the chapter has changed since the review (the copy the proposal was built from), so nothing written
     meanwhile by the user or a study member is overwritten;
  3. removes duplicate arrows, then replaces the chapter's moves in place (its ID, and so the app's history, kept);
  4. fetches it back, waiting for Lichess to show the new version, and checks every move, mark, comment and arrow.

  tools/.venv/bin/python -I tools/studies/apply.py <studyId> "<chapter name>" <proposed.pgn> <reviewed-before.pgn>
Only after the user's "yes" in the chat.
"""
import datetime, io, os, sys, time
import chess, chess.pgn
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lichess_api as L
from common import DATA

def chapters(text):
    out, pg = {}, io.StringIO(text)
    while (g := chess.pgn.read_game(pg)) is not None: out[g.headers.get('ChapterName')] = g
    return out

import re
def text(comment):
    """A comment's words, without Lichess's embedded commands ([%cal …], [%csl …]), which Lichess moves to the end."""
    return ' '.join(re.sub(r'\[%[^\]]*\]', ' ', comment).split())

def signature(game):
    """Every move with its marks, comment text and arrows (each arrow once), in a comparable form."""
    out = [('', (), text(game.comment), ())]
    def walk(node, moves):
        for c in node.variations:
            m = moves + [c.san()]
            out.append((' '.join(m), tuple(sorted(c.nags)), text(c.comment), tuple(sorted({(a.tail, a.head, a.color) for a in c.arrows()}))))
            walk(c, m)
    walk(game, []); return sorted(out)

def dedupe_arrows(game):
    nodes = [game]
    while nodes:
        n = nodes.pop(); seen, keep = set(), []
        for a in n.arrows():
            if (a.tail, a.head) not in seen: seen.add((a.tail, a.head)); keep.append(a)
        if len(keep) != len(n.arrows()): n.set_arrows(keep)
        nodes += n.variations

def apply(study, name, proposed_path, reviewed_path):
    now_text = L.study_pgn(study)
    stamp = datetime.datetime.now().strftime('%Y-%m-%d-%H%M')
    os.makedirs(os.path.join(DATA, 'backups'), exist_ok=True)
    open(os.path.join(DATA, 'backups', f'{study}-{stamp}.pgn'), 'w').write(now_text)
    now, reviewed = chapters(now_text), chapters(open(reviewed_path).read())
    if name not in now: sys.exit(f'No chapter "{name}" in the study now: stopping.')
    if signature(now[name]) != signature(reviewed[name]):
        sys.exit(f'"{name}" has changed in Lichess since the review: stopping, nothing written. Review it again first.')
    chapter_id = now[name].headers['ChapterURL'].rsplit('/', 1)[1]
    proposed = chess.pgn.read_game(open(proposed_path)); proposed.headers.clear()
    dedupe_arrows(proposed)
    want = signature(proposed)
    L.call('POST', f'/api/study/{study}/{chapter_id}/moves', {'pgn': str(proposed)}, accept='*/*')
    for _ in range(12):  # Lichess can take a few seconds to show the new version
        time.sleep(3)
        got = chess.pgn.read_game(io.StringIO(L.call('GET', f'/api/study/{study}/{chapter_id}.pgn?comments=true&variations=true&orientation=true', accept='application/x-chess-pgn')))
        if signature(got) == want:
            print(f'"{name}" updated and checked: {len(want) - 1} moves, every mark, comment and arrow as proposed.'); return True
    have = set(signature(got)); print(f'"{name}" was sent, but Lichess shows something different:')
    print('  only in Lichess:', sorted(have - set(want))[:5]); print('  only in the proposal:', sorted(set(want) - have)[:5])
    return False

if __name__ == '__main__':
    if len(sys.argv) != 5: sys.exit(__doc__)
    sys.exit(0 if apply(*sys.argv[1:]) else 1)
