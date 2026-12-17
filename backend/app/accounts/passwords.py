"""Use OpenSSL's standard scrypt implementation, never store raw passwords."""
import hashlib
import hmac
import secrets
import threading

_slots = threading.BoundedSemaphore(2)


def derive(password, salt):
    with _slots:
        return hashlib.scrypt(password.encode('utf-8'), salt=salt, n=2**17,
                              r=8, p=1, maxmem=256*1024*1024, dklen=32)


def hash_password(password):
    salt = secrets.token_bytes(16)
    return 'scrypt$' + salt.hex() + '$' + derive(password, salt).hex()


def verify_password(password, stored):
    if stored is None:
        derive(password, bytes(16))  # Missing usernames do not take a cheap path.
        return False
    try:
        algorithm, salt, expected = stored.split('$')
        if algorithm != 'scrypt':
            return False
        return hmac.compare_digest(derive(password, bytes.fromhex(salt)), bytes.fromhex(expected))
    except (ValueError, TypeError):
        return False
