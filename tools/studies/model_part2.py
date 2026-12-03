"""Part 2 of the process (SPEC.md, Opening studies): brings each chapter of a study to the model study's moves and
positions, keeping the user's main moves, and lists every change for the user's decisions.

  tools/.venv/bin/python -I tools/studies/model_part2.py jxlUhfFU
Writes pgn/<studyId>.part2/<chapter>.pgn (the proposed chapter) and changes.json (the changes, for the report).

Data: Stockfish (depth 20 for the study side's moves and quiet positions, 14 for loss checks), masters statistics,
and Lichess statistics at the user's setting (1200-1800, blitz and rapid), fetched with the study token from the
Keychain; saved, dated, in pgn/ (engine-cache.json, masters-cache.json, lichess-cache.json; see common.py).
"""
import copy, io, json, os, shutil, ssl, subprocess, sys, time, urllib.error, urllib.request
import certifi, chess, chess.engine, chess.pgn
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lichess_api as L
from common import DATA as HERE, OPENINGS, Cache
STUDY = sys.argv[1]
OUTDIR = os.path.join(HERE, STUDY + '.part2'); os.makedirs(OUTDIR, exist_ok=True)
TLS = ssl.create_default_context(cafile=certifi.where())
RATINGS, SPEEDS = '1200,1400,1600,1800', 'blitz,rapid'
DEPTH = 20
SOUND, MISTAKE, BLUNDER, ALT_GAP, FORCING = 0.5, 1.0, 2.0, 0.2, 0.5
MASTERS_SHARE, MASTERS_MIN, LICHESS_SHARE, REACH = 0.10, 20, 0.05, 0.01
MISTAKE_SHARE = 0.10  # a common club mistake: played in 10% or more of games at the user's level (the user's decision,
                      # 2 December 2026, raising it from 5%; no cap per position)
MIN_MAIN, MIN_SIDE, MAX_MOVE = 10, 0, 20  # side lines: the study side's answer, then the first quiet position (no minimum)
COMMON = 0.20      # a club reply this common is always included (the user's decision, 2 December 2026)
MAIN_SHARE = 0.40  # besides the opponent's main reply, one this common in master games also leads a main line; every
                   # other reply gets only the study side's answer (the user's decisions, 2 December 2026)

masters_cache, lichess_cache = Cache('masters-cache.json'), Cache('lichess-cache.json')
token = subprocess.run(['security', 'find-generic-password', '-a', 'catonboard', '-s', 'lichess-study-write', '-w'],
                       capture_output=True, text=True, check=True).stdout.strip()
last = [0.0]

def fetch(url, auth):
    while True:
        wait = last[0] + 2.0 - time.time()
        if wait > 0: time.sleep(wait)
        last[0] = time.time()
        headers = {'User-Agent': 'chess-opening-trainer-studies'}
        if auth: headers['Authorization'] = f'Bearer {token}'
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30, context=TLS) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429: raise
            print('Lichess asked to slow down: waiting a minute', flush=True); time.sleep(61)

def play(board): return ','.join(m.uci() for m in board.move_stack)
def masters(board):
    k = board.epd(); v = masters_cache.get(k)
    if v is None:
        v = masters_cache.put(k, fetch('https://explorer.lichess.org/masters?topGames=0&moves=12&play=' + play(board), False)); stats['lookups'] += 1
    return v
def lichess(board):
    k = board.epd(); v = lichess_cache.get(k)
    if v is None:
        v = lichess_cache.put(k, fetch(f'https://explorer.lichess.org/lichess?variant=standard&speeds={SPEEDS}&ratings={RATINGS}&moves=15&topGames=0&recentGames=0&play=' + play(board), True))
        stats['lookups'] += 1
    return v

tot = lambda m: m['white'] + m['draws'] + m['black']
def std(board, uci):
    m = chess.Move.from_uci(uci)
    if board.piece_type_at(m.from_square) == chess.KING and board.piece_type_at(m.to_square) == chess.ROOK and board.color_at(m.to_square) == board.turn:
        return chess.Move(m.from_square, chess.square(6 if chess.square_file(m.to_square) == 7 else 2, chess.square_rank(m.from_square)))
    return m
def shares(board, stats):
    """[(move, share, games)], most played first."""
    if not stats or not stats.get('moves'): return [], 0
    T = sum(tot(m) for m in stats['moves']) or 1
    out = []
    for m in stats['moves']:
        try: out.append((std(board, m['uci']), tot(m) / T, tot(m)))
        except Exception: pass
    return out, T

