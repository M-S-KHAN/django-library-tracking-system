import gzip
import json
import os
import tempfile

from django.test import TestCase

from library import tasks

class SmokeTest(TestCase):
    def test_true(self):
        self.assertTrue(True)
        
def _build_wat_bytes(records):
    """records: list of (target_uri, payload_dict)."""
    out = b''
    for target, payload in records:
        body = json.dumps(payload).encode('utf-8')
        headers = (
            'WARC/1.0\r\n'
            'WARC-Type: metadata\r\n'
            f'WARC-Target-URI: {target}\r\n'
            'Content-Type: application/json\r\n'
            f'Content-Length: {len(body)}\r\n'
            '\r\n'
        ).encode('utf-8')
        out += headers + body + b'\r\n\r\n'
    return out


def _payload_with_links(links):
    return {
        'Envelope': {
            'Payload-Metadata': {
                'HTTP-Response-Metadata': {
                    'HTML-Metadata': {
                        'Links': [{'path': 'A@/href', 'url': u} for u in links],
                    }
                }
            }
        }
    }


class NormalizeUrlTests(TestCase):
    def test_absolute_url_lowercased_host(self):
        self.assertEqual(
            tasks._normalize_url(None, 'HTTP://Example.COM/Foo'),
            'http://example.com/Foo',
        )

    def test_relative_resolved_against_base(self):
        self.assertEqual(
            tasks._normalize_url('http://a.com/page', '/other'),
            'http://a.com/other',
        )

    def test_skips_javascript_and_mailto(self):
        self.assertIsNone(tasks._normalize_url('http://a.com/', 'javascript:void(0)'))
        self.assertIsNone(tasks._normalize_url('http://a.com/', 'mailto:x@y.com'))

    def test_strips_fragment(self):
        self.assertEqual(
            tasks._normalize_url(None, 'http://a.com/p#frag'),
            'http://a.com/p',
        )


class BuildBacklinkGraphTests(TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.wat_path = os.path.join(self.tmpdir, 'sample.wat.gz')
        self.out_path = os.path.join(self.tmpdir, 'graph.json')

        records = [
            ('http://a.com/', _payload_with_links([
                'http://b.com/x',
                'http://b.com/x',
                '/self',
                'http://c.com/',
            ])),
            ('http://d.com/', _payload_with_links([
                'http://b.com/x',
                'http://c.com/',
            ])),
            ('http://e.com/', _payload_with_links([])),
        ]
        with gzip.open(self.wat_path, 'wb') as f:
            f.write(_build_wat_bytes(records))

    def tearDown(self):
        for p in (self.wat_path, self.out_path):
            if os.path.exists(p):
                os.remove(p)
        os.rmdir(self.tmpdir)

    def test_builds_graph_and_dedupes(self):
        summary = tasks.build_backlink_graph(wat_path=self.wat_path, output_path=self.out_path)
        self.assertTrue(os.path.exists(self.out_path))
        with open(self.out_path) as f:
            data = json.load(f)

        self.assertIn('generated_at', data)
        self.assertIn('summary', data)
        self.assertIn('graph', data)

        graph = data['graph']
        self.assertEqual(sorted(graph['http://b.com/x']), ['http://a.com/', 'http://d.com/'])
        self.assertEqual(sorted(graph['http://c.com/']), ['http://a.com/', 'http://d.com/'])
        self.assertIn('http://a.com/self', graph)

        # pages_with_links: a.com and d.com had outgoing links (e.com did not)
        self.assertEqual(data['summary']['pages_with_links'], 2)
        self.assertEqual(data['summary']['target_url_count'], len(graph))
        self.assertEqual(data['summary']['edge_count'], summary['edge_count'])

    def test_missing_wat_raises(self):
        with self.assertRaises(FileNotFoundError):
            tasks.build_backlink_graph(wat_path=os.path.join(self.tmpdir, 'missing.gz'),
                                       output_path=self.out_path)


class BacklinkEndpointTests(TestCase):
    def setUp(self):
        self.tmpdir = tempfile.mkdtemp()
        self.wat_path = os.path.join(self.tmpdir, 'sample.wat.gz')
        self.graph_path = os.path.join(self.tmpdir, 'graph.json')

        records = [
            ('http://a.com/', _payload_with_links(['http://b.com/'])),
        ]
        with gzip.open(self.wat_path, 'wb') as f:
            f.write(_build_wat_bytes(records))

        self._orig_wat = tasks.DEFAULT_WAT_PATH
        self._orig_graph = tasks.DEFAULT_GRAPH_PATH
        tasks.DEFAULT_WAT_PATH = self.wat_path
        tasks.DEFAULT_GRAPH_PATH = self.graph_path
        from library import views
        views.DEFAULT_GRAPH_PATH = self.graph_path

    def tearDown(self):
        tasks.DEFAULT_WAT_PATH = self._orig_wat
        tasks.DEFAULT_GRAPH_PATH = self._orig_graph
        from library import views
        views.DEFAULT_GRAPH_PATH = self._orig_graph
        for p in (self.wat_path, self.graph_path):
            if os.path.exists(p):
                os.remove(p)
        os.rmdir(self.tmpdir)

    def test_get_builds_when_missing(self):
        self.assertFalse(os.path.exists(self.graph_path))
        resp = self.client.get('/api/backlinks/')
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertIn('graph', body)
        self.assertIn('http://b.com/', body['graph'])
        self.assertTrue(os.path.exists(self.graph_path))

    def test_rebuild_query_param_rebuilds(self):
        with open(self.graph_path, 'w') as f:
            json.dump({'generated_at': 'old', 'summary': {}, 'graph': {'stale': []}}, f)

        resp = self.client.get('/api/backlinks/?rebuild=1')
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertNotIn('stale', body['graph'])
        self.assertIn('http://b.com/', body['graph'])

    def test_serves_existing_without_rebuild(self):
        payload = {'generated_at': 'fixed', 'summary': {'edge_count': 7}, 'graph': {'x': ['y']}}
        with open(self.graph_path, 'w') as f:
            json.dump(payload, f)

        resp = self.client.get('/api/backlinks/')
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.json(), payload)
