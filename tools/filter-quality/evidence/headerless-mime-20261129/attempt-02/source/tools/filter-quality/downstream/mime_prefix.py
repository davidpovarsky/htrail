"""Bounded representation sniff before any unclassified response is released.

Request destinations and origin MIME labels are hints, not an exemption from
inspection. No body or request identifier is persisted by this module.
"""
from __future__ import annotations
import zlib
import re

DECODED_PREFIX = 512
ENCODED_PREFIX = 65_536
PREFIX_SECONDS = 18.0
PREFIX_SLOTS = 128
SNIFFED_KEY = 'pureline_sniffed_image'


def supported_accept_encoding(value: str) -> str:
    """Advertise only codecs this bounded gate can inspect and the client accepts."""
    if len(value) > 4096 or len(value.split(',')) > 32:
        return 'identity'
    explicit = {}
    for item in value.lower().split(','):
        parts = [part.strip() for part in item.split(';')]
        if parts[0] not in {'gzip', 'x-gzip', 'deflate', 'br', 'identity', '*'}:
            continue
        quality = 1.0
        if len(parts) > 2:
            continue
        if len(parts) == 2:
            match = re.fullmatch(r'q=(0(?:\.[0-9]{0,3})?|1(?:\.0{0,3})?)', parts[1])
            if match is None:
                continue
            quality = float(match.group(1))
        explicit[parts[0]] = quality
    output = []
    for name in ('gzip', 'x-gzip', 'deflate', 'br', 'identity'):
        quality = explicit.get(name, explicit.get('*', 1.0 if name == 'identity' else 0.0))
        if quality > 0:
            output.append(name + ('' if quality == 1 else ';q=' + format(quality, '.3f').rstrip('0').rstrip('.')))
    # An explicit identity refusal is preserved if nothing supported remains;
    # the origin may correctly return406 rather than an undecodable response.
    return ', '.join(output) if output else 'identity;q=0'


class PrefixFailure(ValueError):
    def __init__(self, reason):
        self.reason = reason
        super().__init__(reason)


SIGNATURES = (
    (b'\xff\xd8\xff', 'image/jpeg'),
    (b'\x89PNG\r\n\x1a\n', 'image/png'),
    (b'GIF87a', 'image/gif'), (b'GIF89a', 'image/gif'),
    (b'BM', 'image/bmp'),
    (b'II\x2a\x00', 'image/tiff'), (b'MM\x00\x2a', 'image/tiff'),
    (b'\x00\x00\x01\x00', 'image/x-icon'), (b'\x00\x00\x02\x00', 'image/x-icon'),
    (b'\xff\x0a', 'image/jxl'),
    (b'\x00\x00\x00\x0cJXL \r\n\x87\n', 'image/jxl'),
)


