"""notifies 通知模块测试：payload 字段、告警/恢复成对、静默禁用、网络异常不阻塞。"""
import json
import os
import subprocess
import sys
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import notify

CAPTURED = []


class Handler(BaseHTTPRequestHandler):
    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers['Content-Length'])))
        CAPTURED.append((self.path, dict(self.headers), body))
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b'{"ok":true}')

    def log_message(self, *args):
        pass


class TestNotify(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.srv = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
        cls.port = cls.srv.server_address[1]
        threading.Thread(target=cls.srv.serve_forever, daemon=True).start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()

    def setUp(self):
        CAPTURED.clear()
        self.saved = dict(os.environ)
        os.environ['NOTIFIES_URL'] = f'http://127.0.0.1:{self.port}'
        os.environ['NOTIFIES_TOKEN'] = 'npt_testtoken'
        for k in ('NOTIFIES_SOURCE', 'NOTIFIES_CHANNEL', 'NOTIFIES_CHANNEL_LABEL'):
            os.environ.pop(k, None)

    def tearDown(self):
        os.environ.clear()
        os.environ.update(self.saved)

    def test_state_alert_payload(self):
        fields = [{'label': '静默时长', 'value': '90 小时', 'format': 'duration'}]
        ok = notify.notify('画廊异地备份静默', severity='critical', key='backup_failed',
                           kind='gallery.backup_silent', summary='备份已中断 90h',
                           fields=fields, click_url='https://gallery.njit.top')
        self.assertTrue(ok)
        self.assertEqual(len(CAPTURED), 1)
        path, headers, body = CAPTURED[0]
        self.assertEqual(path, '/api/notify')
        self.assertEqual(headers.get('Authorization'), 'Bearer npt_testtoken')
        self.assertIn('application/json', headers.get('Content-Type', ''))
        self.assertEqual(body['source'], 'gallery')
        self.assertEqual(body['channel'], 'gallery')
        self.assertEqual(body['channel_label'], '画廊')
        self.assertEqual(body['key'], 'backup_failed')
        self.assertEqual(body['severity'], 'critical')
        self.assertEqual(body['title'], '画廊异地备份静默')
        self.assertEqual(body['kind'], 'gallery.backup_silent')
        self.assertEqual(body['summary'], '备份已中断 90h')
        self.assertEqual(body['fields'], fields)
        self.assertEqual(body['click_url'], 'https://gallery.njit.top')

    def test_event_has_no_key(self):
        self.assertTrue(notify.notify('画廊异地备份成功', severity='info',
                                      kind='gallery.backup_ok'))
        path, _, body = CAPTURED[0]
        self.assertEqual(path, '/api/notify')
        self.assertNotIn('key', body)
        self.assertEqual(body['severity'], 'info')
        self.assertEqual(body['kind'], 'gallery.backup_ok')

    def test_ack_required_passthrough(self):
        self.assertTrue(notify.notify('备份失败', severity='warn', key='backup_failed',
                                      ack_required=False))
        self.assertIs(CAPTURED[0][2]['ack_required'], False)
        CAPTURED.clear()
        self.assertTrue(notify.notify('备份静默', severity='critical', key='backup_failed',
                                      ack_required=True))
        self.assertIs(CAPTURED[0][2]['ack_required'], True)
        CAPTURED.clear()
        self.assertTrue(notify.notify('备份成功', severity='info'))
        self.assertNotIn('ack_required', CAPTURED[0][2])

    def test_resolve_calls_endpoint(self):
        self.assertTrue(notify.resolve('backup_failed'))
        self.assertEqual(len(CAPTURED), 1)
        path, headers, body = CAPTURED[0]
        self.assertEqual(path, '/api/resolved')
        self.assertEqual(headers.get('Authorization'), 'Bearer npt_testtoken')
        self.assertEqual(body, {'source': 'gallery', 'key': 'backup_failed'})

    def test_disabled_without_token(self):
        os.environ.pop('NOTIFIES_TOKEN')
        self.assertFalse(notify.enabled())
        self.assertFalse(notify.notify('不应发送', key='backup_failed'))
        self.assertFalse(notify.resolve())
        self.assertEqual(CAPTURED, [])

    def test_network_failure_does_not_raise(self):
        os.environ['NOTIFIES_URL'] = 'http://127.0.0.1:1'
        self.assertFalse(notify.notify('网络异常', key='backup_failed'))
        self.assertFalse(notify.resolve())

    def test_cli_notify_and_resolve(self):
        env = dict(os.environ)
        for cmd, payload in (
            ('notify', {'title': 'CLI 告警', 'severity': 'warn', 'key': 'backup_failed'}),
            ('resolve', {'key': 'backup_failed'}),
        ):
            p = subprocess.run([sys.executable, 'notify.py', cmd], input=json.dumps(payload),
                               text=True, capture_output=True, env=env, check=True)
            self.assertEqual(p.returncode, 0)
        self.assertEqual([c[0] for c in CAPTURED], ['/api/notify', '/api/resolved'])


if __name__ == '__main__':
    unittest.main()
