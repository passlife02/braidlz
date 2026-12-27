"""braidlz — an adaptive, pure-Python lossless compression loom."""

from .codec import (
    METHODS,
    BlockStat,
    CompressionResult,
    compress,
    compress_bytes,
    decompress,
)
from .errors import ArchiveError, BraidError, CodecError

__all__ = [
    "ArchiveError",
    "BlockStat",
    "BraidError",
    "CodecError",
    "CompressionResult",
    "METHODS",
    "compress",
    "compress_bytes",
    "decompress",
]
__version__ = "0.1.0"
