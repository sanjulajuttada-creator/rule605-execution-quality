"""
Step 2 - parse raw payloads into typed Parquet files.

* Detailed reports (pipe-delimited, 55 columns) -> data/clean/detailed/{reporter}_{yyyymm}_{n}.parquet
* Summary reports (CSV, 18 columns)            -> data/clean/summary/{reporter}_{yyyymm}_{n}.parquet
* Rows that can't be parsed                    -> data/rejects/rejected_rows.csv (with the reason)
* Cells that aren't valid numbers              -> data/rejects/bad_values.csv

Nothing is silently dropped: every input line ends up in a parquet file, the rejects file,
or the parse log (header / blank lines).
"""
from __future__ import annotations

from pathlib import Path

import pandas as pd

from .io_utils import RawMember
from .spec import DETAILED_COLUMNS, SUMMARY_COLUMNS, norm_header


def _split_lines(text: str) -> list[str]:
    return [ln for ln in text.splitlines()]


def _coerce(df: pd.DataFrame, spec, source: str, bad_values: list[dict]) -> pd.DataFrame:
    out = pd.DataFrame(index=df.index)
    for _, col, typ in spec:
        s = df[col].astype(str).str.strip().str.strip('"')
        if typ == "str":
            out[col] = s.str.upper().replace({"": None})
            continue
        blank = s.eq("")
        num = pd.to_numeric(s.str.replace(",", "", regex=False), errors="coerce")
        bad = num.isna() & ~blank
        if bad.any():
            for idx in df.index[bad][:500]:
                bad_values.append({"source": source, "line_no": int(df.at[idx, "line_no"]),
                                   "column": col, "raw_value": df.at[idx, col]})
        out[col] = num.astype("Int64") if typ == "int" else num.astype("float64")
    return out


def parse_detailed(member: RawMember, rejects: list[dict], bad_values: list[dict], log: list[dict]) -> pd.DataFrame:
    text = member.read_text()
    lines = _split_lines(text)
    ncol = len(DETAILED_COLUMNS)
    seps = ncol - 1
    expected_headers = [norm_header(h) for h, _, _ in DETAILED_COLUMNS]
    good_lines, good_no, blank, header_seen, n_rej = [], [], 0, False, 0
    # Pass 1: cheap line checks in Python; keep only well-formed lines as text so the
    # C CSV parser does the heavy lifting (real files can run to millions of rows).
    for i, line in enumerate(lines, start=1):
        if not line.strip():
            blank += 1
            continue
        k = line.count("|")
        if k == seps + 1 and line.rstrip().endswith("|"):
            line, k = line.rstrip()[:-1], seps      # tolerate one trailing pipe
        if norm_header(line.split("|", 1)[0]) == "dsgntparticipant":
            header_seen = True
            got = [norm_header(p) for p in line.split("|")]
            if got != expected_headers:
                diffs = [(j + 1, e, g) for j, (e, g) in enumerate(zip(expected_headers, got)) if e != g]
                log.append({"source": member.display, "event": "header_mismatch",
                            "detail": f"{len(got)} cols; first diffs {diffs[:5]}"})
            continue
        if k != seps:
            rejects.append({"source": member.display, "line_no": i,
                            "reason": f"expected {ncol} fields, got {k + 1}", "raw": line[:500]})
            n_rej += 1
            continue
        good_lines.append(line.replace('"', ""))
        good_no.append(i)
    log.append({"source": member.display, "event": "parsed",
                "detail": f"lines={len(lines)} data_rows={len(good_lines)} blank={blank} "
                          f"header={header_seen} rejected={n_rej}"})
    del lines, text
    if not good_lines:
        return pd.DataFrame(columns=[c for _, c, _ in DETAILED_COLUMNS])
    import io
    raw = pd.read_csv(io.StringIO("\n".join(good_lines)), sep="|", header=None, dtype=str,
                      keep_default_na=False, na_filter=False, quoting=3, engine="c",
                      names=[c for _, c, _ in DETAILED_COLUMNS])
    del good_lines
    raw.insert(0, "line_no", good_no)
    df = _coerce(raw, DETAILED_COLUMNS, member.display, bad_values)
    df.insert(0, "line_no", raw["line_no"].astype("int64"))
    df.insert(0, "source_file", member.display)
    return df


