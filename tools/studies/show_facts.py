"""Prints the facts for the targeted moves, compactly, in the chapter's order (for writing the comments)."""
import json, sys, chess, chess.pgn
PGN = sys.argv[1]; lo, hi = int(sys.argv[2]), int(sys.argv[3])
facts = json.load(open(PGN.replace('.pgn', '.facts.json')))
targets = set(json.load(open(PGN.replace('.pgn', '.targets.json'))))
g = chess.pgn.read_game(open(PGN))
order = []
def walk(n, k):
    for c in n.variations:
        kk = k + [c.san()]; order.append(' '.join(kk)); walk(c, kk)
walk(g, [])
def ev(x): return f"#{x['mate']}" if 'mate' in x else f"{x['cp']/100:+.2f}"
def num(key):
    ms = key.split(); n = len(ms); return f"{(n+1)//2}{'.' if n % 2 else '...'}{ms[-1]}"
i = 0
for key in order:
    if key not in targets: continue
    i += 1
    if not (lo <= i <= hi): continue
    f = facts[key]
    sib = ''
    print(f"[{i}] {num(key)}  | {key}")
    if f['newName']: print(f"   NAME: {f['name']}")
    print('   best: ' + '; '.join(f"{b['move']} {ev(b)} ({b['line']})" for b in f['best']))
    if f.get('threat'): print(f"   threat: {f['threat']['move']} {ev(f['threat'])}")
    if f['masters']: print(f"   masters {f['masters']['games']}: " + ', '.join(f"{m['san']} {m['share']}% (W{m['whiteScore']})" for m in f['masters']['moves']))
