"""The lite version of a study (SPEC.md, Opening studies, part 4): derived from the full study's chapters, so the
two stay in step. Same main moves; no alternatives; the opponent's most common one or two replies (club players at
the user's level); only blunders (??) as mistake branches, with their refutations; lines end at the first quiet
position (see QUIET_FROM) and at move 12 at most, where a line still sharp is marked for a comment referring to the
full study. Comments are written separately (simpler, new).

  tools/.venv/bin/python -I tools/studies/lite.py pgn/<studyId>.part3/<chapter>.pgn pgn/<studyId>.lite/<chapter>.pgn white|black

Prints each kept line and why it ended.
"""
import copy, os, sys
import chess, chess.pgn, chess.svg
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from common import Cache

SRC, OUT, SIDE = sys.argv[1], sys.argv[2], chess.WHITE if sys.argv[3] == 'white' else chess.BLACK
MAX_MOVE = 12
QUIET_FROM_MAIN, QUIET_FROM_SIDE = 8, 2   # a line may end at a quiet position from move 8 (main line), or 2 moves into a side line
SECOND_REPLY = 0.20                       # a second opponent reply is kept when club players choose it this often
FORCING = 0.5
lichess, engine = Cache('lichess-cache.json'), Cache('engine-cache.json', engine='Stockfish 19')

def club_share(board, move):
    st = lichess.get(board.epd())
    if not st or not st.get('moves'): return 0
    t = lambda m: m['white'] + m['draws'] + m['black']; T = sum(t(m) for m in st['moves']) or 1
    for m in st['moves']:
        mv = chess.Move.from_uci(m['uci'])
        if board.piece_type_at(mv.from_square) == chess.KING and board.piece_type_at(mv.to_square) == chess.ROOK:
            mv = chess.Move(mv.from_square, chess.square(6 if chess.square_file(mv.to_square) == 7 else 2, chess.square_rank(mv.from_square)))
        if mv == move: return t(m) / T
    return 0

def analysis(board):
    for k in ('|3', '|2', '|1'):
        v = engine.get(board.fen() + k)
        if v: return v
    return None

def forcing(board):
    """Study side to move here, or after the opponent's best reply: does it have an only move?"""
    b = board.copy()
    if b.turn != SIDE:
        a = analysis(b)
        if not a: return False
        b.push(chess.Move.from_uci(a[0][0]))
    a = analysis(b)
    return bool(a and len(a) > 1 and a[0][1] - a[1][1] >= FORCING)

full = chess.pgn.read_game(open(SRC))
lite = chess.pgn.Game(); lite.headers.clear()
report = []

def copy_node(src, dst_parent):
    n = dst_parent.add_variation(src.move); n.nags = set(src.nags); return n

def refutation(src, dst, board):
    """Copy a mistake branch's refutation as it is in the full study."""
    for c in src.variations[:1]:
        n = copy_node(c, dst)
        if c.nags & {1}: dst.set_arrows([chess.svg.Arrow(c.move.from_square, c.move.to_square, color='green')])
        board.push(c.move); refutation(c, n, board); board.pop()

def walk(src, dst, board, main, branch_moves):
    move_no = board.fullmove_number
    if not src.variations: report.append((chess.Board().variation_san(board.move_stack), 'end of the full line')); return
    if board.turn != SIDE and move_no > MAX_MOVE:
        report.append((chess.Board().variation_san(board.move_stack), 'move 12: still sharp' if forcing(board) else 'move 12'))
        dst.comment = '[sharp]' if forcing(board) else ''; return
    if board.turn != SIDE and (move_no > QUIET_FROM_MAIN if main else branch_moves >= QUIET_FROM_SIDE) and not forcing(board):
        report.append((chess.Board().variation_san(board.move_stack), 'quiet position')); return
    kids = src.variations
    if board.turn == SIDE:
        keep = [kids[0]] + [c for c in kids[1:] if c.nags & {4}]  # the main move, and own blunders (??)
    else:
        normal = [c for c in kids if not (c.nags & {2, 4, 6})]
        normal.sort(key=lambda c: -club_share(board, c.move))
        keep = normal[:1] + [c for c in normal[1:2] if club_share(board, c.move) >= SECOND_REPLY]
        keep += [c for c in kids if c.nags & {4}]  # the opponent's blunders (??)
    reds = []
    for i, c in enumerate(keep):
        n = copy_node(c, dst)
        if c.nags & {4}:
            reds.append(chess.svg.Arrow(c.move.from_square, c.move.to_square, color='red'))
            board.push(c.move); refutation(c, n, board); board.pop()
        else:
            board.push(c.move); walk(c, n, board, main and i == 0, branch_moves + (0 if main and i == 0 else 1)); board.pop()
    if reds and dst.parent is not None: dst.set_arrows(reds)

walk(full, lite, chess.Board(), True, 0)
os.makedirs(os.path.dirname(OUT), exist_ok=True)
open(OUT, 'w').write(str(lite) + '\n')
moves = yours = 0
def count(n, b):
    global moves, yours
    for c in n.variations: moves += 1; yours += b.turn == SIDE; b.push(c.move); count(c, b); b.pop()
count(lite, chess.Board())
print(f'{OUT}: {moves} moves, {yours} of the study side\'s positions')
for line, why in report: print(f'  {why:22} {line}')
