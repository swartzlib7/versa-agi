"""The arguments of an `agictl` call, handed on standard input.

An agent reaches `agictl` through `sudo`, and `sudo` writes the whole command
line it runs to the system log; the arguments of a running command can also be
read by every account on the machine. So the harness does not put what an
agent wrote on a command line. It starts `agictl --arguments-stdin` and writes
the arguments to standard input as one record:

    agictl-arguments 1 <number of bytes>\\n
    <that many bytes: the argument list as JSON>

`agictl` reads exactly those bytes. What follows is the command's own standard
input, untouched.

One file writes the record and reads it, so the two sides cannot differ.
"""

from __future__ import annotations

import json
import os

# The one word on the command line. It is fixed text of the product.
FLAG = "--arguments-stdin"

_MARK = b"agictl-arguments 1 "
_HEADER_MAX = 64
SIZE_MAX = 32 * 1024 * 1024

_handed = False


class Malformed(Exception):
    """The record cannot be read. The text says why and repeats none of it."""


def pack(arguments) -> bytes:
    """The record for one call."""
    arguments = [str(item) for item in arguments]
    if any("\0" in item for item in arguments):
        raise ValueError("an argument cannot hold a zero byte")
    body = json.dumps(arguments, ensure_ascii=True).encode("ascii")
    if len(body) > SIZE_MAX:
        raise ValueError("the arguments are too long to hand over")
    return _MARK + str(len(body)).encode("ascii") + b"\n" + body


def _read_exactly(fd: int, count: int) -> bytes:
    parts = []
    while count > 0:
        part = os.read(fd, min(count, 1 << 16))
        if not part:
            raise Malformed("standard input ended before the arguments were whole")
        parts.append(part)
        count -= len(part)
    return b"".join(parts)


def read(fd: int = 0) -> list:
    """The argument list at the start of `fd`. Reads the record and not one byte more."""
    global _handed
    if os.isatty(fd):
        raise Malformed(f"{FLAG} reads the arguments from standard input, and standard input is a terminal")
    header = b""
    while not header.endswith(b"\n"):
        if len(header) >= _HEADER_MAX:
            raise Malformed("standard input does not start with the arguments")
        byte = os.read(fd, 1)
        if not byte:
            raise Malformed("standard input does not start with the arguments")
        header += byte
    size = header[len(_MARK):-1]
    if not header.startswith(_MARK) or not size.isdigit():
        raise Malformed("standard input does not start with the arguments")
    if int(size) > SIZE_MAX:
        raise Malformed("the arguments are too long to hand over")
    try:
        arguments = json.loads(_read_exactly(fd, int(size)).decode("ascii"))
    except ValueError:
        raise Malformed("the arguments on standard input cannot be read") from None
    if not isinstance(arguments, list) or not all(isinstance(item, str) for item in arguments):
        raise Malformed("the arguments on standard input are not a list of texts")
    if any("\0" in item for item in arguments):
        raise Malformed("an argument cannot hold a zero byte")
    _handed = True
    return arguments


def handed() -> bool:
    """True when this process took its arguments from standard input, so none
    of them was ever on a command line."""
    return _handed
