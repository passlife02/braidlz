"""LZ77-style parsing with lazy matching, run tokens, and effort presets."""

from __future__ import annotations

from dataclasses import dataclass

WINDOW = 32768
MAX_MATCH = 258
MIN_MATCH = 3
RUN_MIN = 4

LEN_BASE = (3, 4, 5, 6, 7, 8, 9, 10, 11, 13, 15, 17, 19, 23, 27, 31,
            35, 43, 51, 59, 67, 83, 99, 115, 131, 163, 195, 227, 258)
LEN_EXTRA = (0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 1, 1, 2, 2, 2, 2,
             3, 3, 3, 3, 4, 4, 4, 4, 5, 5, 5, 5, 0)

DIST_BASE = (1, 2, 3, 4, 5, 7, 9, 13, 17, 25, 33, 49, 65, 97, 129, 193,
             257, 385, 513, 769, 1025, 1537, 2049, 3073, 4097, 6145,
             8193, 12289, 16385, 24577)
DIST_EXTRA = (0, 0, 0, 0, 1, 1, 2, 2, 3, 3, 4, 4, 5, 5, 6, 6,
              7, 7, 8, 8, 9, 9, 10, 10, 11, 11, 12, 12, 13, 13)

LITERAL_COUNT = 256
RUN_BASE = 257
MATCH_BASE = 286
SYMBOL_ALPHABET = 315
DISTANCE_ALPHABET = 30

_LEN_INDEX = [0] * 259
for _i, (_base, _extra) in enumerate(zip(LEN_BASE, LEN_EXTRA)):
    for _length in range(_base, min(_base + (1 << _extra), MAX_MATCH + 1)):
        if _length == MAX_MATCH and _i != len(LEN_BASE) - 1:
            continue
        _LEN_INDEX[_length] = _i

_DIST_INDEX = [0] * (WINDOW + 1)
for _i, (_base, _extra) in enumerate(zip(DIST_BASE, DIST_EXTRA)):
    for _distance in range(_base, _base + (1 << _extra)):
        _DIST_INDEX[_distance] = _i


def length_code(length: int) -> int:
    """Return the 0-based length slot for an LZ match/run length."""
    if length < MIN_MATCH or length > MAX_MATCH:
        raise ValueError(f"match length outside 3..258: {length}")
    return _LEN_INDEX[length]


def distance_code(distance: int) -> int:
    """Return the 0-based distance slot for a back-reference distance."""
    if distance < 1 or distance > WINDOW:
        raise ValueError(f"distance outside 1..32768: {distance}")
    return _DIST_INDEX[distance]


@dataclass(frozen=True, slots=True)
class Effort:
    chain_limit: int
    lazy: bool
    nice_len: int


EFFORTS = {
    "fast": Effort(chain_limit=8, lazy=False, nice_len=24),
    "balanced": Effort(chain_limit=48, lazy=True, nice_len=64),
    "intense": Effort(chain_limit=256, lazy=True, nice_len=258),
}


def _run_at(data: bytes, pos: int, limit: int = MAX_MATCH) -> int:
    n = len(data)
    if pos + 1 >= n:
        return 1
    value = data[pos]
    end = min(n, pos + limit)
    cursor = pos + 1
    while cursor < end and data[cursor] == value:
        cursor += 1
    return cursor - pos


def tokenize_rle(data: bytes, min_run: int = RUN_MIN) -> list[tuple]:
    """Encode repeated bytes as RLE tokens and everything else literally."""
    tokens: list[tuple] = []
    i = 0
    n = len(data)
    while i < n:
        run = _run_at(data, i)
        if run >= min_run:
            while run > 0:
                if run > MAX_MATCH:
                    # Leave either a full final run (4+) or nothing behind.
                    chunk = MAX_MATCH if run - MAX_MATCH == 0 or run - MAX_MATCH >= min_run else run - min_run
                    if chunk < min_run:
                        chunk = MAX_MATCH
                else:
                    chunk = run
                tokens.append(("run", data[i], chunk))
                i += chunk
                run -= chunk
        else:
            tokens.append(("lit", data[i]))
            i += 1
    return tokens


