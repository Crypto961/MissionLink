"""The ledger: the local SQLite database file of the IDR portal back end (default C:\\idr_portal_db\\idr_ledger.db).

The cockpit only ever opens it read-only: it cannot change, lock or damage the file, even while the
program that owns it is writing. Its contents stay on this PC and are never logged.
"""
from __future__ import annotations

import os
import sqlite3
import subprocess
from dataclasses import dataclass, field
from pathlib import Path
from typing import Optional
from urllib.parse import quote

import config

SQLITE_HEADER = b"SQLite format 3\x00"


class LedgerError(RuntimeError):
    pass


@dataclass
class Column:
    name: str
    type: str
    pk: bool = False


@dataclass
class Table:
    name: str
    kind: str  # table | view
    rows: Optional[int]
    columns: list[Column] = field(default_factory=list)


class Ledger:
    """A read-only connection to the ledger file."""

    def __init__(self, path: Path | str):
        self.path = Path(path)
        check_ledger_file(self.path)
        # mode=ro: read-only at the SQLite level. The URI form also stops SQLite from creating a file.
        uri = "file:" + quote(self.path.resolve().as_posix(), safe="/:") + "?mode=ro"
        try:
            self.conn = sqlite3.connect(uri, uri=True, timeout=5)
            self.conn.execute("PRAGMA query_only = ON")
            self.conn.execute("SELECT count(*) FROM sqlite_master").fetchone()
        except sqlite3.DatabaseError as exc:
            raise LedgerError(f"{self.path} could not be read as a database: {exc}") from exc
        self.conn.row_factory = sqlite3.Row

    def close(self) -> None:
        try:
            self.conn.close()
        except Exception:
            pass

    def tables(self) -> list[Table]:
        out = []
        rows = self.conn.execute(
            "SELECT name, type FROM sqlite_master WHERE type IN ('table', 'view') AND name NOT LIKE 'sqlite_%' ORDER BY type, name"
        ).fetchall()
        for r in rows:
            name, kind = r["name"], r["type"]
            cols = [Column(c["name"], c["type"] or "", bool(c["pk"])) for c in self.conn.execute(f"PRAGMA table_info({_ident(name)})")]
            try:
                count = self.conn.execute(f"SELECT count(*) FROM {_ident(name)}").fetchone()[0]
            except sqlite3.DatabaseError:
                count = None
            out.append(Table(name, kind, count, cols))
        return out

    def summary(self) -> dict:
        tables = self.tables()
        return {"path": str(self.path), "tables": [
            {"name": t.name, "kind": t.kind, "rows": t.rows, "columns": [c.name for c in t.columns]} for t in tables]}

    def structure_report(self) -> str:
        """Table and column names, types and row counts only. No values: safe to send for support."""
        lines = [f"Ledger structure (names and counts only, no data): {self.path.name}", ""]
        for t in self.tables():
            lines.append(f"{t.kind.upper()} {t.name}  ({t.rows if t.rows is not None else '?'} rows)")
            for c in t.columns:
                lines.append(f"    {c.name}  {c.type}{'  PRIMARY KEY' if c.pk else ''}")
            lines.append("")
        return "\n".join(lines)


def _ident(name: str) -> str:
    return '"' + name.replace('"', '""') + '"'


def check_ledger_file(path: Path) -> None:
    if not path.exists():
        raise LedgerError(f"No file at {path}.")
    if not path.is_file():
        raise LedgerError(f"{path} is a folder, not a database file.")
    try:
        with path.open("rb") as fh:
            header = fh.read(16)
    except OSError as exc:
        raise LedgerError(f"{path} cannot be opened: {exc}") from exc
    if header != SQLITE_HEADER:
        raise LedgerError(f"{path} is not a SQLite database file.")


def open_configured() -> tuple[Optional[Ledger], str]:
    """The ledger at the saved (or default) path, or (None, why not)."""
    path = config.LEDGER_DB_PATH
    try:
        return Ledger(path), ""
    except LedgerError as exc:
        return None, str(exc)


def choose_file_dialog(start: Optional[str] = None) -> Optional[str]:
    """The Windows "Open file" window, on top of the browser. Returns the chosen path, or None if cancelled."""
    if os.name != "nt":
        return None
    folder = start if start and Path(start).is_dir() else "C:\\"
    # Single quotes only inside the command: Windows argument quoting cannot break it.
    ps = (
        "Add-Type -AssemblyName System.Windows.Forms; "
        "$owner = New-Object System.Windows.Forms.Form -Property @{TopMost = $true}; "
        "$d = New-Object System.Windows.Forms.OpenFileDialog; "
        "$d.Title = 'Choose the IDR ledger database file'; "
        "$d.Filter = 'Database files (*.db;*.sqlite;*.sqlite3;*.db3)|*.db;*.sqlite;*.sqlite3;*.db3|All files (*.*)|*.*'; "
        f"$d.InitialDirectory = '{folder.replace(chr(39), chr(39) * 2)}'; "
        "if ($d.ShowDialog($owner) -eq [System.Windows.Forms.DialogResult]::OK) { [Console]::Out.Write($d.FileName) }"
    )
    try:
        out = subprocess.run(["powershell", "-NoProfile", "-NonInteractive", "-STA", "-Command", ps], capture_output=True,
                             text=True, timeout=600, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0)).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return None
    return out or None