def classify_prefix(data: bytes, *, final=False):
    """Return a MIME, 'nonimage', or None when more bounded bytes are needed."""
    for signature, mime in SIGNATURES:
        if data.startswith(signature):
            return mime
    if not data:
        return 'nonimage' if final else None
    if any(signature.startswith(data) for signature, _ in SIGNATURES):
        return None
    if b'RIFF'.startswith(data) or data.startswith(b'RIFF'):
        if len(data) < 12:
            return None
        return 'image/webp' if data[8:12] == b'WEBP' else 'nonimage'
    # ISO BMFF still-image containers. Video brands retain their original route.
    if data[0] == 0 and len(data) < 16 and not final:
        return None
    if len(data) >= 16 and data[4:8] == b'ftyp':
        if data[8:12] in {b'avif', b'avis'}:
            return 'image/avif'
        if data[8:12] in {b'heic', b'heix', b'hevc', b'hevx', b'mif1', b'msf1'}:
            return 'image/heif'
        return 'nonimage'
    # XML can start with BOM, whitespace, declarations and comments. A long or
    # truncated prolog remains undecided and is safely rejected at the bound.
    text = data
    boms = ((b'\xff\xfe\x00\x00', 'utf-32', 4), (b'\x00\x00\xfe\xff', 'utf-32', 4),
            (b'\xff\xfe', 'utf-16', 2), (b'\xfe\xff', 'utf-16', 2),
            (b'\xef\xbb\xbf', 'utf-8-sig', 1))
    if any(marker.startswith(text) and len(text) < len(marker) for marker, _, _ in boms):
        return None
    encoding = None
    for marker, codec, unit in boms:
        if text.startswith(marker):
            encoding = (codec, unit)
            break
    if encoding is None:
        # XML's standard BOM-free UTF16/32 signatures need the same fragment
        # handling. This view alone is normalized; wire bytes stay untouched.
        starts = ((b'<\x00\x00\x00', 'utf-32-le', 4), (b'\x00\x00\x00<', 'utf-32-be', 4),
                  (b'<\x00', 'utf-16-le', 2), (b'\x00<', 'utf-16-be', 2))
        if any(marker.startswith(text) and len(text) < len(marker) for marker, _, _ in starts):
            return None
        for marker, codec, unit in starts:
            if text.startswith(marker):
                encoding = (codec, unit)
                break
    if encoding is not None:
        try:
            codec, unit = encoding
            text = text[:len(text)//unit*unit].decode(codec).encode('utf-8')
        except (UnicodeError, LookupError):
            return None
    text = text.lstrip(b' \t\r\n\f')
    for _ in range(32):
        if not text:
            return None
        if text.startswith(b'<!--'):
            end = text.find(b'-->', 4)
            if end < 0:
                return None
            text = text[end+3:].lstrip(b' \t\r\n\f')
            continue
        if text.startswith(b'<?'):
            end = text.find(b'?>', 2)
            if end < 0:
                return None
            text = text[end+2:].lstrip(b' \t\r\n\f')
            continue
        lower = text.lower()
        if lower.startswith(b'<!doctype'):
            tail = lower[9:].lstrip()
            if tail.startswith(b'svg'):
                return 'image/svg+xml'
            if tail.startswith(b'html'):
                return 'nonimage'
            if b'svg'.startswith(tail) or b'html'.startswith(tail):
                return None
            raise PrefixFailure('mime-prefix-unknown-doctype')
        if text[:1] == b'<' and len(text) > 1 and (65 <= text[1] <= 90 or 97 <= text[1] <= 122):
            match = re.match(rb'<([A-Za-z_][A-Za-z0-9_.:\-]*)([\s/>])', text)
            if match is None:
                return None
            return 'image/svg+xml' if match.group(1).split(b':')[-1] == b'svg' else 'nonimage'
        if any(marker.startswith(text) for marker in (b'<svg', b'<!--', b'<?', b'<!DOCTYPE', b'<!doctype')):
            return None
        return 'nonimage'
    raise PrefixFailure('mime-prefix-prolog-limit')


def _decoded_prefix(raw: bytes, encodings: list[str]) -> bytes:
    value = raw
    for index, encoding in enumerate(reversed(encodings)):
        maximum = DECODED_PREFIX if index == len(encodings)-1 else ENCODED_PREFIX
        if encoding in {'gzip', 'x-gzip', 'deflate'}:
            try:
                decoder = zlib.decompressobj(31 if encoding != 'deflate' else 15)
                value = decoder.decompress(value, maximum)
            except zlib.error:
                if encoding != 'deflate':
                    raise PrefixFailure('mime-prefix-decode-error') from None
                try:
                    value = zlib.decompressobj(-15).decompress(value, maximum)
                except zlib.error:
                    raise PrefixFailure('mime-prefix-decode-error') from None
        elif encoding == 'br':
            import brotli
            try:
                decoder = brotli.Decompressor()
                value = decoder.process(value, output_buffer_limit=maximum)
            except Exception:
                raise PrefixFailure('mime-prefix-decode-error') from None
        else:
            raise PrefixFailure('mime-prefix-unsupported-encoding')
    return value[:DECODED_PREFIX]


class PrefixProbe:
    """At most64KiB wire bytes and512 decoded bytes; no retained decoder state.

    Encoded input is retried only at doubling sizes, bounding aggregate decoder
    input to less than twice the64KiB ceiling even for one-byte network events.
    """
    def __init__(self, content_encoding: str):
        if len(content_encoding) > 128:
            raise PrefixFailure('mime-prefix-unsupported-encoding')
        self.encodings = [x for item in content_encoding.split(',') if (x := item.strip().lower()) not in {'', 'identity'}]
        if len(self.encodings) > 2 or any(x not in {'gzip', 'x-gzip', 'deflate', 'br'} for x in self.encodings):
            raise PrefixFailure('mime-prefix-unsupported-encoding')
        self.raw = bytearray()
        self.next_decode = 32 if self.encodings else 1
        self.result = None
        self.decoded_attempts = 0

    def feed(self, data: bytes, *, final=False):
        if self.result is not None:
            raise RuntimeError('prefix-already-decided')
        room = ENCODED_PREFIX-len(self.raw)
        consumed = min(len(data), room)
        self.raw.extend(memoryview(data)[:consumed])
        at_limit = len(self.raw) >= ENCODED_PREFIX
        if len(self.raw) < self.next_decode and not final and not at_limit:
            return None, consumed
        if self.encodings:
            view = _decoded_prefix(bytes(self.raw), self.encodings)
            self.decoded_attempts += 1
            self.next_decode = max(32, min(ENCODED_PREFIX, len(self.raw)*2))
        else:
            view = bytes(self.raw[:DECODED_PREFIX])
        result = classify_prefix(view, final=final)
        if result is None and (final or len(view) >= DECODED_PREFIX or at_limit):
            raise PrefixFailure('mime-prefix-undecidable')
        self.result = result
        return result, consumed

    def take(self):
        if self.result is None:
            raise RuntimeError('prefix-not-decided')
        raw = bytes(self.raw)
        self.raw.clear()
        return raw


def buffered_prefix(response):
    """Same decision for synthetic/materialized responses before their hooks."""
    probe = PrefixProbe(response.headers.get('content-encoding', ''))
    raw = response.raw_content or b''
    result, _ = probe.feed(memoryview(raw)[:ENCODED_PREFIX], final=len(raw) <= ENCODED_PREFIX)
    if result is None:
        raise PrefixFailure('mime-prefix-undecidable')
    return result
