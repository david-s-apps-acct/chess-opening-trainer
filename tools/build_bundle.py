#!/usr/bin/env python3
# Chess Opening Trainer by David Sharman. Copyright © 2026 David Sharman. AGPL-3.0-or-later with an
# attribution term (see LICENSE and NOTICE.md).
#
# Builds the data bundled with the app (see SPEC.md, Bundled data), in data/. Run from the repository's
# folder, about once a year:
#
#   tools/.venv/bin/python tools/build_bundle.py openings      the opening names (Lichess's chess-openings, CC0): data/openings.json
#   tools/.venv/bin/python tools/build_bundle.py walk          the 2,000 most common positions in Lichess games: data/positions.json
#   tools/.venv/bin/python tools/build_bundle.py fetch         their masters statistics and Stockfish evaluations: data/bundle.json
#
# fetch evaluates with Stockfish on this computer (Homebrew's: brew install stockfish), not Lichess's cloud
# evaluations, which Lichess limits to a few requests in a row without a token. walk needs a Lichess token (the Opening Explorer's Lichess games do; any personal token, no scopes): from the
# environment variable LICHESS_TOKEN, or asked for (hidden). Each step needs python-chess (and certifi, where
# Python has no certificates of its own), in tools/.venv (not published), set up once:
#
#   python3 -m venv tools/.venv && tools/.venv/bin/pip install chess certifi
#
# Requests are 2 s apart (as the app's), and wait a minute when Lichess asks. walk takes about an hour, fetch
# about one to two; fetch resumes where it stopped (data/bundle.partial.json).

import getpass, heapq, json, os, shutil, ssl, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

try:  # certifi's certificates where Python has none of its own (python.org's macOS installer)
    import certifi
    TLS = ssl.create_default_context(cafile=certifi.where())
except ImportError:
    TLS = ssl.create_default_context()

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), '..', 'data')
EXPLORER, LICHESS = 'https://explorer.lichess.org', 'https://lichess.org'
POSITIONS = 2000      # how many positions the bundle has
PV_PLIES = 12         # each evaluation line's moves kept, as the app's engine (ENGINE in index.html)
DEPTH, MULTI_PV = 20, 3   # as the app's own evaluations (ENGINE), with Stockfish's full network, not lite
PACE = 2.0            # seconds between requests
OPENINGS_URL = 'https://raw.githubusercontent.com/lichess-org/chess-openings/master/{}.tsv'

last_request = 0.0

def get(url, token=None):
    """The answer as JSON; None when Lichess has nothing (404)."""
    global last_request
    while True:
        wait = last_request + PACE - time.time()
        if wait > 0: time.sleep(wait)
        last_request = time.time()
        headers = {'User-Agent': 'chess-opening-trainer-bundle', 'Accept': 'application/json'}
        if token: headers['Authorization'] = f'Bearer {token}'
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=30, context=TLS) as res:
                return json.load(res)
        except urllib.error.HTTPError as e:
            if e.code == 404: return None
            if e.code == 429:
                print('Lichess asked to slow down: waiting a minute…', flush=True)
                time.sleep(61)
                continue
            raise

def write(name, value):
    os.makedirs(DATA, exist_ok=True)
    path = os.path.join(DATA, name)
    with open(path + '.tmp', 'w') as f: json.dump(value, f, separators=(',', ':'), ensure_ascii=False)
    os.replace(path + '.tmp', path)

def read(name):
    with open(os.path.join(DATA, name)) as f: return json.load(f)

def total(stats): return stats['white'] + stats['draws'] + stats['black']

def epd_after(moves, parse):
    """The position after some moves (python-chess's EPD: the app's own, checked by tests.html for every file)."""
    import chess
    board = chess.Board()
    for m in moves.split(): board.push(parse(board, m))
    return board

def openings():
    """Every named line, [eco, name, 'e4 e5 Nf3' (SAN, without move numbers), epd]."""
    lines = []
    for part in 'abcde':
        with urllib.request.urlopen(urllib.request.Request(OPENINGS_URL.format(part), headers={'User-Agent': 'chess-opening-trainer-bundle'}), timeout=30, context=TLS) as res:
            rows = res.read().decode('utf-8').splitlines()
        header = rows[0].split('\t')
        for row in rows[1:]:
            cols = dict(zip(header, row.split('\t')))
            moves = ' '.join(t for t in cols['pgn'].split() if not t[0].isdigit())
            lines.append([cols['eco'], cols['name'], moves, epd_after(moves, lambda b, m: b.parse_san(m)).epd()])
    write('openings.json', lines)
    print(f'{len(lines)} named lines written to data/openings.json')