engine = chess.engine.SimpleEngine.popen_uci(shutil.which('stockfish'))
engine.configure({'Threads': max(1, (os.cpu_count() or 2) - 2), 'Hash': 512})
engine_cache = Cache('engine-cache.json', engine=engine.id.get('name', 'Stockfish'), save_every=5)
LOSS_DEPTH = 14  # the user's decision: club-level errors show within a few moves, and the thresholds are large
TIME_CAP = {DEPTH: 4.0, LOSS_DEPTH: 1.0}  # seconds: winning positions can take far longer to reach the depth
stats = {'analyses': 0, 'lookups': 0, 'saved': 0}
def _save_engine(force=False): engine_cache.save()
def _store(board, depth, n, key):
    info = engine.analyse(board, chess.engine.Limit(depth=depth, time=TIME_CAP[depth]), multipv=n)
    v = engine_cache.put(key, [(i['pv'][0].uci(), i['score'].relative.score(mate_score=1000) / 100, ' '.join(m.uci() for m in i['pv'][:10])) for i in info if i.get('pv')])
    stats['analyses'] += 1
    if stats['analyses'] % 50 == 0: progress()
    return v
def ev(board, n=3):
    """[(move uci, eval for the side to move, pv uci)], best first: one depth-20 analysis with the best 3 moves per
    position, reused for every question about it (older single- or two-line analyses are used where enough)."""
    f = board.fen()
    for k in ['|3'] + (['|2'] if n <= 2 else []) + (['|1'] if n == 1 else []):
        v = engine_cache.get(f + k)
        if v is not None: return v
    return _store(board, DEPTH, 3, f + '|3')
def value(board):
    """The evaluation for the side to move: any saved analysis, or a quicker one at LOSS_DEPTH."""
    if board.is_checkmate(): return -10.0
    if board.is_game_over(): return 0.0
    f = board.fen()
    for k in ('|3', '|2', '|1', '|v18', '|v14'):
        v = engine_cache.get(f + k)
        if v is not None: return v[0][1]
    return _store(board, LOSS_DEPTH, 1, f + '|v14')[0][1]
current = {'chapter': '', 'line': ''}
def progress():
    print(f"  {current['chapter']}: at {current['line'][-60:]} | {stats['analyses']} new analyses, {stats['lookups']} new lookups", flush=True)
def loss(board, move):
    b = board.copy(); b.push(move)
    return max(0.0, round(value(board) - (-value(b)), 2))

def san_line(board): return chess.Board().variation_san(board.move_stack) if board.move_stack else '(start)'
def add_arrow(node, color, frm, to):
    arrows = list(node.arrows())
    if any((a.tail, a.head) == (frm, to) for a in arrows): return  # already drawn (e.g. by the user)
    node.set_arrows(arrows + [chess.svg.Arrow(frm, to, color=color)])
import chess.svg

changes = []
CHOICES = json.load(open(os.path.join(OUTDIR, 'choices.json'))) if os.path.exists(os.path.join(OUTDIR, 'choices.json')) else {}  # the user's main moves where the study has none: {'line': 'SAN'}
KEEP = set(json.load(open(os.path.join(OUTDIR, 'keep.json')))) if os.path.exists(os.path.join(OUTDIR, 'keep.json')) else set()
# the user's vetoes: lines ("1. e4 e5 2. Nf3 Nc6 3. Bb5 a6 4. Ba4 Nf6 5. O-O Be7 6. d4") kept with everything after them
def vetoed(board, mv):
    b = board.copy(); b.push(mv); line = chess.Board().variation_san(b.move_stack)
    return any(line == k or line.startswith(k + ' ') for k in KEEP)
def note(chapter, kind, line, move, detail=''):
    changes.append({'chapter': chapter, 'kind': kind, 'line': line, 'move': move, 'detail': detail})

def only_move_next(board):
    """After the opponent's best reply, does the study side have an only move?"""
    if board.is_game_over(): return False
    b = board.copy(); b.push(chess.Move.from_uci(ev(board, 1)[0][0]))
    if b.is_game_over(): return False
    o = ev(b, 2)
    return len(o) > 1 and o[0][1] - o[1][1] >= FORCING

