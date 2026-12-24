"""Read untrusted ZIP files in memory: nothing is written under member names."""
from __future__ import annotations

import io
import lzma
import zipfile
import zlib

MAX_MEMBERS = 200
MAX_MEMBER_BYTES = 20_000_000
MAX_TOTAL_BYTES = 100_000_000


class ArchiveError(ValueError):
    """The archive is damaged or unsafe; nothing from it may be used."""


def _unsafe(name: str) -> bool:
    parts = name.replace("\\", "/").split("/")
    return name.startswith(("/", "\\")) or ".." in parts or ":" in name or "\0" in name


def read_members(raw: bytes) -> dict[str, bytes]:
    """Return ``{name: content}`` for every file, or raise ArchiveError."""
    try:
        with zipfile.ZipFile(io.BytesIO(raw)) as archive:
            infos = [i for i in archive.infolist() if not i.is_dir()]
            if not infos or len(infos) > MAX_MEMBERS:
                raise ArchiveError(f"member count {len(infos)} outside 1..{MAX_MEMBERS}")
            if len({i.filename for i in infos}) != len(infos):
                raise ArchiveError("duplicate member names")
            out: dict[str, bytes] = {}
            total = 0
            for info in infos:
                if _unsafe(info.filename):
                    raise ArchiveError(f"unsafe member name {info.filename!r}")
                if info.flag_bits & 0x1:
                    raise ArchiveError("encrypted member")
                # Bounded read: the size in the header cannot be trusted.
                with archive.open(info) as member:
                    content = member.read(MAX_MEMBER_BYTES + 1)
                total += len(content)
                if len(content) > MAX_MEMBER_BYTES or total > MAX_TOTAL_BYTES:
                    raise ArchiveError("uncompressed size over the limit")
                out[info.filename] = content
            return out
    except (zipfile.BadZipFile, zlib.error, lzma.LZMAError, OSError,  # bz2: OSError
            NotImplementedError, EOFError) as exc:
        raise ArchiveError(f"not a usable ZIP: {exc}") from exc