def walk():
    """The most common positions in all rated Lichess games, most played first: from the start, each position's
    moves (by their games) are the candidates; a position reached by another move order is counted once."""
    import chess
    token = (os.environ.get('LICHESS_TOKEN') or getpass.getpass('Lichess token (hidden; paste it, then Return): ')).strip()
    # Checked first, saying only its start and length, so a paste that went wrong is easy to see.
    shape = f"{len(token)} characters, starting {token[:4]!r}" if token else 'nothing was entered'
    try: account = get(f'{LICHESS}/api/account', token)
    except urllib.error.HTTPError as e: account = None if e.code == 401 else sys.exit(f'Lichess: HTTP {e.code}')
    if not account: sys.exit(f'Lichess rejected the token ({shape}; personal tokens start "lip_"). Try again.')
    print(f"Token accepted ({account.get('username', '?')}). Walking…", flush=True)
    found, seen = [], set()
    queue = [(-sys.maxsize, 0, [])]  # (minus the games, order, moves as UCI from the start)
    order = 0
    while queue and len(found) < POSITIONS:
        _, _, moves = heapq.heappop(queue)
        board = chess.Board()
        for uci in moves: board.push(board.parse_uci(uci))
        epd = board.epd()
        if epd in seen: continue
        seen.add(epd)
        play = ','.join(moves)
        answer = get(f'{EXPLORER}/lichess?variant=standard&moves=30&topGames=0&recentGames=0' + (f'&play={play}' if play else ''), token)
        if answer is None: continue
        found.append({'moves': ' '.join(moves), 'games': total(answer)})
        for m in answer['moves']:
            order += 1
            heapq.heappush(queue, (-total(m), order, moves + [m['uci']]))
        if len(found) % 100 == 0:
            print(f'{len(found)} positions (the last reached {total(answer):,} times)', flush=True)
    write('positions.json', found)
    print(f'{len(found)} positions written to data/positions.json')

def engine_name(engine):
    """Stockfish's name for itself, e.g. "Stockfish 19"."""
    return engine.id.get('name', 'Stockfish')

def evaluate(engine, board):
    """Stockfish's evaluation, as the app keeps its own: { depth, lines: [{ cp } or { mate }, with pv] },
    White's view, best first, up to 3 lines of 12 moves (castling as e1g1)."""
    import chess.engine
    infos = engine.analyse(board, chess.engine.Limit(depth=DEPTH), multipv=MULTI_PV, game=object())
    lines = []
    for info in infos:
        score = info['score'].white()
        line = {'mate': score.mate()} if score.is_mate() else {'cp': score.score()}
        line['pv'] = ' '.join(m.uci() for m in info.get('pv', [])[:PV_PLIES])
        lines.append(line)
    return {'depth': min(i.get('depth', DEPTH) for i in infos), 'lines': lines}

def masters(moves):
    """The masters statistics, as the app keeps them, without what it doesn't use (average ratings, games)."""
    play = ','.join(moves.split())
    answer = get(f'{EXPLORER}/masters?moves=100&topGames=0' + (f'&play={play}' if play else ''))
    if answer is None: return None
    return {'white': answer['white'], 'draws': answer['draws'], 'black': answer['black'],
            'moves': [{k: m[k] for k in ('uci', 'san', 'white', 'draws', 'black')} for m in answer['moves']]}

def fetch():
    import chess.engine
    path = shutil.which('stockfish') or sys.exit('Stockfish not found: brew install stockfish')
    engine = chess.engine.SimpleEngine.popen_uci(path)
    engine.configure({'Threads': max(1, (os.cpu_count() or 2) - 2), 'Hash': 512})
    name = engine_name(engine)
    print(f'{name}, depth {DEPTH}', flush=True)
    positions = read('positions.json')
    try: done = read('bundle.partial.json')
    except FileNotFoundError: done = {}
    for n, p in enumerate(positions):
        if p['moves'] in done: continue
        board = epd_after(p['moves'], lambda b, m: b.parse_uci(m))
        done[p['moves']] = {'epd': board.epd(), 'masters': masters(p['moves']), 'eval': {**evaluate(engine, board), 'engine': name}}
        if len(done) % 50 == 0:
            write('bundle.partial.json', done)
            print(f'{len(done)} of {len(positions)} positions', flush=True)
    engine.quit()
    now = datetime.now(timezone.utc)
    write('bundle.json', {'built': now.strftime('%Y-%m-%d'), 'at': int(now.timestamp() * 1000),
                          'positions': [{'moves': p['moves'], **done[p['moves']]} for p in positions]})
    os.remove(os.path.join(DATA, 'bundle.partial.json')) if os.path.exists(os.path.join(DATA, 'bundle.partial.json')) else None
    print(f'data/bundle.json: {len(positions)} positions, evaluated by {name}')

if __name__ == '__main__':
    steps = {'openings': openings, 'walk': walk, 'fetch': fetch}
    if len(sys.argv) != 2 or sys.argv[1] not in steps: sys.exit(__doc__ or 'Usage: build_bundle.py openings | walk | fetch')
    steps[sys.argv[1]]()
