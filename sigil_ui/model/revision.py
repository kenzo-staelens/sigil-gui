import hashlib

from .projection import Files


def revision_of(files: Files) -> str:
    """Stable fingerprint of a sigil, used to detect concurrent edits."""
    digest = hashlib.sha256()
    for path in sorted(files):
        digest.update(path.encode() + b'\0' + files[path].encode() + b'\0')
    return digest.hexdigest()[:16]