def mistake_nag(l): return chess.pgn.NAG_BLUNDER if l >= BLUNDER else chess.pgn.NAG_MISTAKE if l >= MISTAKE else chess.pgn.NAG_DUBIOUS_MOVE
def marked(c): return bool(c.nags & {2, 4, 6})   # the user's ?, ?? or ?!

NAMES = {e: n for c, n, _, e in json.load(open(OPENINGS))}
def named_opening(board, mv):
    """The Lichess name a move leads into, if it's a new name (e.g. 3...Nc6, the Stafford Gambit), else None."""
    b = board.copy(); b.push(mv); n = NAMES.get(b.epd())
    return n if n and n != NAMES.get(board.epd()) else None

def rare_mistakes(chapter, board, lst, side):
    """The rarer club mistakes here (5% to 10% of games at the user's level, losing 1.0 or more): not branches, but
    recorded with their share, loss and refutation so the comment on this position can mention each one (the user's
    decision, 2 December 2026)."""
    for mv, s, n in lst:
        if not (LICHESS_SHARE <= s < MISTAKE_SHARE): continue
        l = loss(board, mv)
        if l < MISTAKE: continue
        b = board.copy(); b.push(mv)
        ref = '' if b.is_game_over() else b.san(chess.Move.from_uci(ev(b, 1)[0][0]))
        whose = 'your' if board.turn == side else "opponent's"
        note(chapter, 'rare-mistake', san_line(board), board.san(mv),
             f"{whose} rarer mistake ({s:.0%}, loses {l}, {'??' if l >= BLUNDER else '?'}); refutation {ref}")

def refutation(node, board, chapter, side, old=None):
    """After a mistake (node, position board): the punishing reply marked !, with a green arrow on the mistake; more
    moves only while the punishing side keeps having an only move (at most 3 of its moves); ends on its move.
    old: the user's own mistake node; its refutation is kept, as written, when it still ends clearly better (by 1.0
    or more) for the punishing side, even where Stockfish's line differs (the user's decision, 2 December 2026).
    After the study side's own mistake, only the single refutation move is shown (its comment says how the advantage
    is exploited; the user's decision, 2 December 2026)."""
    own = board.turn != side   # the opponent punishes: the study side made the mistake
    if old is not None and old.variations:
        b, line, n = board.copy(), [], old
        while n.variations and not (own and line): n = n.variations[0]; line.append(n); b.push(n.move)
        end = value(b) if b.turn == board.turn else -value(b)
        if end >= MISTAKE:
            first = line[0].move; add_arrow(node, 'green', first.from_square, first.to_square)
            for i, u in enumerate(line):
                node = node.add_variation(u.move); node.comment = u.comment
                node.nags = {chess.pgn.NAG_GOOD_MOVE} if i == 0 else set()
            return
    b = board.copy()
    for k in range(3):
        if b.is_game_over(): return
        best = chess.Move.from_uci(ev(b, 1)[0][0])
        if k == 0: add_arrow(node, 'green', best.from_square, best.to_square)
        node = node.add_variation(best)
        if k == 0: node.nags.add(chess.pgn.NAG_GOOD_MOVE)
        b.push(best)
        if own: return
        if k == 2 or b.is_game_over() or not only_move_next(b): return
        reply = chess.Move.from_uci(ev(b, 1)[0][0]); node = node.add_variation(reply); b.push(reply)

OWNER = {}  # positions on a chapter's main line (from a first pass): EPD -> (chapter, its next main move, moves there)
OPENING_ALIASES = {'Alapin Sicilian': 'Sicilian Defense: Alapin Variation', 'London System': "Queen's Pawn Game: London System"}
OTHER_MAINS = set()  # for a Sidelines chapter: (moves so far, move) on the other chapters' main lines, left to them
SEEN = {}  # positions built in this chapter: EPD -> (node, line), for transpositions
SCOPE = {'start': 0, 'entry': 0}  # plies: where the study's opening starts, and the move entering this chapter
def in_study(p): return p + 1 >= SCOPE['start']   # the move at ply index p is within the study's opening
def in_chapter(p): return p + 1 > SCOPE['entry']  # past the chapter's entry move: the full rules apply

