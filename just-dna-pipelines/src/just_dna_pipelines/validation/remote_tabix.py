"""Read single positions from a bgzipped, tabix-indexed text file over HTTP, by byte ranges (RM17 V5).

Pure Python on purpose: pysam has no native Windows build, and the project runs there. The index (`.tbi`) is fetched
once and cached; each query reads only the BGZF blocks the index names for that position.

The `.tbi` layout is htslib's (SAMv1 spec, section 5.2): magic `TBI\\1`, the column settings, the sequence names, then
per sequence its binning index (bin, chunks of virtual offsets) and its linear index (16 kb windows).
"""

import gzip
import struct
import time
import urllib.error
import urllib.request
import zlib
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Optional

from eliot import log_message

RangeReader = Callable[[int, int], bytes]
LINEAR_SHIFT = 14
MAX_BLOCK = 65536


@dataclass
class TabixIndex:
    names: list[str]
    col_seq: int
    col_beg: int
    meta: str
    skip: int
    bins: list[dict[int, list[tuple[int, int]]]]
    linear: list[list[int]]

    @classmethod
    def parse(cls, data: bytes) -> "TabixIndex":
        raw = gzip.decompress(data)
        if raw[:4] != b"TBI\x01":
            raise ValueError("not a tabix index")
        n_ref, _fmt, col_seq, col_beg, _col_end, meta, skip, l_nm = struct.unpack_from("<8i", raw, 4)
        at = 36
        names = [n.decode() for n in raw[at:at + l_nm].split(b"\x00") if n]
        at += l_nm
        bins, linear = [], []
        for _ in range(n_ref):
            (n_bin,) = struct.unpack_from("<i", raw, at)
            at += 4
            ref_bins: dict[int, list[tuple[int, int]]] = {}
            for _ in range(n_bin):
                b, n_chunk = struct.unpack_from("<Ii", raw, at)
                at += 8
                chunks = struct.unpack_from(f"<{2 * n_chunk}Q", raw, at)
                at += 16 * n_chunk
                ref_bins[b] = list(zip(chunks[0::2], chunks[1::2]))
            (n_intv,) = struct.unpack_from("<i", raw, at)
            at += 4
            linear.append(list(struct.unpack_from(f"<{n_intv}Q", raw, at)))
            at += 8 * n_intv
            bins.append(ref_bins)
        return cls(names, col_seq, col_beg, chr(meta) if meta else "", skip, bins, linear)

    def chunks(self, name: str, beg: int, end: int) -> list[tuple[int, int]]:
        """Virtual-offset chunks that can hold records overlapping [beg, end) (0-based), merged and sorted."""
        if name not in self.names:
            return []
        i = self.names.index(name)
        lin = self.linear[i]
        min_off = lin[min(beg >> LINEAR_SHIFT, len(lin) - 1)] if lin else 0
        found = [c for b in reg2bins(beg, end) for c in self.bins[i].get(b, []) if c[1] > min_off]
        merged: list[tuple[int, int]] = []
        for s, e in sorted(found):
            if merged and s <= merged[-1][1]:
                merged[-1] = (merged[-1][0], max(merged[-1][1], e))
            else:
                merged.append((max(s, min_off), e))
        return merged


def reg2bins(beg: int, end: int) -> list[int]:
    """The bins a 0-based [beg, end) region can fall in (UCSC binning, 6 levels, as htslib's tabix)."""
    end -= 1
    bins = [0]
    for offset, shift in ((1, 26), (9, 23), (73, 20), (585, 17), (4681, 14)):
        bins.extend(range(offset + (beg >> shift), offset + (end >> shift) + 1))
    return bins


def inflate_blocks(data: bytes) -> bytes:
    """Concatenated BGZF blocks to text; a block cut short at the end of a range read is dropped."""
    out = []
    while data:
        d = zlib.decompressobj(31)
        try:
            chunk = d.decompress(data)
        except zlib.error:
            break
        if not d.eof:
            break
        out.append(chunk)
        data = d.unused_data
    return b"".join(out)


def http_range_reader(url: str, retries: int = 4) -> RangeReader:
    def read(start: int, length: int) -> bytes:
        request = urllib.request.Request(url, headers={"Range": f"bytes={start}-{start + length - 1}"})
        for attempt in range(retries):
            try:
                with urllib.request.urlopen(request, timeout=60) as response:
                    return response.read()
            except (urllib.error.URLError, TimeoutError, ConnectionError) as e:
                log_message(message_type="remote_tabix:retry", url=url, attempt=attempt + 1, error=str(e))
                time.sleep(5 * (attempt + 1))
        raise OSError(f"range read failed after {retries} attempts: {url}")
    return read


def cached_index(url: str, cache_dir: Path) -> bytes:
    """The `.tbi` at `url`, fetched once into `cache_dir` (named by the URL's last part)."""
    cache_dir.mkdir(parents=True, exist_ok=True)
    local = cache_dir / url.rsplit("/", 1)[-1]
    if not local.exists():
        tmp = local.with_suffix(local.suffix + ".part")
        with urllib.request.urlopen(url, timeout=120) as response:
            tmp.write_bytes(response.read())
        tmp.replace(local)
    return local.read_bytes()


class RemoteTabix:
    """One bgzipped, tabix-indexed file read by ranges; `header()` and `fetch(chrom, pos)` (1-based)."""

    def __init__(self, read: RangeReader, index: TabixIndex) -> None:
        self.read = read
        self.index = index

    def header(self) -> list[str]:
        """The first line's column names, a leading '#' dropped."""
        text = inflate_blocks(self.read(0, MAX_BLOCK))
        return text.split(b"\n", 1)[0].decode().lstrip("#").split("\t")

    def contig(self, chrom: str) -> Optional[str]:
        """The file's own name for a contig given as '1' / 'chr1' / 'X' (FinnGen calls X '23')."""
        bare = chrom.removeprefix("chr")
        for candidate in (bare, f"chr{bare}", {"X": "23", "Y": "24"}.get(bare)):
            if candidate and candidate in self.index.names:
                return candidate
        return None

    def fetch(self, chrom: str, pos: int) -> list[list[str]]:
        """Every record whose position column equals `pos` (1-based)."""
        name = self.contig(chrom)
        if name is None:
            return []
        rows = []
        for beg, end in self.index.chunks(name, pos - 1, pos):
            first = beg >> 16
            text = inflate_blocks(self.read(first, (end >> 16) - first + MAX_BLOCK))[beg & 0xFFFF:]
            for line in text.split(b"\n"):
                fields = line.decode(errors="replace").split("\t")
                if len(fields) < max(self.index.col_seq, self.index.col_beg) or \
                        (self.index.meta and fields[0].startswith(self.index.meta)):
                    continue
                if fields[self.index.col_seq - 1] != name:
                    continue
                try:
                    p = int(fields[self.index.col_beg - 1])
                except ValueError:
                    continue
                if p == pos:
                    rows.append(fields)
                elif p > pos:
                    break
        return rows
