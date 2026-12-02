"""Part 3 (comments): the facts for every move of a study's chapters, from the study as it is in Lichess now, for
writing comments (SPEC.md, Opening studies, part 3). Uses and adds to the saved lookups in pgn/.

  tools/.venv/bin/python -I tools/studies/comment_facts.py jxlUhfFU
Writes pgn/<studyId>.part3/facts.json and prints, for each move: its key (the moves from the start, SAN), whether
the rules want a comment there (and why), the user's existing comment, the opening name where it first applies,
Stockfish's best 3 (the side to move's view), and the masters' and club players' (user's level) shares.
"""
import io, json, os, shutil, ssl, subprocess, sys, time, urllib.error, urllib.request
import certifi, chess, chess.engine, chess.pgn
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import lichess_api as L
from common import DATA, OPENINGS, Cache

STUDY = sys.argv[1]
OUT = os.path.join(DATA, STUDY + '.part3'); os.makedirs(OUT, exist_ok=True)
TLS = ssl.create_default_context(cafile=certifi.where())
NAMES = {e: (c, n) for c, n, _, e in json.load(open(OPENINGS))}
masters_cache, lichess_cache = Cache('masters-cache.json'), Cache('lichess-cache.json')
token = subprocess.run(['security', 'find-generic-password', '-a', 'catonboard', '-s', 'lichess-study-write', '-w'], capture_output=True, text=True, check=True).stdout.strip()
last = [0.0]
def fetch(url, auth):
    while True:
        w = last[0] + 2.0 - time.time()
        if w > 0: time.sleep(w)
        last[0] = time.time()
        h = {'User-Agent': 'chess-opening-trainer-studies', **({'Authorization': f'Bearer {token}'} if auth else {})}
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=h), timeout=30, context=TLS) as r: return json.load(r)
        except urllib.error.HTTPError as e:
            if e.code != 429: raise
            time.sleep(61)
def play(b): return ','.join(m.uci() for m in b.move_stack)
def masters(b):
    v = masters_cache.get(b.epd())
    return v if v is not None else masters_cache.put(b.epd(), fetch('https://explorer.lichess.org/masters?topGames=0&moves=12&play=' + play(b), False))
def lichess(b):
    v = lichess_cache.get(b.epd())
    return v if v is not None else lichess_cache.put(b.epd(), fetch('https://explorer.lichess.org/lichess?variant=standard&speeds=blitz,rapid&ratings=1200,1400,1600,1800&moves=15&topGames=0&recentGames=0&play=' + play(b), True))
def std(b, uci):
    m = chess.Move.from_uci(uci)
    if b.piece_type_at(m.from_square) == chess.KING and b.piece_type_at(m.to_square) == chess.ROOK and b.color_at(m.to_square) == b.turn:
        return chess.Move(m.from_square, chess.square(6 if chess.square_file(m.to_square) == 7 else 2, chess.square_rank(m.from_square)))
    return m
def shares(b, st):
    if not st or not st.get('moves'): return [], 0
    t = lambda m: m['white'] + m['draws'] + m['black']; T = sum(t(m) for m in st['moves']) or 1
    out = []
    for m in st['moves'][:5]:
        try: out.append((b.san(std(b, m['uci'])), round(100 * t(m) / T)))
        except Exception: pass
    return out, T
engine = chess.engine.SimpleEngine.popen_uci(shutil.which('stockfish'))
engine.configure({'Threads': max(1, (os.cpu_count() or 2) - 2), 'Hash': 512})
ecache = Cache('engine-cache.json', engine=engine.id.get('name', 'Stockfish'), save_every=5)
def ev(b):
    v = ecache.get(b.fen() + '|3')
    if v is None:
        info = engine.analyse(b, chess.engine.Limit(depth=20, time=4.0), multipv=3)
        v = ecache.put(b.fen() + '|3', [(i['pv'][0].uci(), i['score'].relative.score(mate_score=1000) / 100, ' '.join(m.uci() for m in i['pv'][:10])) for i in info if i.get('pv')])
    return v

