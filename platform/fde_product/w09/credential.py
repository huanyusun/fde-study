"""Credentials from the (simulated) Qinghe single sign-on: compact JWS, EdDSA (Ed25519). No model request.

The assistant holds the public key only; the private key stays with the sign-on service, so the assistant cannot make a
credential itself (an HMAC secret would let it). verify() checks the signature, the issuer, the audience and the validity
window; revocation is checked against the service's revoked list, cached for REVOKED_CACHE_SECONDS, so taking an account
back takes effect within that time however long the credential itself is valid.

Claims: iss, aud, sub (employee number), name, position (position code), org (store or region code, HQ for head office),
iat, exp, jti (credential id).
"""
import base64, json, threading, time, urllib.request

ISSUER = 'qinghe-sso'
AUDIENCE = 'member-agent'
VALIDITY_SECONDS = 7 * 24 * 3600          # author 2026-11-07: 7 days; taking access back is revocation, not expiry
REVOKED_CACHE_SECONDS = 30
CLOCK_SKEW_SECONDS = 60


class CredentialError(ValueError):
    def __init__(self, code): super().__init__(code); self.code = code


def b64(data): return base64.urlsafe_b64encode(data).rstrip(b'=').decode()
def unb64(text):
    try: return base64.urlsafe_b64decode(text + '=' * (-len(text) % 4))
    except (ValueError, TypeError): raise CredentialError('CREDENTIAL_MALFORMED') from None


def generate_key():
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
    return Ed25519PrivateKey.generate()


def private_pem(key):
    from cryptography.hazmat.primitives import serialization
    return key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption())


def public_pem(key):
    from cryptography.hazmat.primitives import serialization
    return key.public_key().public_bytes(serialization.Encoding.PEM, serialization.PublicFormat.SubjectPublicKeyInfo)


def load_private(pem):
    from cryptography.hazmat.primitives import serialization
    return serialization.load_pem_private_key(pem, password=None)


def load_public(pem):
    from cryptography.hazmat.primitives import serialization
    from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PublicKey
    key = serialization.load_pem_public_key(pem)
    if not isinstance(key, Ed25519PublicKey): raise CredentialError('PUBLIC_KEY_NOT_ED25519')
    return key


def sign(claims, private_key):
    header = b64(json.dumps({'alg': 'EdDSA', 'typ': 'JWT'}, separators=(',', ':')).encode())
    payload = b64(json.dumps(claims, ensure_ascii=False, separators=(',', ':')).encode())
    signature = private_key.sign(f'{header}.{payload}'.encode())
    return f'{header}.{payload}.{b64(signature)}'


def verify(token, public_key, now=None, revoked=()):
    """The claims of a valid credential, or CredentialError with one of: CREDENTIAL_MALFORMED, CREDENTIAL_SIGNATURE_INVALID,
    CREDENTIAL_ISSUER_INVALID, CREDENTIAL_AUDIENCE_INVALID, CREDENTIAL_EXPIRED, CREDENTIAL_NOT_YET_VALID, CREDENTIAL_REVOKED."""
    from cryptography.exceptions import InvalidSignature
    if not isinstance(token, str) or token.count('.') != 2: raise CredentialError('CREDENTIAL_MALFORMED')
    header, payload, signature = token.split('.')
    try: head = json.loads(unb64(header)); claims = json.loads(unb64(payload))
    except ValueError: raise CredentialError('CREDENTIAL_MALFORMED') from None
    if not isinstance(head, dict) or head.get('alg') != 'EdDSA' or not isinstance(claims, dict): raise CredentialError('CREDENTIAL_MALFORMED')
    try: public_key.verify(unb64(signature), f'{header}.{payload}'.encode())
    except InvalidSignature: raise CredentialError('CREDENTIAL_SIGNATURE_INVALID') from None
    now = time.time() if now is None else now
    if claims.get('iss') != ISSUER: raise CredentialError('CREDENTIAL_ISSUER_INVALID')
    if claims.get('aud') != AUDIENCE: raise CredentialError('CREDENTIAL_AUDIENCE_INVALID')
    for k in ('sub', 'position', 'org', 'jti'):
        if not isinstance(claims.get(k), str) or not claims[k]: raise CredentialError('CREDENTIAL_MALFORMED')
    if not isinstance(claims.get('exp'), (int, float)) or not isinstance(claims.get('iat'), (int, float)): raise CredentialError('CREDENTIAL_MALFORMED')
    if now > claims['exp']: raise CredentialError('CREDENTIAL_EXPIRED')
    if now + CLOCK_SKEW_SECONDS < claims['iat']: raise CredentialError('CREDENTIAL_NOT_YET_VALID')
    if claims['jti'] in set(revoked): raise CredentialError('CREDENTIAL_REVOKED')
    return claims


class RevokedList:
    """The sign-on service's revoked credential ids, fetched at most every REVOKED_CACHE_SECONDS. If the service cannot be
    reached the last list is kept; with no list at all every credential is refused (fail closed)."""
    def __init__(self, url, ttl=REVOKED_CACHE_SECONDS):
        self.url, self.ttl, self.lock = url, ttl, threading.Lock(); self.ids, self.at = None, 0.0
    def get(self):
        with self.lock:
            if self.ids is None or time.monotonic() - self.at >= self.ttl:
                try:
                    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
                    with opener.open(self.url + '/revoked', timeout=5) as r: self.ids = set(json.loads(r.read())['revoked'])
                    self.at = time.monotonic()
                except (OSError, ValueError, KeyError):
                    if self.ids is None: raise CredentialError('REVOCATION_LIST_UNAVAILABLE') from None
            return set(self.ids)