def opponent_mistakes(chapter, side, board, dst, src):
    """The opponent's common club mistakes at a position where the line otherwise doesn't continue here (before the
    chapter's entry move, or at a transposition), as mistake branches; the user's own refutation kept where it wins."""
    lst, lT = shares(board, lichess(board)); reds = 0
    rare_mistakes(chapter, board, lst, side)
    for mv, s_, n in lst:
        if s_ < MISTAKE_SHARE or any(c.move == mv for c in dst.variations): continue
        if s_ >= COMMON and named_opening(board, mv): continue   # a named unsound opening has its own chapter
        l = loss(board, mv)
        if l >= MISTAKE:
            old = next((c for c in (src.variations if src is not None else []) if c.move == mv), None)
            m = dst.add_variation(mv); m.nags = {mistake_nag(l)}
            if old is not None: m.comment = old.comment
            if reds < 2 and dst.parent is not None: add_arrow(dst, 'red', mv.from_square, mv.to_square); reds += 1
            b = board.copy(); b.push(mv); refutation(m, b, chapter, side, old)
            if old is None or mistake_nag(l) not in old.nags:
                note(chapter, 'mistake', san_line(board), board.san(mv), f'common mistake ({s_:.0%} of your level, loses {l})')

def build(chapter, side, src, dst, board, reach, main, user):
    """src: the user's node (or None past its end); dst: the new node. Recurses over the position after dst."""
    move_no = board.fullmove_number
    current['chapter'], current['line'] = chapter, san_line(board)
    if board.is_game_over(): return
    p = len(board.move_stack)
    # A transposition within the chapter: the position was already built along an earlier line, so this line ends
    # here (on the study side's move: its main move from the earlier line is added when it's the study side's turn).
    k = board.epd()
    if in_study(p) and k in SEEN:
        first, where = SEEN[k]
        if board.turn == side and first.variations: dst.add_variation(first.variations[0].move)
        dropped = ' (your moves after it dropped)' if src is not None and src.variations and board.turn != side else ''
        note(chapter, 'transposes', san_line(board), '', f'transposes to {where}{dropped}')
        return
    if in_study(p): SEEN[k] = (dst, san_line(board))
    # A transposition into another chapter's main line (past this chapter's entry move): the line ends here, after the
    # study side's move, naming that chapter; a position on several chapters' main lines belongs to the first in the
    # study (the user's decision, 2 December 2026).
    path = ' '.join(m.uci() for m in board.move_stack)
    if p >= SCOPE['entry'] and k in OWNER and OWNER[k][0] != chapter and OWNER[k][2] != path:
        # (only a true transposition, a different move order: chapters sharing their first moves keep them in full)
        other, nxt, _ = OWNER[k]
        end = dst.add_variation(chess.Move.from_uci(nxt)) if board.turn == side and nxt else dst
        end.comment = ((end.comment + ' ') if end.comment else '') + f'Transposes to the {other}.'
        # The opponent's common mistakes there are still shown (e.g. a trap the study side's move sets).
        if end is dst and board.turn != side: opponent_mistakes(chapter, side, board, dst, src)
        elif end is not dst:
            board.push(end.move); opponent_mistakes(chapter, side, board, end, None); board.pop()
        note(chapter, 'transposes', san_line(board), '', f'transposes to the {other} chapter')
        return
    if not in_study(p) or (board.turn != side and not in_chapter(p)):
        # Outside the study's opening, or White's moves up to this chapter's entry: the user's moves only (other
        # openings and other chapters aren't this chapter's business); club mistakes are still shown within the study.
        shared = {mv: s_ for mv, s_, n in shares(board, lichess(board))[0]} if board.turn != side else {}
        if in_study(p) and board.turn != side:
            mst_, mT_ = shares(board, masters(board)); mshare = {mv: s_ for mv, s_, n in mst_} if mT_ >= MASTERS_MIN else {}
        for i, c in enumerate(src.variations if src is not None else []):
            # The user's own deviations from the chapter's line before its entry move: kept only when the model wants
            # them (10% or more of master games, or not rarely reached), or the user vetoed the deletion.
            if (i > 0 and in_study(p) and board.turn != side and mshare.get(c.move, 0) < MASTERS_SHARE
                    and reach * shared.get(c.move, 0) < REACH and not vetoed(board, c.move)):
                note(chapter, 'delete', san_line(board), board.san(c.move), f"white move not in the model (Lichess {shared.get(c.move, 0):.0%}, masters {mshare.get(c.move, 0):.0%})")
                continue
            node = dst.add_variation(c.move); node.comment, node.nags = c.comment, set(c.nags); node.set_arrows(c.arrows())
            r = reach * shared.get(c.move, 0) if board.turn != side else reach  # the opponent's moves count toward rarity from move 1
            common = board.turn != side and in_study(p) and mshare.get(c.move, 0) >= MAIN_SHARE
            board.push(c.move); build(chapter, side, c, node, board, r, main and (i == 0 or common), user); board.pop()
        if in_study(p) and board.turn != side: opponent_mistakes(chapter, side, board, dst, src)
        return
    if board.turn == side:
        kids = list(src.variations) if src is not None else []
        # The user's main move is their first move without a mark: a move they marked ?, ?? or ?! is never their
        # recommendation (e.g. 15...g5?? in their Marshall chapter, there to warn), only a mistake branch.
        main_src = next((c for c in kids if not marked(c)), None)
        others = [c for c in kids if c is not main_src]
        if main_src is not None:
            mainmove = main_src.move
        else:
            mst, mT = shares(board, masters(board))
            best = chess.Move.from_uci(ev(board, 1)[0][0])
            mainmove = mst[0][0] if mT >= MASTERS_MIN and mst and loss(board, mst[0][0]) < SOUND else best
            if san_line(board) in CHOICES: mainmove = board.parse_san(CHOICES[san_line(board)])
            note(chapter, 'add', san_line(board), board.san(mainmove), 'main move (your choice)' if san_line(board) in CHOICES else 'main move (extending the line)')
        l = loss(board, mainmove)
        if l >= SOUND: note(chapter, 'decide', san_line(board), board.san(mainmove), f'your main move loses {l}: replace?')
        node = dst.add_variation(mainmove)
        if main_src is not None: node.comment, node.nags = main_src.comment, set(main_src.nags); node.set_arrows(main_src.arrows())
        lst, lT = shares(board, lichess(board))
        mst, mT = shares(board, masters(board))
        done = {mainmove}
        # The user's alternatives: sound -> one move; a common mistake -> mistake branch; otherwise deleted.
        for c in others:
            done.add(c.move); l = loss(board, c.move); s = next((x[1] for x in lst if x[0] == c.move), 0)
            if marked(c) and l < SOUND:
                note(chapter, 'mark', san_line(board), board.san(c.move), f"your mark {''.join({2: '?', 4: '??', 6: '?!'}[x] for x in c.nags if x in (2, 4, 6))} but it loses only {l}: kept as a sound alternative, the mark removed")
            if (s >= MISTAKE_SHARE and l >= MISTAKE) or (marked(c) and l >= SOUND):   # common, or marked by the user
                n = dst.add_variation(c.move); n.comment = c.comment; n.nags = {mistake_nag(l)}
                if dst.parent is not None: add_arrow(dst, 'red', c.move.from_square, c.move.to_square)
                b = board.copy(); b.push(c.move); refutation(n, b, chapter, side, c)
                if mistake_nag(l) not in c.nags:
                    note(chapter, 'mistake-format', san_line(board), board.san(c.move), f'your own mistake ({s:.0%}, loses {l}): mistake branch')
            elif l < SOUND:
                n = dst.add_variation(c.move); n.comment = c.comment
                if c.variations: note(chapter, 'trim', san_line(board), board.san(c.move), f'sound alternative (loses {l}): kept as one move')
            else:
                note(chapter, 'delete', san_line(board), board.san(c.move), f'your alternative loses {l}, not a common mistake')
        # New one-move alternatives: within 0.2 of best and played in 10%+ of master games (at most 2); none for the
        # move that defines the study's opening (e.g. 2...e6 in the Queen's Gambit Declined), whose alternatives are
        # other openings.
        if mT >= MASTERS_MIN and p != SCOPE['start'] - 1:
            best_v = value(board); alts = 0
            for mv, s, n in mst:
                if mv in done or s < MASTERS_SHARE or alts >= 2: continue
                if loss(board, mv) <= ALT_GAP:
                    dst.add_variation(mv); done.add(mv); alts += 1
                    note(chapter, 'add', san_line(board), board.san(mv), f'one-move alternative ({s:.0%} of master games)')
        # The study side's own common mistakes not yet shown (the rarer ones only recorded, for the comment).
        reds = 0
        rare_mistakes(chapter, board, [x for x in lst if x[0] not in done], side)
        for mv, s, n in lst:
            if mv in done or s < MISTAKE_SHARE: continue
            l = loss(board, mv)
            if l >= MISTAKE:
                m = dst.add_variation(mv); m.nags = {mistake_nag(l)}; done.add(mv)
                if reds < 2 and dst.parent is not None: add_arrow(dst, 'red', mv.from_square, mv.to_square); reds += 1
                b = board.copy(); b.push(mv); refutation(m, b, chapter, side)
                note(chapter, 'mistake', san_line(board), board.san(mv), f'your common mistake ({s:.0%}, loses {l})')
        board.push(mainmove)
        build(chapter, side, main_src, node, board, reach, main, user)
        board.pop()
    else:
        kids = list(src.variations) if src is not None else []
        # End of a line: at a quiet position past the minimum depth, once the user's own moves have run out.
        minimum = MIN_MAIN if main else MIN_SIDE
        if not kids and (move_no > MAX_MOVE or (move_no > minimum and not only_move_next(board))): return
        lst, lT = shares(board, lichess(board))
        mst, mT = shares(board, masters(board))
        share_l = {mv: s for mv, s, n in lst}; share_m = {mv: s for mv, s, n in mst}
        wanted = {}
        for mv, s, n in (mst[:3] if mT >= MASTERS_MIN else []):
            if s >= MASTERS_SHARE: wanted[mv] = f'{s:.0%} of master games'
        for mv, s, n in lst:
            if reach * s >= REACH and mv not in wanted: wanted[mv] = f'not rarely reached ({reach * s:.1%} of your games)'
            # A common club reply (20% or more at the user's level), however rarely the position is reached: the same
            # test of "common" as for chapters and main lines (the user's decision, 2 December 2026).
            if s >= COMMON and mv not in wanted: wanted[mv] = f'common club reply ({s:.0%} of your level)'
        mistakes, gambits = {}, {}
        rare_mistakes(chapter, board, lst, side)
        for mv, s, n in lst:
            if s >= LICHESS_SHARE:
                l = loss(board, mv)
                if l >= MISTAKE and s >= COMMON and named_opening(board, mv):
                    # A named, popular unsound opening (e.g. the Stafford Gambit, 38% of club games): a full line, as
                    # its own chapter, with the study side's traps as mistake branches (the user's decision, 2 Dec 2026)
                    gambits[mv] = (s, l); wanted[mv] = f'named unsound opening {named_opening(board, mv)} ({s:.0%} of your level, loses {l})'
                elif l >= MISTAKE:
                    if s >= MISTAKE_SHARE: mistakes[mv] = (s, l)
                    wanted.pop(mv, None)   # a losing move is never a normal reply; under 10% it's left out
                elif mv not in wanted:
                    # testing: club players' natural reply (their most played move) then loses 1.0 or more
                    b = board.copy(); b.push(mv)
                    nat, _ = shares(b, lichess(b))
                    if nat and loss(b, nat[0][0]) >= MISTAKE: wanted[mv] = f'testing ({s:.0%}; the natural {b.san(nat[0][0])} loses)'
        # The opponent's moves the user marked ?, ?? or ?! that lose 0.5 or more stay, as mistake branches, however rare.
        for c in kids:   # (and those the user keeps by veto, e.g. 4...dxe5 in the Philidor's Opera Game line)
            if (marked(c) or vetoed(board, c.move)) and c.move not in mistakes and c.move not in gambits:
                l = loss(board, c.move)
                if l >= SOUND: mistakes[c.move] = (share_l.get(c.move, 0), l); wanted.pop(c.move, None)
        # Where the data is too thin for any reply to qualify (few master games, rarely reached) but the line must go
        # on (before the minimum depth, or still forcing): one reply carries it, the user's own if there is one,
        # else club players' most played move, else Stockfish's best.
        if not wanted and (move_no <= minimum or only_move_next(board)) and move_no <= MAX_MOVE:
            own = next((c.move for c in kids if c.move not in mistakes), None)
            club = next((mv for mv, s, n in lst if mv not in mistakes), None)
            mv = own or club or chess.Move.from_uci(ev(board, 1)[0][0])
            wanted[mv] = 'continues the line where the data is thin' + ('' if own else (' (club players\' most played)' if club else " (Stockfish's best)"))
        kept = []
        for c in kids:
            if c.move in mistakes: continue
            if (c.move in wanted or vetoed(board, c.move)) and (' '.join(m.uci() for m in board.move_stack), c.move.uci()) not in OTHER_MAINS:
                kept.append(c)
            else:
                note(chapter, 'delete', san_line(board), board.san(c.move), f"white move not in the model (Lichess {share_l.get(c.move, 0):.0%}, masters {share_m.get(c.move, 0):.0%})")
        here = ' '.join(m.uci() for m in board.move_stack)
        for mv in [m for m in wanted if (here, m.uci()) in OTHER_MAINS]: wanted.pop(mv)   # another chapter's line
        order = [c.move for c in kept] + [mv for mv in wanted if mv not in [c.move for c in kept]]
        reds = 0
        for mv in order:
            c = next((k for k in kept if k.move == mv), None)
            if c is None: note(chapter, 'add', san_line(board), board.san(mv), wanted[mv])
            node = dst.add_variation(mv)
            if c is not None: node.comment, node.nags = c.comment, set(c.nags); node.set_arrows(c.arrows())
            if mv in gambits:
                node.nags = {mistake_nag(gambits[mv][1])}
                if reds < 2 and dst.parent is not None: add_arrow(dst, 'red', mv.from_square, mv.to_square); reds += 1
            s = share_l.get(mv, 0)
            board.push(mv)
            build(chapter, side, c, node, board, reach * (s if lT else 1), (main and (mv == order[0] or share_m.get(mv, 0) >= MAIN_SHARE)) or mv in gambits, user)
            board.pop()
        for mv, (s, l) in sorted(mistakes.items(), key=lambda x: -x[1][0]):
            old = next((k for k in kids if k.move == mv), None)
            m = dst.add_variation(mv); m.nags = {mistake_nag(l)}
            if old is not None: m.comment = old.comment
            if reds < 2 and dst.parent is not None: add_arrow(dst, 'red', mv.from_square, mv.to_square); reds += 1
            b = board.copy(); b.push(mv); refutation(m, b, chapter, side, old)
            if old is None or mistake_nag(l) not in old.nags:
                note(chapter, 'mistake' if old is None else 'mistake-format', san_line(board), board.san(mv), f'common mistake ({s:.0%} of your level, loses {l})')

