"""本地 HOMER 应答、信令样本及字节流，用于跨工具联调。"""
import copy
import json
from pathlib import Path
import re
import struct
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parent

T0 = 1789459200000  # 2026-09-15T08:00:00Z
MAPPING = json.loads((ROOT / 'fixtures/mapping.json').read_text())
PCAP = struct.pack('<IHHIIII', 0xa1b2c3d4, 2, 4, 0, 0, 65536, 1)
SECRET = 'test-secret-do-not-print'


def message(ident=1, offset=100, node='db-a', caller='1001', method='INVITE', capture=101):
    raw = ('INVITE sip:1002@example.net SIP/2.0\r\nCall-ID: call-a@example.net\r\n'
           'CSeq: 1 INVITE\r\nFrom: <sip:1001@example.net>;tag=a\r\nTo: <sip:1002@example.net>\r\n'
           'Content-Length: 0\r\n\r\n')
    return dict(id=ident, sid='call-a@example.net', callid='call-a@example.net', dbnode=node, node=node,
                table='hep_proto_1_call', profile='1_call', create_date=T0 + offset,
                timeSeconds=(T0+offset)//1000, timeUseconds=((T0+offset)%1000)*1000,
                srcIp='192.0.2.10', dstIp='192.0.2.20', srcPort=5060, dstPort=5080,
                protocol=17, captureId=capture, capturePass=SECRET,
                from_user=caller, to_user='1002', method=method, raw=raw)


class FakeHomer(ThreadingHTTPServer):
    daemon_threads = True
    def __init__(self):
        super().__init__(('127.0.0.1', 0), Handler)
        self.reset()

    def reset(self):
        self.requests, self.failures = [], []
        self.rows = [message(i+1, i*2000+100) for i in range(6)]
        self.mapping = copy.deepcopy(MAPPING)
        self.forced = None
        self.delay = 0
        self.fail_search_after = None
        self.search_count = 0
        self.export_pcap = PCAP
        self.export_text = b'INVITE sip:test@example.net SIP/2.0\r\n\r\n'
        self.truncate_body = False


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def reply(self, code, data, content_type='application/json', headers=None):
        raw = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(code)
        self.send_header('Content-Type', content_type)
        self.send_header('Content-Length', str(len(raw) + (100 if self.server.truncate_body else 0)))
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        try:
            self.wfile.write(raw)
        except (BrokenPipeError, ConnectionResetError):
            pass

    def do_GET(self):
        self.dispatch()

    def do_POST(self):
        self.dispatch()

    def dispatch(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length']))) if self.command == 'POST' else None
        self.server.requests.append((self.command, self.path, body, dict(self.headers)))
        if self.server.delay:
            time.sleep(self.server.delay)
        if self.server.forced:
            self.reply(*self.server.forced)
            return
        try:
            assert self.path.startswith('/homer/api/v3/'), 'Lost reverse proxy prefix'
            route = self.path[len('/homer/api/v3'):]
            if route == '/auth':
                assert body == {'username': 'operator', 'password': SECRET}
                self.reply(201, {'token': SECRET, 'scope': 'fixture-user', 'user': {'admin': False}})
                return
            if self.headers.get('Authorization') != 'Bearer ' + SECRET and self.headers.get('Auth-Token') != SECRET:
                self.reply(401, {'message': 'denied'})
                return
            if self.command == 'GET':
                assert route == '/mapping/protocol', 'Unexpected GET route'
                self.reply(200, self.server.mapping)
                return
            p = body['param']
            assert body['timestamp']['from'] % 1000 == 0 and body['timestamp']['to'] % 1000 == 0
            assert p['timezone'] == {'value': 0, 'name': 'UTC'}
            assert isinstance(p['location']['node'], list)
            assert list(p['search']) == ['1_call']
            search = p['search']['1_call']
            if route == '/search/call/data':
                self.server.search_count += 1
                if self.server.fail_search_after and self.server.search_count > self.server.fail_search_after:
                    self.reply(503, {'message': 'simulated node/service failure'})
                    return
                assert isinstance(search, list), 'Search requires condition array'
                assert all(isinstance(f['value'], str) for f in search), 'HOMER silently skips numeric JSON values'
                assert search[-1] == {'name': 'limit', 'type': 'integer', 'value': str(p['limit'])}, 'Limit must be last and inside conditions'
                types = {f['id']: f['type'] for f in MAPPING['data'][0]['fields_mapping']}
                types.update(id='integer', sid='string', raw='string')
                for term in search[:-1]:
                    assert term['type'] == types[term['name']], 'Use live mapping type'
                rows = self.filtered(body, search[:-1])
                per_node = {}
                # LIMIT precedes sorting in HOMER. Intentionally return an arbitrary selection.
                for row in reversed(rows):
                    per_node.setdefault(row['dbnode'], [])
                    if len(per_node[row['dbnode']]) < p['limit']:
                        per_node[row['dbnode']].append(row)
                rows = [dict(r) for group in per_node.values() for r in group]
                for row in rows:
                    row.pop('raw', None)
                    row.pop('profile', None)
                self.reply(201, {'total': len(rows), 'data': rows, 'keys': []})
            elif route == '/search/call/message':
                assert isinstance(search, dict) and isinstance(search['id'], int)
                assert p['limit'] == 10
                rows = [r for r in self.filtered(body, []) if r['id'] == search['id']]
                rows = [{k: v for k, v in r.items() if k not in ('node', 'dbnode', 'profile', 'table')} for r in rows]
                self.reply(201, {'data': rows, 'total': len(rows), 'keys': []})
            else:
                assert search == {'id': 0, 'callid': getattr(self.server, 'expected_call_ids', ['call-a@example.net']), 'uuid': []}, 'Transaction is an object, not search array'
                if route == '/call/transaction':
                    rows = [r for r in self.filtered(body, []) if r['sid'] in search['callid']]
                    self.reply(201, {'total': len(rows), 'data': {'messages': rows, 'calldata': [], 'hosts': {}, 'alias': {}}, 'keys': []})
                elif route == '/export/call/messages/pcap':
                    self.reply(200, self.server.export_pcap, 'application/octet-stream')
                elif route == '/export/call/messages/text':
                    self.reply(200, self.server.export_text, 'text/plain')
                else:
                    raise AssertionError('Unexpected route')
        except Exception as exc:
            self.server.failures.append(str(exc))
            self.reply(400, {'message': str(exc)})

    def filtered(self, body, conditions):
        p, interval = body['param'], body['timestamp']
        rows = []
        for row in self.server.rows:
            # HOMER truncates incoming milliseconds, uses inclusive SQL BETWEEN.
            if not interval['from'] <= row['create_date'] <= interval['to']:
                continue
            if p['location']['node'] and row['dbnode'] not in p['location']['node']:
                continue
            matches = []
            for term in conditions:
                actual = str(row.get(term['name'].split('.')[-1], ''))
                value = term['value']
                negated = value.startswith('!=')
                if negated:
                    value = value[2:]
                if '%' in value or term['name'] == 'raw':
                    pattern = re.escape(value).replace('%', '.*').replace('_', '.')
                    matched = bool(re.fullmatch(pattern, actual, flags=re.S | (re.I if term['name'] == 'raw' else 0)))
                else:
                    matched = actual in value.split(';')
                matches.append(not matched if negated else matched)
            if not matches or (any(matches) if p.get('orlogic') else all(matches)):
                rows.append(copy.deepcopy(row))
        return rows
