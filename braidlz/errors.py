"""Exceptions raised by braidlz."""


class BraidError(Exception):
    """Base class for user-facing braidlz errors."""


class CodecError(BraidError):
    """The compressed bitstream is malformed or truncated."""


class ArchiveError(BraidError):
    """The archive is malformed, unsafe, or cannot be extracted."""
