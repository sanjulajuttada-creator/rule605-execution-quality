"""
Step 1 - organize downloads.

Copies every file from an incoming folder into data/raw/{reporter_id}/{yyyymm}/ untouched,
and writes data/raw/manifest.csv with a hash, size and what each payload looks like inside.
Reporter id and month are taken from the file *contents* when possible (columns 2 and 3),
and from the file name otherwise; disagreements are flagged.
"""
from __future__ import annotations

import csv
import shutil
from pathlib import Path

import pandas as pd

from .io_utils import ids_from_name, list_members, sha256_file, sniff_kind, first_line

MANIFEST_COLS = [
    "original_name", "stored_path", "member", "sha256", "bytes",
    "kind", "n_fields_first_line", "reporter_id", "rpt_month",
    "name_reporter_id", "name_month", "content_reporter_id", "content_month", "flag",
]


def _ids_from_content(text: str, kind: str) -> tuple[str | None, int | None]:
    """Read reporter id / month from the first data row."""
    sep = "|" if kind in ("detailed_amended", "legacy_605") else ","
    for line in text.splitlines():
        if not line.strip():
            continue
        parts = [p.strip().strip('"') for p in line.split(sep)]
        if parts[0].replace("﻿", "").lower() == "dsgntparticipant":
            continue  # header row
        if kind == "legacy_605":
            # legacy layout: participant | market center | yyyymm | symbol ...
            rid, mon = (parts[1] if len(parts) > 1 else None), (parts[2] if len(parts) > 2 else None)
        else:
            rid, mon = (parts[1] if len(parts) > 1 else None), (parts[2] if len(parts) > 2 else None)
        try:
            mon_i = int(mon) if mon else None
        except ValueError:
            mon_i = None
        return (rid.upper() if rid else None), mon_i
    return None, None


def organize(incoming: Path, raw_root: Path, firms_csv: Path) -> pd.DataFrame:
    known = set(pd.read_csv(firms_csv)["reporter_id"].str.upper())
    raw_root.mkdir(parents=True, exist_ok=True)
    manifest_path = raw_root / "manifest.csv"
    seen = set()
    rows: list[dict] = []
    if manifest_path.exists():
        old = pd.read_csv(manifest_path, dtype=str).fillna("")
        rows = old.to_dict("records")
        seen = {(r["sha256"], r["member"]) for r in rows}

    files = sorted(p for p in incoming.rglob("*") if p.is_file() and not p.name.startswith("."))
    added = 0
    for src in files:
        digest = sha256_file(src)
        name_rid, name_mon = ids_from_name(src.name, known)
        members = list_members(src)
        payload_info = []
        for mem in members:
            text = mem.read_text()
            kind, nf = sniff_kind(text)
            c_rid, c_mon = _ids_from_content(text, kind)
            payload_info.append((mem, kind, nf, c_rid, c_mon))
        if not members:  # pdf or similar: store but don't parse
            payload_info.append((None, "pdf" if src.suffix.lower() == ".pdf" else "unknown", 0, None, None))

        # decide destination folder from the first payload with content ids
        rid = next((c for _, _, _, c, _ in payload_info if c), None) or name_rid or "UNKNOWN"
        mon = next((m for _, _, _, _, m in payload_info if m), None) or name_mon or 0
        dest_dir = raw_root / rid / str(mon)
        dest_dir.mkdir(parents=True, exist_ok=True)
        dest = dest_dir / src.name
        if not dest.exists():
            shutil.copy2(src, dest)

        for mem, kind, nf, c_rid, c_mon in payload_info:
            member_name = mem.member if (mem and mem.member) else ""
            if (digest, member_name) in seen:
                continue
            flags = []
            if name_rid and c_rid and name_rid != c_rid and not c_rid.endswith(name_rid):
                flags.append("reporter_id_mismatch_name_vs_content")
            if name_mon and c_mon and name_mon != c_mon:
                flags.append("month_mismatch_name_vs_content")
            if kind == "unknown":
                flags.append("unrecognized_layout")
            if kind == "legacy_605":
                flags.append("legacy_format_not_parsed_in_core")
            rows.append({
                "original_name": src.name,
                "stored_path": str(dest),
                "member": member_name,
                "sha256": digest,
                "bytes": src.stat().st_size,
                "kind": kind,
                "n_fields_first_line": nf,
                "reporter_id": c_rid or name_rid or "",
                "rpt_month": c_mon or name_mon or "",
                "name_reporter_id": name_rid or "",
                "name_month": name_mon or "",
                "content_reporter_id": c_rid or "",
                "content_month": c_mon or "",
                "flag": ";".join(flags),
            })
            seen.add((digest, member_name))
            added += 1

    df = pd.DataFrame(rows, columns=MANIFEST_COLS)
    df.to_csv(manifest_path, index=False, quoting=csv.QUOTE_MINIMAL)
    print(f"[organize] {len(files)} files scanned, {added} new payloads, manifest -> {manifest_path}")
    if (df["flag"].astype(str) != "").any():
        print("[organize] flagged payloads:")
        print(df.loc[df["flag"].astype(str) != "", ["original_name", "member", "kind", "flag"]].to_string(index=False))
    return df
