"""Offline regression checks for notebook helpers and the event upload cell.

Run with: python -m unittest discover -s tests
"""
import contextlib
import io
import json
import math
from pathlib import Path
import unittest
from unittest.mock import Mock

import pandas as pd


NOTEBOOK = json.loads((Path(__file__).resolve().parents[1] / 'RSDC_uploader.ipynb').read_text(encoding='utf-8'))


def response(payload, status=200):
    return Mock(status_code=status, json=Mock(return_value=payload))


def listing(events, total=None, page_size=100):
    return response({'data': events, 'total': len(events) if total is None else total, 'pageSize': page_size})


class EventUploadTests(unittest.TestCase):
    def setUp(self):
        self.requests = Mock()
        self.ns = {
            'pd': pd, 'math': math, 'requests': self.requests,
            'RS_API_URL': 'https://example.invalid', 'headers': {}, 'category_id': '',
            'df_events': pd.DataFrame([{'Event name': 'wayfinder_next', 'Trigger': 'Next'}]),
            'df_event_index': pd.DataFrame([{'event': 'wayfinder_next', 'event_id': None}]),
            'df_existing_events': pd.DataFrame(columns=['name', 'id']),
        }
        exec(''.join(NOTEBOOK['cells'][3]['source']), self.ns)
        self.event = {'name': 'wayfinder_next', 'id': 'evt_existing'}

    def run_upload(self):
        with contextlib.redirect_stdout(io.StringIO()) as output:
            exec(''.join(NOTEBOOK['cells'][9]['source']), self.ns)
        return output.getvalue()

    def test_refreshes_empty_snapshot_and_reuses_existing_event(self):
        self.requests.get.return_value = listing([self.event])
        self.assertIn('Created 0/1 events; reused 1', self.run_upload())
        self.requests.post.assert_not_called()
        self.assertEqual(self.ns['df_event_index'].iloc[0]['event_id'], 'evt_existing')

    def test_loads_later_pages(self):
        self.requests.get.side_effect = [
            listing([{'name': 'other', 'id': 'evt_other'}], total=2, page_size=1),
            listing([self.event], total=2, page_size=1),
        ]
        self.run_upload()
        self.assertIn('page=2', self.requests.get.call_args.args[0])
        self.requests.post.assert_not_called()

    def test_failed_later_page_stops_before_post_and_clears_snapshot(self):
        self.ns['df_existing_events'] = pd.DataFrame([self.event])
        self.requests.get.side_effect = [listing([self.event], total=2, page_size=1), response({}, 500)]
        with self.assertRaisesRegex(RuntimeError, 'page 2, HTTP 500'):
            self.run_upload()
        self.requests.post.assert_not_called()
        self.assertTrue(self.ns['df_existing_events'].empty)

    def test_incomplete_listing_stops_before_post(self):
        self.requests.get.return_value = listing([], total=1)
        with self.assertRaisesRegex(RuntimeError, 'Incomplete'):
            self.run_upload()
        self.requests.post.assert_not_called()

    def test_invalid_listing_stops_before_post(self):
        for bad in [response({}, 403), response({'data': []}), listing([{'name': 'no ID'}]), listing([], page_size=0)]:
            with self.subTest(response=bad):
                self.requests.get.return_value = bad
                with self.assertRaises(RuntimeError):
                    self.run_upload()
                self.requests.post.assert_not_called()

    def test_creation_updates_cache_so_duplicate_input_does_not_post_twice(self):
        self.ns['df_events'] = pd.concat([self.ns['df_events']] * 2, ignore_index=True)
        self.requests.get.return_value = listing([])
        self.requests.post.return_value = response({'id': 'evt_new'}, 201)
        self.assertIn('Created 1/2 events; reused 1', self.run_upload())
        self.requests.post.assert_called_once()
        self.assertEqual(self.ns['df_event_index'].iloc[0]['event_id'], 'evt_new')

    def test_duplicate_conflict_refreshes_and_resolves_id(self):
        self.requests.get.side_effect = [listing([]), listing([self.event])]
        self.requests.post.return_value = response({'error': 'Event with name wayfinder_next already exists'}, 400)
        self.run_upload()
        self.assertEqual(self.ns['df_event_index'].iloc[0]['event_id'], 'evt_existing')

    def test_unresolved_duplicate_stops(self):
        self.requests.get.return_value = listing([])
        self.requests.post.return_value = response({'error': 'Event with name wayfinder_next already exists'}, 400)
        with self.assertRaisesRegex(RuntimeError, 'fresh listing cannot find it'):
            self.run_upload()

    def test_other_400_is_not_treated_as_duplicate(self):
        self.requests.get.return_value = listing([])
        self.requests.post.return_value = response({'error': 'Invalid category'}, 400)
        with self.assertRaisesRegex(RuntimeError, 'Invalid category'):
            self.run_upload()
        self.requests.get.assert_called_once()

    def test_missing_index_event_stops_before_post(self):
        self.requests.get.return_value = listing([])
        self.ns['df_event_index'] = pd.DataFrame(columns=['event', 'event_id'])
        with self.assertRaisesRegex(RuntimeError, 'missing from df_event_index'):
            self.run_upload()
        self.requests.post.assert_not_called()

    def test_bad_create_response_stops(self):
        non_json = response(None)
        non_json.json.side_effect = ValueError('not JSON')
        for bad in [non_json, response([]), response({}), response({'id': None})]:
            with self.subTest(response=bad):
                self.requests.get.return_value = listing([])
                self.requests.post.return_value = bad
                with self.assertRaises(RuntimeError):
                    self.run_upload()


if __name__ == '__main__':
    unittest.main()
