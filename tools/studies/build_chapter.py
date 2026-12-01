"""Builds a Caro-Kann Classical (3.Nc3) chapter for White as PGN: White plays the agreed moves, then the
masters' most played move (checked with Stockfish); Black's replies are the masters' moves with 10% or more
(in positions with enough games), most played first."""
import json, os, shutil, ssl, sys, time, urllib.request
import certifi, chess, chess.engine, chess.pgn

CTX = ssl.create_default_context(cafile=certifi.where())
OUT = sys.argv[1]
CACHE_FILE = OUT.replace('.pgn', '.masters.json')
cache = json.load(open(CACHE_FILE)) if os.path.exists(CACHE_FILE) else {}
last = [0.0]

def masters(board):
    key = board.epd()
    if key in cache: return cache[key]
    play = ','.join(m.uci() for m in board.move_stack)
    wait = last[0] + 2.0 - time.time()
    if wait > 0: time.sleep(wait)
    last[0] = time.time()
    url = 'https://explorer.lichess.org/masters?topGames=0&moves=12&play=' + play
    while True:
        try:
            r = json.load(urllib.request.urlopen(urllib.request.Request(url, headers={'User-Agent': 'chess-opening-trainer-bundle'}), timeout=30, context=CTX))
            break
        except urllib.error.HTTPError as e:
            if e.code != 429: raise
            print('waiting a minute', flush=True); time.sleep(61)
    cache[key] = r
    json.dump(cache, open(CACHE_FILE, 'w'))
    return r

tot = lambda m: m['white'] + m['draws'] + m['black']

def std(board, uci):
    m = chess.Move.from_uci(uci)
    if board.piece_type_at(m.from_square) == chess.KING and board.piece_type_at(m.to_square) == chess.ROOK and board.color_at(m.to_square) == board.turn:
        return chess.Move(m.from_square, chess.square(6 if chess.square_file(m.to_square) == 7 else 2, chess.square_rank(m.from_square)))
    return m

engine = chess.engine.SimpleEngine.popen_uci(shutil.which('stockfish'))
engine.configure({'Threads': max(1, (os.cpu_count() or 2) - 2), 'Hash': 512})

def evaluate(board, move=None):
    b = board.copy()
    if move: b.push(move)
    info = engine.analyse(b, chess.engine.Limit(depth=20))
    return info['score'].white().score(mate_score=10000) / 100, info.get('pv', [])

# White's agreed moves (SAN) by the moves so far.
FIXED = {
    'e4 c6 d4 d5': 'Nc3',
    'e4 c6 d4 d5 Nc3 dxe4': 'Nxe4',
    'e4 c6 d4 d5 Nc3 g6': 'e5',
    'e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5': 'Ng3',
    'e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5 Ng3 Bg6': 'h4',
    'e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5 Ng3 Bg6 h4 h6': 'Nf3',
    'e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5 Ng3 Bg6 h4 h6 Nf3 Nd7': 'h5',
    'e4 c6 d4 d5 Nc3 dxe4 Nxe4 Bf5 Ng3 Bg6 h4 h6 Nf3 Nd7 h5 Bh7': 'Bd3',
    'e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nd7': 'Ng5',
    'e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nd7 Ng5 Ngf6': 'Bd3',
    'e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nf6': 'Nxf6+',
}
# Black moves included however rare (traps), with their glyph.
EXTRA = {'e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nd7 Ng5 Ngf6 Bd3 h6': ('Ne6', None)}
ALSO = {'e4 c6 d4 d5 Nc3': 'g6'}  # Black replies included below the 10% bar
TRAPS = {'e4 c6 d4 d5 Nc3 dxe4 Nxe4 Nd7 Ng5 Ngf6 Bd3': 'h6'}

MAX_PLY, MIN_GAMES, BLACK_SHARE, MAX_REPLIES = 30, 60, 0.10, 3
notes = []

def san_line(board):
    b = chess.Board(); out = []
    for m in board.move_stack: out.append(b.san(m)); b.push(m)
    return ' '.join(out)

def grow(node, board):
    line = san_line(board)
    if board.is_game_over(): return
    side_line = line.startswith('e4 c6 d4 d5 Nc3 g6')
    # Main lines up to White's 12th move, side lines (3...g6) up to White's 8th: each line ends on White's move.
    if board.turn == chess.BLACK and board.ply() >= (15 if side_line else 23): return
    if board.turn == chess.WHITE:
        if line in FIXED: move = board.parse_san(FIXED[line]); why = 'agreed'
        elif line in EXTRA: move = board.parse_san(EXTRA[line][0]); why = 'trap'
        else:
            r = masters(board)
            if tot(r) >= MIN_GAMES and r['moves']: move = std(board, r['moves'][0]['uci']); why = 'masters'
            elif board.move_stack and board.ply() > 6:
                # Master games have run out after Black's move: White's reply from Stockfish ends the line.
                _, pv = evaluate(board); child = node.add_variation(pv[0]); return
            else: return
        # Stockfish check: the move against the engine's best.
        best, pv = evaluate(board)
        mine, _ = evaluate(board, move)
        if why == 'masters' and best - mine >= 0.5:
            # The masters' move loses 0.5 or more against Stockfish's best: Stockfish's move instead.
            notes.append(f'{line} | masters {board.san(move)} {mine:+.2f} replaced by Stockfish {board.san(pv[0])} {best:+.2f}')
            move, mine, why = pv[0], best, 'stockfish'
        if best - mine >= 0.3:
            notes.append(f'{line} | {board.san(move)} ({why}) {mine:+.2f}, engine best {board.san(pv[0])} {best:+.2f}')
        child = node.add_variation(move)
        board.push(move); grow(child, board); board.pop()
    else:
        r = masters(board)
        replies = []
        if tot(r) >= MIN_GAMES:
            T = tot(r)
            replies = [std(board, m['uci']) for m in r['moves'] if tot(m) / T >= BLACK_SHARE][:MAX_REPLIES]
        if line in ALSO and board.parse_san(ALSO[line]) not in replies: replies.append(board.parse_san(ALSO[line]))
        if line in TRAPS:
            trap = board.parse_san(TRAPS[line])
            if trap not in replies: replies.append(trap)
        for move in replies:
            child = node.add_variation(move)
            if line in TRAPS and move == board.parse_san(TRAPS[line]): child.nags.add(chess.pgn.NAG_BLUNDER)
            board.push(move); grow(child, board); board.pop()

game = chess.pgn.Game()
game.headers.clear()
game.headers['Event'] = 'Caro-Kann Defense: Classical (3.Nc3)'
board = chess.Board()
node = game
for san in 'e4 c6 d4 d5'.split():
    node = node.add_variation(board.parse_san(san)); board.push_san(san)
grow(node, board)
engine.quit()
open(OUT, 'w').write(str(game) + '\n')
print('\n'.join(notes) or 'All White moves within 0.3 of Stockfish\'s best.')