class MatchFinder:
    """Three-byte hash chains inside one independently decodable block."""

    __slots__ = ("data", "n", "effort", "heads", "prev", "limit")

    def __init__(self, data: bytes, effort: Effort) -> None:
        self.data = data
        self.n = len(data)
        self.effort = effort
        self.heads: dict[int, int] = {}
        self.prev = [-1] * self.n
        self.limit = effort.nice_len

    def add(self, pos: int) -> None:
        if pos + 2 >= self.n:
            return
        d = self.data
        key = (d[pos] << 16) | (d[pos + 1] << 8) | d[pos + 2]
        old = self.heads.get(key, -1)
        self.prev[pos] = old
        self.heads[key] = pos

    def find(self, pos: int) -> tuple[int, int]:
        """Return (length, nearest_best_distance), or (0, 0)."""
        if pos + 2 >= self.n:
            return 0, 0
        d = self.data
        limit = min(MAX_MATCH, self.n - pos, self.limit)
        if limit < MIN_MATCH:
            return 0, 0
        key = (d[pos] << 16) | (d[pos + 1] << 8) | d[pos + 2]
        candidate = self.heads.get(key, -1)
        best_len = MIN_MATCH - 1
        best_dist = 0
        checked = 0
        chain_limit = self.effort.chain_limit
        prev = self.prev
        while candidate >= 0 and checked < chain_limit:
            distance = pos - candidate
            if distance > WINDOW:
                break
            # Cheap rejection before walking the candidate byte by byte.
            if d[candidate + best_len] == d[pos + best_len]:
                length = 0
                while length < limit and d[candidate + length] == d[pos + length]:
                    length += 1
                if length > best_len:
                    best_len = length
                    best_dist = distance
                    if length >= limit:
                        break
            candidate = prev[candidate]
            checked += 1
        if best_len >= MIN_MATCH:
            return best_len, best_dist
        return 0, 0


def tokenize_lz(
    data: bytes,
    effort: str | Effort = "balanced",
    *,
    lazy: bool | None = None,
) -> list[tuple]:
    """Parse bytes to ``lit``, ``run`` and ``match`` tokens.

    Runs of four or more repeated bytes become RUN tokens. For matches we use
    the classic one-byte lazy decision: if stepping forward unlocks a clearly
    longer token, spend the current byte as a literal.
    """
    if isinstance(effort, str):
        try:
            profile = EFFORTS[effort]
        except KeyError as exc:
            raise ValueError(f"unknown effort: {effort}") from exc
    else:
        profile = effort
    if lazy is None:
        lazy = profile.lazy
    finder = MatchFinder(data, profile)
    tokens: list[tuple] = []
    n = len(data)
    i = 0
    while i < n:
        run = _run_at(data, i)
        if run >= RUN_MIN:
            for p in range(i, i + run):
                finder.add(p)
            tokens.append(("run", data[i], run))
            i += run
            continue

        length, distance = finder.find(i)
        if length >= MIN_MATCH:
            finder.add(i)  # available to the lazy look-ahead, harmless if consumed
            if lazy and length < MAX_MATCH and i + 1 < n:
                next_run = _run_at(data, i + 1)
                if next_run >= RUN_MIN:
                    next_length = next_run
                else:
                    next_length, _ = finder.find(i + 1)
                if next_length > length + 1:
                    tokens.append(("lit", data[i]))
                    i += 1
                    continue
            tokens.append(("match", length, distance))
            for p in range(i + 1, i + length):
                finder.add(p)
            i += length
        else:
            tokens.append(("lit", data[i]))
            finder.add(i)
            i += 1
    return tokens


def expand_tokens(tokens: list[tuple] | tuple, expected_size: int | None = None) -> bytes:
    """Materialise tokens to bytes, including overlapping back-references."""
    out = bytearray()
    for token in tokens:
        kind = token[0]
        if kind == "lit":
            out.append(token[1])
        elif kind == "run":
            length = token[2]
            if expected_size is not None and len(out) + length > expected_size:
                raise ValueError("tokens expand beyond the expected size")
            out.extend(bytes([token[1]]) * length)
        elif kind == "match":
            length, distance = token[1], token[2]
            if distance < 1 or distance > len(out):
                raise ValueError(f"invalid match distance {distance} at {len(out)}")
            if expected_size is not None and len(out) + length > expected_size:
                raise ValueError("tokens expand beyond the expected size")
            for _ in range(length):
                out.append(out[-distance])
        else:
            raise ValueError(f"unknown token kind: {kind!r}")
    if expected_size is not None and len(out) != expected_size:
        raise ValueError(f"tokens produced {len(out)} bytes, expected {expected_size}")
    return bytes(out)
