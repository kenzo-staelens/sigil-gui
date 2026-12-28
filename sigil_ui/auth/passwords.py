import hashlib
import hmac
import secrets

MIN_LENGTH = 8
_N, _R, _P = 2**14, 8, 1


def _derive(password: str, salt: bytes) -> bytes:
    return hashlib.scrypt(password.encode(), salt=salt, n=_N, r=_R, p=_P, dklen=32)


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    return f'scrypt${salt.hex()}${_derive(password, salt).hex()}'


def verify_password(password: str, stored: str) -> bool:
    try:
        scheme, salt, digest = stored.split('$')
        return scheme == 'scrypt' and hmac.compare_digest(_derive(password, bytes.fromhex(salt)), bytes.fromhex(digest))
    except ValueError:
        return False


# checked against when a username does not exist, so timing does not reveal valid names
DUMMY_HASH = hash_password(secrets.token_hex(8))
