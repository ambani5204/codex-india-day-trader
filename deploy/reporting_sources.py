"""Preserve every restored sidecar phase as independent reporting evidence.

Sources are only read. Separate verified copies adapt suite.jsonl to the existing
YYYY-MM-DD*.jsonl reader contract; no raw streams are combined or deduplicated.
"""
import argparse
import datetime as dt
from pathlib import Path

from deploy.strategy_journal_archive import KINDS, PHASES, ROOT

DEFAULT_JOURNAL_DIRS = ("trader/paper_upstox", "trader/strategy_suite_live",
                        "trader/three_candle_live", "trader/ema9_ema15_live",
                        "trader/ema9_v2_live")


def discover_sidecars(archive_root=ROOT, dates=None):
    """Discover known date/phase/kind paths without writing or parsing journals."""
    root = Path(archive_root)
    selected = set(dates) if dates is not None else None
    if selected is not None:
        for date in selected:
            if dt.date.fromisoformat(date).isoformat() != date:
                raise ValueError("Invalid reporting date")
    if not root.exists():
        return []
    sources = []
    for day in sorted(root.iterdir()):
        if not day.is_dir() or (selected is not None and day.name not in selected):
            continue
        try:
            if dt.date.fromisoformat(day.name).isoformat() != day.name:
                continue
        except ValueError:
            continue
        for phase in PHASES:
            for kind in KINDS:
                source = day / phase / (kind + ".jsonl")
                if source.is_file():
                    sources.append((day.name, phase, kind, source))
    return sources


def report_directories(*, stage_root, archive_root=ROOT, journal_dirs=DEFAULT_JOURNAL_DIRS, dates=None):
    """Return existing live dirs plus one isolated reporting dir per archived phase/kind.

    The caller owns the staging directory lifetime. Existing copies must match
    exactly; collisions fail rather than overwrite. Repeated calls are idempotent.
    """
    stage = Path(stage_root).resolve()
    inputs = [Path(archive_root), *(Path(d) for d in journal_dirs)]
    for source_root in inputs:
        resolved = source_root.resolve()
        if stage.is_relative_to(resolved) or resolved.is_relative_to(stage):
            raise ValueError("Reporting stage must be separate from original sources")
    directories, seen = [], set()
    for source_root in inputs[1:]:
        if source_root.is_dir() and source_root.resolve() not in seen:
            directories.append(str(source_root))
            seen.add(source_root.resolve())
    for date, phase, kind, source in discover_sidecars(archive_root, dates):
        folder = stage / date / phase / kind
        target = folder / (date + ".jsonl")
        raw = source.read_bytes()
        folder.mkdir(parents=True, exist_ok=True)
        try:
            with target.open("xb") as output:
                output.write(raw)
        except FileExistsError:
            if target.read_bytes() != raw:
                raise RuntimeError("Reporting phase staging conflict; reconciliation required") from None
        if target.read_bytes() != raw or source.read_bytes() != raw:
            raise RuntimeError("Reporting phase changed during staging; reconciliation required")
        if folder not in seen:
            directories.append(str(folder))
            seen.add(folder)
    return directories


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive-root", default=str(ROOT))
    parser.add_argument("--stage-root", required=True)
    parser.add_argument("--journal-dir", nargs="+", default=list(DEFAULT_JOURNAL_DIRS))
    parser.add_argument("--date", action="append")
    args = parser.parse_args()
    for directory in report_directories(stage_root=args.stage_root, archive_root=args.archive_root,
                                        journal_dirs=args.journal_dir, dates=args.date):
        print(directory)


if __name__ == "__main__":
    main()