def parse_summary(member: RawMember, rejects: list[dict], bad_values: list[dict], log: list[dict]) -> pd.DataFrame:
    import csv
    import io
    text = member.read_text()
    reader = list(csv.reader(io.StringIO(text)))
    ncol = len(SUMMARY_COLUMNS)
    expected = [norm_header(h) for h, _, _ in SUMMARY_COLUMNS]
    good, header_seen = [], False
    col_order = list(range(ncol))
    for i, parts in enumerate(reader, start=1):
        if not parts or all(not p.strip() for p in parts):
            continue
        if norm_header(parts[0]) == "dsgntparticipant":
            header_seen = True
            got = [norm_header(p) for p in parts]
            if set(got) >= set(expected) and got[:ncol] != expected:
                col_order = [got.index(e) for e in expected]   # same names, different order
                log.append({"source": member.display, "event": "summary_columns_reordered", "detail": str(got)})
            elif not set(got) >= set(expected):
                missing = sorted(set(expected) - set(got))
                log.append({"source": member.display, "event": "header_mismatch", "detail": f"missing {missing}"})
            continue
        if len(parts) < ncol:
            rejects.append({"source": member.display, "line_no": i,
                            "reason": f"expected {ncol} fields, got {len(parts)}", "raw": ",".join(parts)[:500]})
            continue
        good.append([i] + [parts[k] for k in col_order])
    log.append({"source": member.display, "event": "parsed",
                "detail": f"rows={len(good)} header={header_seen}"})
    if not good:
        return pd.DataFrame(columns=[c for _, c, _ in SUMMARY_COLUMNS])
    raw = pd.DataFrame(good, columns=["line_no"] + [c for _, c, _ in SUMMARY_COLUMNS])
    df = _coerce(raw, SUMMARY_COLUMNS, member.display, bad_values)
    df.insert(0, "line_no", raw["line_no"].astype("int64"))
    df.insert(0, "source_file", member.display)
    return df


def parse_all(raw_root: Path, clean_root: Path, rejects_root: Path) -> None:
    manifest = pd.read_csv(raw_root / "manifest.csv", dtype=str).fillna("")
    (clean_root / "detailed").mkdir(parents=True, exist_ok=True)
    (clean_root / "summary").mkdir(parents=True, exist_ok=True)
    rejects_root.mkdir(parents=True, exist_ok=True)
    rejects, bad_values, log = [], [], []
    counts = {"detailed": 0, "summary": 0}
    for n, row in manifest.reset_index(drop=True).iterrows():
        kind = row["kind"]
        if kind not in ("detailed_amended", "summary"):
            log.append({"source": row["original_name"], "event": "skipped", "detail": kind})
            continue
        mem = RawMember(Path(row["stored_path"]), row["member"] or None)
        tag = f"{row['reporter_id'] or 'UNK'}_{row['rpt_month'] or 0}_{n:03d}"
        if kind == "detailed_amended":
            df = parse_detailed(mem, rejects, bad_values, log)
            df.to_parquet(clean_root / "detailed" / f"{tag}.parquet", index=False)
            counts["detailed"] += len(df)
        else:
            df = parse_summary(mem, rejects, bad_values, log)
            df.to_parquet(clean_root / "summary" / f"{tag}.parquet", index=False)
            counts["summary"] += len(df)
    pd.DataFrame(rejects, columns=["source", "line_no", "reason", "raw"]).to_csv(rejects_root / "rejected_rows.csv", index=False)
    pd.DataFrame(bad_values, columns=["source", "line_no", "column", "raw_value"]).to_csv(rejects_root / "bad_values.csv", index=False)
    pd.DataFrame(log).to_csv(rejects_root / "parse_log.csv", index=False)
    print(f"[parse] detailed rows={counts['detailed']:,} summary rows={counts['summary']:,} "
          f"rejected rows={len(rejects):,} bad numeric cells={len(bad_values):,}")
    for e in log:
        if e["event"] in ("header_mismatch", "summary_columns_reordered"):
            print(f"[parse] {e['event']}: {e['source']} {e['detail']}")
