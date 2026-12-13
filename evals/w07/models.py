"""Models for the W07 evaluation harness.

ScriptedModel   zero-request double: replays a fixed plan of tool-call batches and final answers, and records every
                request it would have sent, like the W06 recording double. Used to test cases and assertions.
TeeModel        wraps a real model: records every request before sending it, so the W06 residual scan can read
                what the model service actually received, and keeps each call's response ID and time in calls. A
                repeat whose response IDs equal an earlier repeat's got a cached answer, not a new one.
"""
import json
from pathlib import Path
from fde_product.models import call_summary
from fde_product.w06.recording import RecordingModel

class ScriptedModel(RecordingModel):
    """plan: list of steps. A step is a list of tool calls [{"name", "args"}], or {"final": {...}} for the final
    JSON answer of the turn. The string "final" keeps the W06 double's fixed incomplete answer."""
    mode = 'scripted'

    def reply(self, kind, messages, tools):
        if kind == 'agent' and self.plan and isinstance(self.plan[0], dict) and 'final' in self.plan[0]:
            answer = self.plan.pop(0)['final']
            return {'role': 'assistant', 'content': json.dumps(answer, ensure_ascii=False)}
        return super().reply(kind, messages, tools)

class TeeModel:
    """Keeps each outgoing request as a file, then forwards it to the wrapped model unchanged."""
    def __init__(self, inner, out):
        self.__dict__.update(inner=inner, out=Path(out), count=0, calls=[]); self.out.mkdir(parents=True, exist_ok=True)
    def __getattr__(self, name): return getattr(self.__dict__['inner'], name)
    def __setattr__(self, name, value):
        if name in self.__dict__: self.__dict__[name] = value
        else: setattr(self.__dict__['inner'], name, value)
    def complete(self, messages, tools):
        self.__dict__['count'] += 1; kind = RecordingModel.kind(messages, tools)
        (self.out / f"{self.count:04d}-{kind}.json").write_text(json.dumps({'seq': self.count, 'kind': kind, 'messages': messages, 'tools': tools}, ensure_ascii=False, indent=1, default=str))
        try: return self.__dict__['inner'].complete(messages, tools)
        finally:
            attempts = call_summary(self.__dict__['inner']).get('attempts', [])
            self.calls.append({'seq': self.count, 'kind': kind, 'response_id': next((a['response_id'] for a in reversed(attempts) if a.get('response_id')), None),
                               'attempts': len(attempts), 'seconds': round(sum(a.get('seconds', 0) for a in attempts), 3), 'error': next((a['error'] for a in attempts if a.get('error')), None)})
