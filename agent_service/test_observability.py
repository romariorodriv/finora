import json
import os
import unittest
from time import monotonic
from unittest.mock import patch

from .observability import correlate, domain, emit, record_provider, trace_id, traced


def events(capture):
    return [json.loads(line.split('SARELA_TRACE ', 1)[1]) for line in capture.output]


class ObservabilityTests(unittest.TestCase):
    def test_memory_and_correlated_inspection(self):
        @traced('credit', 'search')
        def search():
            emit('credit.memory.lookup', hit=True)
            return {'id': trace_id(), 'api_requests': 0, 'total_tokens': 0}

        @traced('credit', 'inspect')
        def inspect(previous):
            correlate(previous)
            record_provider('decision', 'example-model', monotonic(), {
                'id': 'resp_example', 'usage': {'input_tokens': 200, 'output_tokens': 20,
                'total_tokens': 220, 'input_tokens_details': {'cached_tokens': 0}},
                'output': [{'type': 'message', 'text': 'PRIVATE_TEST_VALUE'}],
            }, http_status=200)
            return {'api_requests': 1, 'total_tokens': 220}

        with patch.dict(os.environ, {'SARELA_MODEL_PRICES_JSON': json.dumps({'example-model': {
            'input_per_million': 1, 'cached_input_per_million': 0.5, 'output_per_million': 2}})}):
            with self.assertLogs('uvicorn.error', 'INFO') as capture:
                result = search()
                inspect(result['id'])
        logs = events(capture)
        self.assertEqual({e['trace_id'] for e in logs}, {result['id']})
        self.assertEqual(len({e['request_id'] for e in logs}), 2)
        summaries = [e for e in logs if e['event'] == 'agent.stage.completed']
        self.assertEqual([e['stage_total_tokens'] for e in summaries], [0, 220])
        self.assertEqual(summaries[1]['stage_cost_estimate_usd'], '0.00024000')
        self.assertNotIn('PRIVATE_TEST_VALUE', str(logs))

    def test_failed_call_unknown_usage(self):
        @traced('credit', 'search')
        def search():
            record_provider('search', 'example-model', monotonic(), error='HTTP_ERROR', http_status=429)
            raise RuntimeError('PRIVATE_TEST_ERROR')
        with self.assertLogs('uvicorn.error', 'INFO') as capture:
            with self.assertRaises(RuntimeError):
                search()
        last = events(capture)[-1]
        self.assertEqual(last['stage_api_requests'], 1)
        self.assertIsNone(last['stage_total_tokens'])
        self.assertIsNone(last['stage_cost_estimate_usd'])
        self.assertNotIn('PRIVATE_TEST_ERROR', str(capture.output))

    def test_url_privacy(self):
        self.assertEqual(domain('https://example.org/private?secret=abc'), 'example.org')
        self.assertIsNone(domain(None))