pgn_text = L.study_pgn(STUDY)
open(os.path.join(OUTDIR, 'before.pgn'), 'w').write(pgn_text)
games = []
pg = io.StringIO(pgn_text)
while (g := chess.pgn.read_game(pg)) is not None: games.append(g)
games = [g for g in games if '(ignore)' not in g.headers.get('ChapterName', '')]  # chapters the user marks "(ignore)" are left alone
# Merges from the part 1 plan (merges.json: {"target chapter": ["merged chapter", ...]}): the merged chapters' moves are
# added to the target's before building, and they're not built themselves (deleted after the apply).
MERGES = json.load(open(os.path.join(OUTDIR, 'merges.json'))) if os.path.exists(os.path.join(OUTDIR, 'merges.json')) else {}
def merge_into(dst, src):
    for c in src.variations:
        d = next((x for x in dst.variations if x.move == c.move), None)
        if d is None:
            d = dst.add_variation(c.move); d.nags = set(c.nags); d.comment = c.comment; d.set_arrows(c.arrows())
        merge_into(d, c)
by_name = {g.headers['ChapterName']: g for g in games}
for target, sources in MERGES.items():
    for src_name in sources:
        if src_name in by_name and target in by_name: merge_into(by_name[target], by_name[src_name])
games = [g for g in games if g.headers['ChapterName'] not in {s_ for v in MERGES.values() for s_ in v}]
# The user's lines that lead into another chapter's main line belong to that chapter (e.g. anti-Marshall lines, 8.a4,
# in the user's old Marshall chapter go to the Anti-Marshall chapter): moved there before building.
def node_at(game, moves):
    n = game
    for mv in moves:
        n = next((c for c in n.variations if c.move == mv), None)
        if n is None: return None
    return n
