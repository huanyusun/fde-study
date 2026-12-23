"""W09: the current turn's request id, trace id and tracer, shared by the agent, the W05 nodes and the W08 runtime."""
import contextlib, contextvars, os, uuid
from opentelemetry import trace
TURN = contextvars.ContextVar('fde_turn', default=None)
def new_request_id(): return 'req-' + uuid.uuid4().hex
def release():
    return {'release.version': os.environ.get('FDE_RELEASE_VERSION', 'unversioned'), 'release.group': os.environ.get('FDE_RELEASE_GROUP', 'stable'),
            'prompt.version': os.environ.get('FDE_PROMPT_VERSION', 'unversioned')}
def usage_attributes(usage, attempts):
    """Tokens of one logical call, all attempts summed (aggregate_usage). Cache tokens: the provider's number when it gave one,
    otherwise None (unknown), never 0."""
    u = usage or {}; d = u.get('prompt_tokens_details') or {}
    cr = d.get('cached_tokens'); cw = d.get('cache_creation_tokens')
    return {'model.attempts': attempts, 'tokens.input': u.get('prompt_tokens'), 'tokens.output': u.get('completion_tokens'),
            'tokens.cache_read': cr, 'tokens.cache_write': cw, 'tokens.source': 'provider' if cr is not None else 'unknown'}
def set_all(span, attrs):
    for k, v in attrs.items():
        if v is not None: span.set_attribute(k, v)
def span(owner, name):
    """A span from owner's tracer; a non-recording one when owner has none (test stubs, engines without tracing)."""
    tracer = getattr(owner, 'tracer', None)
    return tracer.start_as_current_span(name) if tracer is not None else contextlib.nullcontext(trace.INVALID_SPAN)
@contextlib.contextmanager
def turn_scope(span, tracer, identity=None):
    """One agent.run turn: a new request id on the span (request.id, release settings, account.id) and in TURN, so the W05
    nodes and the W08 runtime of this turn see it. TURN is reset when the turn ends, also on an error."""
    request_id = new_request_id()
    set_all(span, {'request.id': request_id, **release(), 'account.id': identity.get('account_id') if isinstance(identity, dict) else identity})
    token = TURN.set({'request_id': request_id, 'trace_id': format(span.get_span_context().trace_id, '032x'), 'tracer': tracer,
                       'identity': dict(identity) if isinstance(identity, dict) else None})
    try: yield request_id
    finally: TURN.reset(token)


class _Outbound:
    def __init__(self, span):
        self.span = span; ctx = span.get_span_context()
        self.span_id = format(ctx.span_id, '016x') if ctx.is_valid else None
        self.headers = {'traceparent': f"00-{format(ctx.trace_id, '032x')}-{self.span_id}-01"} if ctx.is_valid else {}
    def status(self, http_status, code=None):
        """What came back: the HTTP status (None when no answer arrived) and the system's error code, if any."""
        if http_status is not None: self.span.set_attribute('http.response.status_code', int(http_status))
        else: self.span.set_attribute('http.response.status_code.known', False)
        if code: self.span.set_attribute('marketing.code', str(code))


@contextlib.contextmanager
def outbound(method, path):
    """One request to the marketing system, opened by the customer's connector around its HTTP call:

        with outbound(method, path) as out:
            headers.update(out.headers)      # traceparent: this turn's trace id and this request's span id
            ... send ...
            out.status(http_status, code)

    Inside an agent.run turn it opens a marketing.request span and remembers the span id for the action log line that
    follows the request (correlation.span_ids). Outside a turn (W08 evaluations, unit tests) the headers are empty and no
    span is opened, so a W08 connector that never calls it is unchanged."""
    turn = TURN.get()
    if not turn:
        yield _Outbound(trace.INVALID_SPAN); return
    with turn['tracer'].start_as_current_span('marketing.request') as span:
        span.set_attribute('http.request.method', method); span.set_attribute('url.path', path)
        out = _Outbound(span)
        if out.span_id: turn.setdefault('pending_spans', []).append(out.span_id)
        yield out


def take_span_ids():
    """The span ids of the marketing requests sent since the last action log line of this turn, in order."""
    turn = TURN.get()
    if not turn: return []
    ids = turn.get('pending_spans') or []; turn['pending_spans'] = []
    return ids
