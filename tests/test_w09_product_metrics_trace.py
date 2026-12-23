"""W09 .7: a metric agent request inside an agent.run turn is a model.call span of that turn, under the tool.call that
asked (tools/w09.py cost and checker C1 count it); outside a turn nothing is opened. The W08 harness adds a resumed turn's
usage once: the resumed run record already includes the paused record's. The same through the real Agent graph is in the
course's main repository (tests/test_w09_metrics_trace_graph.py)."""
import json, sys, tempfile, unittest
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path[:0] = [str(ROOT / 'platform'), str(ROOT / 'evals')]
from fde_product.models import ModelError
from fde_product.metrics.common import call_json
from fde_product.observability import setup
from fde_product.w09_observe import turn_scope
from fde_product.w09 import cost


class Stub:
    model = 'stub-model'
    def __init__(self, fail=False): self.fail = fail; self.last_call = {}
    def complete(self, messages, tools):
        self.last_call = {'attempts': [{'n': 1}, {'n': 2}]}   # one retry
        if self.fail: raise ModelError('MODEL_HTTP_ERROR')
        return {'role': 'assistant', 'content': '{"status": "clarify", "reason": "要哪个月？"}'}, {'prompt_tokens': 30, 'completion_tokens': 5, 'total_tokens': 35}


class CallJsonSpan(unittest.TestCase):
    def turn(self, folder, model):
        provider, tracer = setup(folder / 'trace.jsonl')
        with tracer.start_as_current_span('agent.run') as run, turn_scope(run, tracer, 'acct'):
            with tracer.start_as_current_span('tool.call') as tool:
                tool.set_attribute('tool.name', 'query_metrics')
                try: call_json('system', {'question': 'q'}, folder / 'intent-trace.json', model=model, purpose='metrics_intent')
                except ModelError: pass
        provider.shutdown()
        return [json.loads(l) for l in (folder / 'trace.jsonl').read_text(encoding='utf-8').splitlines() if l.strip()]

    def test_inside_a_turn_a_model_call_under_the_tool_call(self):
        with tempfile.TemporaryDirectory() as t:
            spans = self.turn(Path(t), Stub()); by = {s['name']: s for s in spans}
            call = by['model.call']; a = call['attributes']
            self.assertEqual(call['parent_span_id'], by['tool.call']['span_id'])
            self.assertEqual(call['trace_id'], by['agent.run']['trace_id'])
            self.assertEqual((a['model.purpose'], a['model.name'], a['model.attempts'], a['tokens.input'], a['tokens.output'], a['tokens.source']),
                             ('metrics_intent', 'stub-model', 2, 30, 5, 'unknown'))
            self.assertIs(a['tokens.cache_read.known'], False)
            u = cost.usage(spans)
            self.assertEqual((u['model_usage']['logical_calls'], u['model_usage']['attempts'], u['model_usage']['tokens_input']), (1, 2, 30))
            self.assertEqual(json.loads((Path(t) / 'intent-trace.json').read_text())['usage']['total_tokens'], 35)   # file trace as before

    def test_a_failed_request_is_still_a_model_call_with_its_error(self):
        with tempfile.TemporaryDirectory() as t:
            a = next(s for s in self.turn(Path(t), Stub(fail=True)) if s['name'] == 'model.call')['attributes']
            self.assertEqual((a['error.code'], a['model.purpose']), ('MODEL_HTTP_ERROR', 'metrics_intent'))
            self.assertNotIn('tokens.input', a)
            self.assertEqual(json.loads((Path(t) / 'intent-trace.json').read_text())['error'], 'MODEL_HTTP_ERROR')

    def test_outside_a_turn_no_span_and_the_file_trace_is_unchanged(self):
        with tempfile.TemporaryDirectory() as t:
            out = Path(t) / 'answer-trace.json'
            self.assertEqual(call_json('s', {'q': 1}, out, model=Stub(), purpose='metrics_answer'), {'status': 'clarify', 'reason': '要哪个月？'})
            record = json.loads(out.read_text())
            self.assertEqual((record['model'], record['usage']['total_tokens']), ('stub-model', 35))


class RunUsage(unittest.TestCase):
    def setUp(self):
        from w08.harness import run_usage
        self.run_usage = run_usage

    @staticmethod
    def rec(status, p, c):
        return {'status': status, 'usage': {'prompt_tokens': p, 'completion_tokens': c, 'total_tokens': p + c}}

    def test_paused_then_resumed_turn_counted_once(self):
        # A paused turn at 28,410 tokens, rejected with no further request: once, not 56,820.
        recs = [self.rec('awaiting_approval', 26957, 1453), self.rec('rejected', 26957, 1453)]
        self.assertEqual(self.run_usage(recs), {'prompt_tokens': 26957, 'completion_tokens': 1453, 'total_tokens': 28410})

    def test_resume_adds_only_its_increment_and_separate_turns_add_up(self):
        recs = [self.rec('awaiting_approval', 100, 10), self.rec('awaiting_approval', 250, 20), self.rec('completed', 300, 30),
                self.rec('completed', 40, 4)]   # a second text turn starts from zero
        self.assertEqual(self.run_usage(recs), {'prompt_tokens': 340, 'completion_tokens': 34, 'total_tokens': 374})

    def test_turns_without_pauses_are_summed_as_before(self):
        recs = [self.rec('completed', 5, 1), self.rec('clarification', 7, 2)]
        self.assertEqual(self.run_usage(recs), {'prompt_tokens': 12, 'completion_tokens': 3, 'total_tokens': 15})


if __name__ == '__main__':
    unittest.main()