for a in games:
    own = list(a.mainline_moves())
    for b in games:
        if b is a: continue
        line = list(b.mainline_moves())
        for i, mv in enumerate(line):
            if i < len(own) and own[i] == mv: continue          # still on A's own main line
            if line[:i] != own[:i]: break                       # B has left A's main line earlier: nothing more to check
            na, nb = node_at(a, line[:i]), node_at(b, line[:i])
            c = next((x for x in na.variations if x.move == mv), None) if na is not None else None
            if c is None or nb is None: break
            d = next((x for x in nb.variations if x.move == mv), None)
            if d is None: d = nb.add_variation(mv); d.nags = set(c.nags); d.comment = c.comment; d.set_arrows(c.arrows())
            merge_into(d, c); na.remove_variation(c)
            print(f"moved the user's {chess.Board().variation_san(line[:i + 1])} from {a.headers['ChapterName']} to {b.headers['ChapterName']}", flush=True)
            break
def make(g, write):
        chapter = g.headers['ChapterName']; side = chess.WHITE if g.headers.get('Orientation') == 'white' else chess.BLACK
        new = chess.pgn.Game(); new.headers.clear(); new.headers['Event'] = chapter
        mine = [m.uci() for m in g.mainline_moves()]
        def shared(a, b):
            k = 0
            while k < len(a) and k < len(b) and a[k] == b[k]: k += 1
            return k
        others = [[m.uci() for m in x.mainline_moves()] for x in games if x is not g]
        # Where the study's opening starts: the first position along the chapter's main line that Lichess names for the
        # study's opening (or the chapter's, in a study of several openings, e.g. "Other openings (White)").
        study_name = g.headers.get('StudyName', '').split(' (')[0]
        openings = [OPENING_ALIASES.get(n, n) for n in (study_name, chapter) if n]
        names = {e: n for c, n, _, e in json.load(open(OPENINGS))}
        b = chess.Board(); start = 0
        for i, mv in enumerate(g.mainline_moves()):
            b.push(mv)
            if any(names.get(b.epd(), '').startswith(o) for o in openings): start = i + 1; break
        SCOPE['start'] = start or 1
        # Each chapter starts where its main line leaves the other chapters' (e.g. the Ruy Lopez (Black)'s Chigorin
        # at 8...d6, its Anti-Marshall at 8.a4); a Sidelines chapter takes everything from the opening's start that the
        # other chapters' main lines don't (the user's layout, 2 December 2026).
        sidelines = 'Sidelines' in chapter
        SCOPE['entry'] = SCOPE['start'] if sidelines or not others else max(shared(mine, o) for o in others) + 1
        OTHER_MAINS.clear()
        if sidelines:
            own = {(' '.join(mine[:i]), mine[i]) for i in range(len(mine))}
            for o in others: OTHER_MAINS.update((' '.join(o[:i]), o[i]) for i in range(len(o)) if (' '.join(o[:i]), o[i]) not in own)
        print(f"{chapter}: the study's opening starts at ply {SCOPE['start']}, the chapter's entry move is ply {SCOPE['entry']}", flush=True)
        new.comment = g.comment
        SEEN.clear()
        build(chapter, side, g, new, chess.Board(), 1.0, True, True)
        if not write: return new, SCOPE['entry']
        open(os.path.join(OUTDIR, chapter.replace(' ', '-').lower() + '.pgn'), 'w').write(str(new) + '\n')
        moves = yours = lines = 0; deepest = 0
        def count(n, b):
            nonlocal moves, yours, lines, deepest
            if not n.variations: lines += 1; deepest = max(deepest, b.fullmove_number)
            for c in n.variations:
                moves += 1; yours += b.turn == side
                b.push(c.move); count(c, b); b.pop()
        count(new, chess.Board())
        print(f'built {chapter}: {moves} moves, {yours} of the study side\'s positions, {lines} lines, deepest move {deepest}', flush=True)

# First pass: each chapter's main line, so that lines transposing into another chapter's main line can end there.
for g in games:
    new, entry = make(g, False); b = chess.Board(); n = new
    while n.variations:
        nxt = n.variations[0]
        if len(b.move_stack) >= entry and b.epd() not in OWNER: OWNER[b.epd()] = (g.headers['ChapterName'], nxt.move.uci(), ' '.join(m.uci() for m in b.move_stack))
        b.push(nxt.move); n = nxt
    if len(b.move_stack) >= entry and b.epd() not in OWNER: OWNER[b.epd()] = (g.headers['ChapterName'], None, ' '.join(m.uci() for m in b.move_stack))
changes.clear()
for g in games: make(g, True)
_save_engine(True)
engine.quit()
json.dump(changes, open(os.path.join(OUTDIR, 'changes.json'), 'w'), indent=1)
print(len(changes), 'changes')