games = []
pg = io.StringIO(L.study_pgn(STUDY)); open(os.path.join(OUT, 'before.pgn'), 'w').write(pg.getvalue())
while (g := chess.pgn.read_game(pg)) is not None: games.append(g)
games = [g for g in games if '(ignore)' not in g.headers.get('ChapterName', '')]  # chapters the user marks "(ignore)" are left alone
facts = {}
for g in games:
    chapter = g.headers['ChapterName']; side = chess.WHITE if g.headers.get('Orientation') == 'white' else chess.BLACK
    rows = []
    def walk(node, b, moves, main, last_name, depth_in_branch):
        for i, c in enumerate(node.variations):
            san = b.san(c.move); key = ' '.join(moves + [san]); ply = len(moves) + 1
            nb = b.copy(); nb.push(c.move)
            nm = NAMES.get(nb.epd()); new_name = nm and nm[1] != last_name
            is_main = main and i == 0
            why = []
            if ply <= 10: why.append('first five moves')
            if is_main: why.append('main line')
            if c.nags & {2, 4, 6}: why.append('mistake')
            if node.nags & {2, 4} or (c.nags & {1}): why.append('refutation')
            if b.turn == side and i > 0 and not c.variations and not (c.nags & {2, 4, 6}): why.append('one-move alternative')
            if not c.variations: why.append('end of line')
            if b.turn != side and i > 0 and not (c.nags & {2, 4, 6}): why.append('opponent alternative')
            best = ev(nb) if not nb.is_game_over() else []
            fb = chess.Board(nb.fen())
            def san_pv(pv):
                bb = chess.Board(nb.fen()); out = []
                for u in pv.split()[:8]:
                    mv = chess.Move.from_uci(u)
                    if mv not in bb.legal_moves: break
                    out.append(bb.san(mv)); bb.push(mv)
                return ' '.join(out)
            mst, mT = shares(nb, masters(nb)); lst, lT = shares(nb, lichess(nb))
            row = {'key': key, 'num': f"{(ply + 1) // 2}{'.' if ply % 2 else '...'}{san}", 'side_moved': 'study' if b.turn == side else 'opponent',
                   'why': why, 'user': c.comment.strip(), 'nags': sorted(c.nags), 'name': (nm and f'{nm[1]} ({nm[0]})') if new_name else None,
                   'best': [(fb.san(chess.Move.from_uci(m)) if chess.Move.from_uci(m) in fb.legal_moves else m, round(v, 2), san_pv(pv)) for m, v, pv in best],
                   'masters': (mT, mst), 'lichess': (lT, lst)}
            rows.append(row)
            walk(c, nb, moves + [san], is_main, nm[1] if nm else last_name, 0)
    walk(g, chess.Board(), [], True, None, 0)
    facts[chapter] = {'side': 'white' if side else 'black', 'url': g.headers.get('ChapterURL'), 'description': g.comment.strip(), 'rows': rows}
ecache.save(); engine.quit()
json.dump(facts, open(os.path.join(OUT, 'facts.json'), 'w'), indent=1, ensure_ascii=False)
for ch, f in facts.items():
    print(f"\n===== {ch} ({f['side']}) {f['url']}  description: {f['description']!r}")
    for r in f['rows']:
        print(f"[{r['num']}] {r['key']}")
        print(f"   why: {', '.join(r['why']) or '-'} | nags {r['nags']}" + (f" | NAME {r['name']}" if r['name'] else '') + (f" | USER: {r['user']!r}" if r['user'] else ''))
        print('   best (side to move): ' + '; '.join(f'{m} {v:+.2f} ({pv})' for m, v, pv in r['best']))
        print(f"   masters {r['masters'][0]}: {r['masters'][1]} | club {r['lichess'][0]}: {r['lichess'][1]}")
