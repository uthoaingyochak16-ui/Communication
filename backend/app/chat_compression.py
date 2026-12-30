"""Lossless text compression used by stored chat messages."""
import base64
import gzip
import re
import zlib

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator


COMPRESSED_PREFIX = "QF-GZIP-1:"


def _is_compressed(text: str) -> bool:
    if not text.startswith(COMPRESSED_PREFIX):
        return False
    try:
        payload = base64.b64decode(text[len(COMPRESSED_PREFIX):], validate=True)
        gzip.decompress(payload)
        return True
    except (ValueError, OSError, zlib.error):
        return False


def compress_text(text: str) -> str:
    if _is_compressed(text):
        return text
    payload = gzip.compress(text.encode("utf-8"), mtime=0)
    encoded = COMPRESSED_PREFIX + base64.b64encode(payload).decode("ascii")
    if text.startswith(COMPRESSED_PREFIX) or len(encoded.encode("utf-8")) < len(text.encode("utf-8")):
        return encoded
    return text


def decompress_text(text: str) -> str:
    if not text.startswith(COMPRESSED_PREFIX):
        return text
    payload = base64.b64decode(text[len(COMPRESSED_PREFIX):], validate=True)
    return gzip.decompress(payload).decode("utf-8")


def contains_text(text: str, query: str) -> bool:
    pattern = []
    escaped = False
    for character in query.casefold():
        if escaped:
            pattern.append(re.escape(character))
            escaped = False
        elif character == "\\":
            escaped = True
        elif character == "%":
            pattern.append(".*")
        elif character == "_":
            pattern.append(".")
        else:
            pattern.append(re.escape(character))
    if escaped:
        pattern.append(re.escape("\\"))
    return re.search("".join(pattern), (text or "").casefold(), re.DOTALL) is not None


class CompressedText(TypeDecorator):
    impl = Text
    cache_ok = True

    def process_bind_param(self, value, dialect):
        return compress_text(value) if value is not None else None

    def process_result_value(self, value, dialect):
        return decompress_text(value) if value is not None else None
