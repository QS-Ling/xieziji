import http.client
import json
import pathlib
import tempfile
import threading
import time
import unittest

from backend.frontend_extension import DEFAULT_CSP, FrontendExtension
from backend.server import Application, create_server
from backend.workbench import AccessDenied, Workbench


class FakeController:
    def state(self):
        return dict(connected=False, phase='idle', port='', error=None)

    def refresh_status(self):
        return self.state()

    def ports(self):
        return []

    def stop(self):
        return self.state()


class WorkbenchMultiAITests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.jobs = pathlib.Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_account_bound_multi_ai_and_isolated_release(self):
        wb = Workbench(self.jobs)

        alice_pair_1 = wb.pair('', kind='ai', account='alice')
        alice_pair_2 = wb.pair('', kind='ai', account='alice')
        bob_pair = wb.pair('', kind='ai', account='bob')

        alice_ai_1 = wb.redeem(alice_pair_1['code'], expected_kind='ai')
        alice_ai_2 = wb.redeem(alice_pair_2['code'], expected_kind='ai')
        bob_ai = wb.redeem(bob_pair['code'], expected_kind='ai')

        st_alice = wb.status(account='alice')
        self.assertTrue(st_alice['multi_ai'])
        self.assertTrue(st_alice['mine'])
        self.assertEqual(st_alice['account'], 'alice')
        self.assertEqual(st_alice['my_ai_count'], 2)
        self.assertEqual(st_alice['active_ai_count'], 3)
        self.assertEqual(st_alice['active_accounts'], ['alice', 'bob'])

        # Releasing alice revokes only alice's grants and pending pairings.
        pending_alice = wb.pair('', kind='ai', account='alice')
        pending_bob = wb.pair('', kind='ai', account='bob')
        wb.release('', account='alice')

        self.assertIsNone(wb.grant(alice_ai_1['key']))
        self.assertIsNone(wb.grant(alice_ai_2['key']))
        self.assertIsNotNone(wb.grant(bob_ai['key']))
        with self.assertRaises(AccessDenied):
            wb.redeem(pending_alice['code'], expected_kind='ai')
        bob_ai_2 = wb.redeem(pending_bob['code'], expected_kind='ai')
        self.assertIsNotNone(wb.grant(bob_ai_2['key']))

        st_bob = wb.status(account='bob')
        self.assertEqual(st_bob['my_ai_count'], 2)
        self.assertEqual(st_bob['active_ai_count'], 2)

    def test_legacy_owner_and_pairing_migration(self):
        wb_dir = self.jobs / '.workbench'
        wb_dir.mkdir(parents=True)
        legacy_code = 'ABCDEF123456'
        from backend.workbench import digest
        (wb_dir / 'access.json').write_text(json.dumps(dict(
            profiles={},
            owner=dict(user='legacy-u', name='legacy', session='s1'),
            grants={},
            pairing=dict(hash=digest(legacy_code), expires=time.time() + 120, kind='ai', user='legacy-u', name='legacy'),
        )), encoding='utf8')

        wb = Workbench(self.jobs)
        self.assertIsNone(wb.data['owner'])
        redeemed = wb.redeem(legacy_code, expected_kind='ai')
        self.assertEqual(redeemed['role'], 'ai')
        self.assertEqual(wb.status()['active_ai_count'], 1)

    def test_manual_claim_fallback_without_proxy_account(self):
        wb = Workbench(self.jobs)
        c1 = wb.claim('Alice', role='browser')
        c2 = wb.claim('Bob', role='browser')
        self.assertTrue(c1['mine'])
        self.assertTrue(c2['mine'])
        p1 = wb.pair(c1['key'], kind='ai')
        ai1 = wb.redeem(p1['code'], expected_kind='ai')
        self.assertEqual(wb.status(c1['key'])['my_ai_count'], 1)
        self.assertEqual(wb.status(c2['key'])['my_ai_count'], 0)
        wb.release(c1['key'])
        self.assertIsNone(wb.grant(ai1['key']))
        self.assertIsNotNone(wb.grant(c2['key']))


class ServerAuthAndFrontendExtensionTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = pathlib.Path(self.tmp.name)
        self.fonts = pathlib.Path(__file__).resolve().parents[1] / 'gcodeFonts'
        self.servers = []

    def tearDown(self):
        for server, thread in self.servers:
            server.shutdown()
            server.server_close()
            thread.join(timeout=2)
        self.tmp.cleanup()

    def _start(self, token='', auth_header='Remote-User', frontend_extension=None):
        jobs = self.root / f'jobs-{len(self.servers)}'
        app = Application(self.fonts, jobs, token=token, controller=FakeController())
        server = create_server(
            app, host='127.0.0.1', port=0, workbench=True,
            auth_header=auth_header, frontend_extension=frontend_extension,
        )
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        self.servers.append((server, thread))
        return server.server_port

    def _request(self, port, method, path, body=None, headers=None):
        conn = http.client.HTTPConnection('127.0.0.1', port, timeout=5)
        req_headers = {'Host': f'127.0.0.1:{port}'}
        payload = None
        if body is not None:
            payload = json.dumps(body).encode('utf8')
            req_headers['Content-Type'] = 'application/json'
        if headers:
            req_headers.update(headers)
        conn.request(method, path, body=payload, headers=req_headers)
        resp = conn.getresponse()
        raw = resp.read()
        resp_headers = dict(resp.getheaders())
        conn.close()
        return resp.status, resp_headers, raw

    def test_default_remote_user_and_ai_restriction(self):
        port = self._start(token='secret-token-123456')

        # Remote-User passes web_allowed and binds account automatically.
        status, _, raw = self._request(port, 'GET', '/api/workbench/status', headers={'Remote-User': 'alice'})
        self.assertEqual(status, 200)
        data = json.loads(raw)
        self.assertEqual(data['account'], 'alice')
        self.assertTrue(data['mine'])

        status, _, raw = self._request(port, 'POST', '/api/workbench/pair', body={'kind': 'ai'}, headers={'Remote-User': 'alice'})
        self.assertEqual(status, 200)
        code = json.loads(raw)['code']

        status, _, raw = self._request(port, 'POST', '/api/workbench/redeem', body={'code': code, 'kind': 'ai'})
        self.assertEqual(status, 200)
        ai_key = json.loads(raw)['key']

        # AI can read state, but cannot invoke machine motion endpoints.
        status, _, _ = self._request(port, 'GET', '/api/state', headers={'X-Workbench-Client': 'ai', 'X-Workbench-Key': ai_key})
        self.assertEqual(status, 200)
        status, _, _ = self._request(port, 'POST', '/api/jog', body={'axis': 'X', 'distance': 1},
                                     headers={'X-Workbench-Client': 'ai', 'X-Workbench-Key': ai_key})
        self.assertEqual(status, 403)

    def test_default_frontend_has_strict_csp_and_no_external_links(self):
        port = self._start()
        status, headers, raw = self._request(port, 'GET', '/')
        self.assertEqual(status, 200)
        self.assertEqual(headers.get('Content-Security-Policy'), DEFAULT_CSP)
        html_text = raw.decode('utf8')
        self.assertIn('id="headerExtraSlot"', html_text)
        self.assertIn('data-plotter-slot="shell"', html_text)
        self.assertNotIn('https://', html_text)

    def test_frontend_extension_renders_slots_csp_and_local_assets(self):
        ext_dir = self.root / 'ext-config'
        assets_dir = ext_dir / 'assets'
        assets_dir.mkdir(parents=True)
        (assets_dir / 'bridge.css').write_text('body.portal-host { color: navy; }\n', encoding='utf8')
        (ext_dir / 'secret.txt').write_text('do-not-serve', encoding='utf8')
        cfg_file = ext_dir / 'extension.json'
        cfg_file.write_text(json.dumps({
            'title': '控制台 — Portal',
            'theme_color': '#112233',
            'favicon': 'https://portal.example.com/favicon.svg',
            'body_classes': ['portal-host'],
            'shell_classes': ['portal-shell'],
            'brand': {
                'href': 'https://portal.example.com/',
                'logo_src': 'https://portal.example.com/logo.svg',
                'text': 'PORTAL',
                'mark': '01',
            },
            'header_extra_attrs': {'data-appearance-controls': ''},
            'footer': {'left': 'Portal Footer', 'right': 'Build 1'},
            'head_scripts': ['https://portal.example.com/init.js'],
            'portal_styles': ['https://portal.example.com/base.css'],
            'head_styles': ['/ext/bridge.css'],
            'body_scripts': ['https://portal.example.com/app.js'],
            'assets_dir': './assets',
            'csp_origins': ['https://portal.example.com'],
            'csp_allow_inline_style': True,
            'csp_allow_data_uri': True,
        }), encoding='utf8')

        ext = FrontendExtension.from_file(cfg_file)
        port = self._start(frontend_extension=ext)

        status, headers, raw = self._request(port, 'GET', '/')
        self.assertEqual(status, 200)
        csp = headers.get('Content-Security-Policy', '')
        self.assertIn("script-src 'self' https://portal.example.com;", csp)
        self.assertIn("style-src 'self' 'unsafe-inline' https://portal.example.com;", csp)
        self.assertIn("img-src 'self' blob: data: https://portal.example.com;", csp)
        self.assertIn("font-src 'self' data: https://portal.example.com;", csp)

        html_text = raw.decode('utf8')
        self.assertIn('<title>控制台 — Portal</title>', html_text)
        self.assertIn('<body class="portal-host">', html_text)
        self.assertIn('id="pageShell" class="page-shell portal-shell"', html_text)
        self.assertIn('id="headerExtraSlot" class="header-extra-slot" data-appearance-controls', html_text)
        self.assertIn('<span>Portal Footer</span><span>Build 1</span>', html_text)
        self.assertLess(
            html_text.index('https://portal.example.com/base.css'),
            html_text.index('/style.css'),
        )
        self.assertGreater(
            html_text.index('/ext/bridge.css'),
            html_text.index('/workbench-access.css'),
        )

        # Extension local asset served cleanly; traversal rejected.
        status, headers, raw = self._request(port, 'GET', '/ext/bridge.css')
        self.assertEqual(status, 200)
        self.assertIn('text/css', headers.get('Content-Type', ''))
        self.assertIn('portal-host', raw.decode('utf8'))

        status, _, _ = self._request(port, 'GET', '/ext/../secret.txt')
        self.assertEqual(status, 404)

    def test_frontend_extension_rejects_unsafe_urls(self):
        with self.assertRaises(ValueError):
            FrontendExtension({'head_scripts': ['javascript:alert(1)']})
        with self.assertRaises(ValueError):
            FrontendExtension({'csp_origins': ['https://portal.example.com/path']})
        with self.assertRaises(ValueError):
            FrontendExtension({'header_extra_attrs': {'onclick': 'alert(1)'}})


if __name__ == '__main__':
    unittest.main()
