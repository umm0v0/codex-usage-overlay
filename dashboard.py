import json, time, webbrowser, sys
from pathlib import Path
from datetime import datetime, timezone, timedelta
from http.server import HTTPServer, BaseHTTPRequestHandler

ROOT = Path.home()/'.codex'
TZ = timezone(timedelta(hours=8))
CACHE = {}
KEYS = 'input_tokens cached_input_tokens output_tokens reasoning_output_tokens total_tokens'.split()


def read_log(path):
    stat = path.stat()
    state = CACHE.get(path)
    if not state or stat.st_size < state['offset'] or (stat.st_size == state['offset'] and state['mtime'] != stat.st_mtime_ns):
        state = CACHE[path] = dict(offset=0, turns={}, current='', prev=None, seen=set(), project='', sub=False)
    state['mtime'] = stat.st_mtime_ns
    if stat.st_size == state['offset']:
        return state
    with path.open('rb') as stream:
        stream.seek(state['offset'])
        for line in stream:
            if not line.endswith(b'\n'):
                break
            state['offset'] += len(line)
            if not line.startswith(b'{') or not any(k in line[:180] for k in (b'"event_msg"', b'"session_meta"', b'"token_usage_record"', b'"turn_context"')):
                continue
            try:
                r = json.loads(line)
                p = r['payload']
                kind = r['type']
                ts = datetime.fromisoformat(r['timestamp']).timestamp()
            except (ValueError, KeyError, TypeError):
                continue
            if kind == 'session_meta':
                state['project'] = Path(p.get('cwd') or '').name
                state['sub'] = 'subagent' in str(p.get('source'))
                state['id'] = p.get('id')
                continue
            event = p.get('type')
            if event == 'task_started' or kind == 'turn_context':
                state['current'] = p.get('turn_id') or str(ts)
            tid = p.get('turn_id') or state['current']
            if not tid:
                continue
            t = state['turns'].setdefault(tid, dict(start=ts, q='', a='', calls=[], fallback=[], limits=[], model='', status='进行中'))
            if kind == 'turn_context':
                t['model'] = p.get('model')
            elif event == 'item_completed' and p.get('item',{}).get('type') == 'UserMessage':
                t['q'] = '\n'.join(x.get('text','') for x in p['item']['content'])
            elif event == 'user_message':
                t['q'] = p.get('message','')
            elif event in ('task_complete','turn_aborted'):
                t.update(a=p.get('last_agent_message') or '', duration=p.get('duration_ms'), first=p.get('time_to_first_token_ms'), end=ts, status='完成' if event=='task_complete' else '中断')
            elif kind == 'token_usage_record':
                rid = p.get('response_id') or (tid,ts)
                if rid not in state['seen']:
                    state['seen'].add(rid)
                    t['calls'].append([ts,*[p['usage'].get(k,0) for k in KEYS],p.get('model')])
            elif event == 'token_count':
                limits = p.get('rate_limits') or {}
                if limits.get('limit_id') in ('codex',None) and limits.get('primary'):
                    t['limits'].append([ts,limits['primary'],limits.get('secondary')])
                info = p.get('info') or {}
                total = info.get('total_token_usage')
                if total:
                    old = state['prev']
                    if old and total['total_tokens'] > old['total_tokens']:
                        t['fallback'].append([ts,*[total.get(k,0)-old.get(k,0) for k in KEYS],t['model']])
                    elif not old and info.get('last_token_usage'):
                        t['fallback'].append([ts,*[info['last_token_usage'].get(k,0) for k in KEYS],t['model']])
                    state['prev'] = total
    return state


def snapshot():
    sessions, days, limits, seen = [], {}, [], set()
    for folder in ('sessions','archived_sessions'):
        for path in (ROOT/folder).rglob('*.jsonl'):
            try:
                s = read_log(path)
            except OSError:
                continue
            sid = s.get('id') or path.stem
            if sid in seen:
                continue
            seen.add(sid)
            turns = []
            for t in s['turns'].values():
                calls = t['calls'] or t['fallback']
                limits.extend(t['limits'])
                if not calls and not t['q']:
                    continue
                for c in calls:
                    date = datetime.fromtimestamp(c[0],TZ).date().isoformat()
                    days[date] = days.get(date,0)+c[5]
                turns.append({**{k:v for k,v in t.items() if k not in ('limits','fallback')},'calls':calls,'approx':bool(calls and not t['calls'])})
            if turns:
                sessions.append(dict(id=sid,project=s['project'],sub=s['sub'],turns=turns))
    sessions.sort(key=lambda s:(s['sub'],-s['turns'][-1]['start']))
    limits.sort(key=lambda l:l[0])
    return dict(sessions=sessions, days=days, limits=limits, now=time.time())


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.headers.get('Host') != '127.0.0.1:18763' or self.headers.get('Sec-Fetch-Site') == 'cross-site':
            return self.send_error(403)
        if self.path == '/data':
            files = []
            for folder in ('sessions', 'archived_sessions'):
                for path in (ROOT/folder).rglob('*.jsonl'):
                    try:
                        files.append((path, path.stat().st_mtime_ns))
                    except OSError:
                        continue
            version = str(hash(tuple(files)))
            if self.headers.get('X-Version') == version:
                self.send_response(204)
                self.end_headers()
                return
            body = json.dumps(snapshot(),ensure_ascii=False).encode()
            mime = 'application/json'
        elif self.path == '/':
            body = Path(__file__).with_name('index.html').read_bytes()
            mime = 'text/html'
        else:
            return self.send_error(404)
        self.send_response(200)
        if self.path == '/data':
            self.send_header('X-Version',version)
        self.send_header('Content-Type',mime+'; charset=utf-8')
        self.send_header('Cache-Control','no-store')
        self.send_header('Content-Length',str(len(body)))
        self.end_headers()
        self.wfile.write(body)


if __name__ == '__main__':
    with HTTPServer(('127.0.0.1',18763),Handler) as server:
        if '--silent' not in sys.argv:
            webbrowser.open('http://127.0.0.1:18763/')
        server.serve_forever()
