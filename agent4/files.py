import hashlib
from pathlib import Path


def text(p):
    return Path(p).read_text('utf8')


def hash_text(value):
    return hashlib.sha256(value.encode()).hexdigest()


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()
