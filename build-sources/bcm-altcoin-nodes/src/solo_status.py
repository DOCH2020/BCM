"""Bounded telemetry exchanged between a local SOLO backend and the dashboard."""

from collections import deque
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time


class SoloStatus:
    def __init__(self, payout, port, protocol, assigned_work, history=None):
        self.payout = payout
        self.port = port
        self.protocol = protocol
        self.assigned_work = assigned_work
        self.shares = deque(maxlen=1000)
        self.candidates = deque(maxlen=50)
        self.db = None
        self.next_cleanup = 0
        if history is not None:
            self.db = sqlite3.connect(history, timeout=2)
            self.db.execute("PRAGMA journal_mode=WAL")
            self.db.executescript("""
                CREATE TABLE IF NOT EXISTS shares (
                    id INTEGER PRIMARY KEY, timestamp REAL NOT NULL, worker TEXT NOT NULL,
                    accepted INTEGER NOT NULL, work TEXT NOT NULL, assigned TEXT NOT NULL
                );
                CREATE INDEX IF NOT EXISTS shares_timestamp ON shares(timestamp);
                CREATE TABLE IF NOT EXISTS candidates (
                    id INTEGER PRIMARY KEY, height INTEGER NOT NULL, hash TEXT NOT NULL,
                    timestamp REAL NOT NULL, active INTEGER
                );
                CREATE UNIQUE INDEX IF NOT EXISTS candidate_hash ON candidates(hash) WHERE hash != '—';
            """)

            if port == 3393 and "reason" not in {row[1] for row in self.db.execute("PRAGMA table_info(shares)")}:
                self.db.execute("ALTER TABLE shares ADD COLUMN reason TEXT")

    def share(self, worker, accepted, actual_work=0, *, assigned_work=None, reason=None):
        now = time.time()
        assigned = (self.assigned_work if assigned_work is None else assigned_work) if accepted else 0
        if self.db is None:
            self.shares.append((now, worker, accepted, actual_work, assigned, reason))
        elif reason and self.port == 3393:
            self.db.execute("INSERT INTO shares(timestamp, worker, accepted, work, assigned, reason) VALUES (?, ?, 0, '0', '0', ?)",
                            (now, worker, reason))
        else:
            self.db.execute("INSERT INTO shares(timestamp, worker, accepted, work, assigned) VALUES (?, ?, ?, ?, ?)",
                            (now, worker, accepted, str(actual_work), str(assigned)))

    def candidate(self, height, block_hash, active):
        if self.db is None:
            self.candidates.append((height, block_hash, active))
        else:
            self.db.execute("""
                INSERT INTO candidates(height, hash, timestamp, active) VALUES (?, ?, ?, ?)
                ON CONFLICT(hash) WHERE hash != '—' DO UPDATE SET active=excluded.active
            """, (height, block_hash, time.time(), active))
            self.db.commit()

    def candidates_to_check(self):
        if self.db is None:
            return []
        return self.db.execute(
            "SELECT height, hash, active FROM candidates WHERE timestamp >= ? AND hash != '—' ORDER BY id DESC LIMIT 8",
            (time.time() - 172_800,),
        ).fetchall()

    def recent(self, now):
        if self.db is None:
            rows = [share for share in self.shares if share[0] >= now - 900]
            accepted = sum(row[2] for row in rows)
            return (accepted, len(rows), sum(row[4] for row in rows), max((row[3] for row in rows if row[2]), default=None),
                    [row[:4] for row in reversed(rows[-40:])], list(reversed(self.candidates)))
        if now >= self.next_cleanup:
            self.db.execute("DELETE FROM shares WHERE timestamp < ?", (now - 86_400,))
            self.next_cleanup = now + 3600
        self.db.commit()
        cutoff = now - 900
        accepted, total, expected_work = self.db.execute(
            "SELECT COALESCE(SUM(accepted),0), COUNT(*), TOTAL(CAST(assigned AS REAL)) FROM shares WHERE timestamp >= ?",
            (cutoff,)
        ).fetchone()
        best = self.db.execute(
            "SELECT work FROM shares WHERE timestamp >= ? AND accepted = 1 ORDER BY LENGTH(work) DESC, work DESC LIMIT 1",
            (cutoff,),
        ).fetchone()
        shares = [(at, worker, bool(ok), int(work)) for at, worker, ok, work in self.db.execute(
            "SELECT timestamp, worker, accepted, work FROM shares WHERE timestamp >= ? ORDER BY timestamp DESC LIMIT 40",
            (cutoff,),
        )]
        candidates = [(height, block_hash, None if active is None else bool(active))
                      for height, block_hash, active in self.db.execute(
                          "SELECT height, hash, active FROM candidates ORDER BY id DESC LIMIT 50")]
        return accepted, total, expected_work, int(best[0]) if best else None, shares, candidates

    def write(self, path, *, ready, workers, network_work, sessions=None):
        now = time.time()
        accepted, total, expected_work, best, shares, candidates = self.recent(now)
        state = {
            "updated": now, "ready": ready, "protocol": self.protocol,
            "payout": self.payout, "port": self.port, "workers": sorted(set(workers)),
            "accepted": accepted, "rejected": total - accepted,
            "hashrate": expected_work / 900,
            "best_share": best,
            "network_work": network_work,
            "shares": shares, "candidates": candidates,
        }
        if sessions is not None:
            state["sessions"] = sessions
            state["hashrate"] = sum(row["hashrate"] for row in sessions)
            if self.db is not None:
                state["rejects"] = self.db.execute("""
                    SELECT worker, COALESCE(reason, 'Reason unavailable'), COUNT(*) AS n
                    FROM shares WHERE timestamp >= ? AND accepted = 0
                    GROUP BY worker, reason ORDER BY n DESC, worker LIMIT 40
                """, (now - 900,)).fetchall() if total > accepted else []
        with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent, delete=False) as output:
            temporary = Path(output.name)
            try:
                json.dump(state, output)
                output.close()
                os.replace(temporary, path)
            finally:
                temporary.unlink(missing_ok=True)
