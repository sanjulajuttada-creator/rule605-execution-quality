"""Small helpers for reading raw report files (plain, .zip, .gz) without touching the originals."""
from __future__ import annotations

import gzip
import hashlib
import io
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

MONTH_RE = re.compile(r"(20\d{2})(0[1-9]|1[0-2])")
TOKEN_RE = re.compile(r"[A-Za-z][A-Za-z0-9]{2,5}")


@dataclass
class RawMember:
    """One readable text payload: a plain file, a .gz file, or one member of a .zip."""
    path: Path            # file on disk
    member: str | None    # name inside the zip, if any

    @property
    def display(self) -> str:
        return f"{self.path.name}::{self.member}" if self.member else self.path.name

    def read_bytes(self) -> bytes:
        suffix = self.path.suffix.lower()
        if self.member is not None:
            with zipfile.ZipFile(self.path) as zf:
                return zf.read(self.member)
        if suffix == ".gz":
            with gzip.open(self.path, "rb") as fh:
                return fh.read()
        return self.path.read_bytes()

    def read_text(self) -> str:
        data = self.read_bytes()
        for enc in ("utf-8-sig", "cp1252", "latin-1"):
            try:
                return data.decode(enc)
            except UnicodeDecodeError:
                continue
        return data.decode("latin-1", errors="replace")


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def list_members(path: Path) -> list[RawMember]:
    """Expand a file into readable payloads. PDFs are skipped (kept on disk, never parsed)."""
    suffix = path.suffix.lower()
    if suffix == ".pdf":
        return []
    if suffix == ".zip":
        with zipfile.ZipFile(path) as zf:
            names = [n for n in zf.namelist()
                     if not n.endswith("/") and not n.lower().endswith(".pdf")
                     and not Path(n).name.startswith(".")]
        return [RawMember(path, n) for n in names]
    return [RawMember(path, None)]


def first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line
    return ""


def sniff_kind(text: str) -> tuple[str, int]:
    """
    Classify a payload by content, not by file name.
    Returns (kind, n_fields_in_first_line) where kind is one of
    detailed_amended | summary | legacy_605 | unknown.
    """
    line = first_line(text)
    if not line:
        return "unknown", 0
    pipes, commas = line.count("|"), line.count(",")
    if pipes >= commas and pipes > 0:
        n = len(line.rstrip("\r\n").rstrip("|").split("|"))
        head = line.split("|")[0].replace("﻿", "").strip().lower()
        if head == "dsgntparticipant" or n in (55, 56):
            return "detailed_amended", n
        if 20 <= n <= 30:
            return "legacy_605", n   # pre-August-2026 format (about 26 fields)
        return "unknown", n
    if commas > 0:
        n = len(line.split(","))
        head = line.split(",")[0].replace("﻿", "").replace('"', "").strip().lower()
        if head == "dsgntparticipant" or n == 18:
            return "summary", n
        return "unknown", n
    return "unknown", 1


def ids_from_name(name: str, known_ids: set[str]) -> tuple[str | None, int | None]:
    """
    Pull reporter id and yyyymm out of names like HRTF202608.zip, 202608JNST.zip,
    202301_JNST.txt or TCDRG202607 (leading T = FINRA participant code).
    """
    stem = Path(name).name
    month = None
    m = MONTH_RE.search(stem)
    if m:
        month = int(m.group(0))
        stem_wo_month = stem[: m.start()] + " " + stem[m.end():]
    else:
        stem_wo_month = stem
    stem_wo_month = re.sub(r"\.(zip|gz|txt|csv|pdf)$", "", stem_wo_month, flags=re.I)
    rid = None
    for tok in TOKEN_RE.findall(stem_wo_month):
        t = tok.upper()
        if t in known_ids:
            rid = t
            break
        if len(t) >= 4 and t[1:] in known_ids:     # e.g. TCDRG -> CDRG
            rid = t[1:]
            break
    return rid, month
