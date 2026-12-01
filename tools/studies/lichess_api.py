"""Lichess study calls for the study tools, with the study token from the Mac's Keychain (service
lichess-study-write, account catonboard; never printed). See SPEC.md, Opening studies, the process."""
import json, ssl, subprocess, urllib.parse, urllib.request
import certifi

TLS = ssl.create_default_context(cafile=certifi.where())

def _token():
    return subprocess.run(['security', 'find-generic-password', '-a', 'catonboard', '-s', 'lichess-study-write', '-w'],
                          capture_output=True, text=True, check=True).stdout.strip()

def call(method, path, form=None, accept='application/json'):
    data = urllib.parse.urlencode(form).encode() if form is not None else None
    req = urllib.request.Request('https://lichess.org' + path, data=data, method=method,
                                 headers={'Authorization': f'Bearer {_token()}', 'Accept': accept,
                                          'User-Agent': 'chess-opening-trainer-studies'})
    with urllib.request.urlopen(req, timeout=60, context=TLS) as res:
        body = res.read().decode()
    return json.loads(body) if accept == 'application/json' and body else body

def study_pgn(study_id):
    return call('GET', f'/api/study/{study_id}.pgn?comments=true&variations=true&clocks=false&orientation=true', accept='application/x-chess-pgn')

def create_study(name, **settings):
    form = {'name': name, 'visibility': 'private', 'computer': 'everyone', 'explorer': 'everyone',
            'cloneable': 'owner', 'shareable': 'owner', 'chat': 'member', **settings}
    return call('POST', '/api/study', form)['id']

def import_chapter(study_id, pgn, name, orientation):
    return call('POST', f'/api/study/{study_id}/import-pgn', {'pgn': pgn, 'name': name, 'orientation': orientation})

def delete_chapter(study_id, chapter_id):
    return call('DELETE', f'/api/study/{study_id}/{chapter_id}', accept='*/*')
