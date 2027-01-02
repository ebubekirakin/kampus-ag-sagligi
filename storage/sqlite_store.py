"""SQLite veritabanı deposu uygulaması.

Tüm doğrudan SQL işlemleri bu modülde toplanmıştır.
Yazma işlemlerinde WAL modu ve busy_timeout etkindir;
okuma işlemlerinde SQLite bağlantıları salt okunur (mode=ro) açılır.
"""

from contextlib import contextmanager
import math
from pathlib import Path
import sqlite3
from typing import Any, Generator, Literal
import pandas as pd

_NUMERIC_COLUMNS = ("rssi_dbm", "rtt_ms", "loss_pct", "down_mbps", "up_mbps", "campus_confidence")


CREATE_TABLE_SQL = """
CREATE TABLE IF NOT EXISTS measurements (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    device_hash TEXT NOT NULL,
    source TEXT NOT NULL DEFAULT 'desktop',
    ssid TEXT,
    bssid TEXT,
    rssi_dbm REAL,
    rtt_ms REAL,
    loss_pct REAL,
    down_mbps REAL,
    up_mbps REAL,
    building TEXT,
    floor TEXT,
    zone TEXT NOT NULL,
    campus_confidence REAL NOT NULL DEFAULT 1.0,
    is_verified INTEGER NOT NULL DEFAULT 1,
    is_simulated INTEGER NOT NULL DEFAULT 0 CHECK (is_simulated IN (0, 1)),
    timestamp TEXT NOT NULL,
    verification_method TEXT NOT NULL DEFAULT 'server' CHECK (verification_method IN ('server', 'manual')),
    verification_note TEXT
);
"""

CREATE_ISSUE_STATUS_SQL = """
CREATE TABLE IF NOT EXISTS issue_status (
    issue_id TEXT PRIMARY KEY,
    status TEXT NOT NULL CHECK (status IN ('acik', 'inceleniyor', 'cozuldu')),
    note TEXT,
    updated_at TEXT NOT NULL
);
"""

VALID_ISSUE_STATUSES = ("acik", "inceleniyor", "cozuldu")

MEASUREMENT_COLUMNS = (
    "id", "device_hash", "source", "ssid", "bssid", "rssi_dbm", "rtt_ms",
    "loss_pct", "down_mbps", "up_mbps", "building", "floor", "zone",
    "campus_confidence", "is_verified", "is_simulated", "timestamp",
    "verification_method", "verification_note",
)

INSERT_COLUMNS = (
    "device_hash", "source", "ssid", "bssid", "rssi_dbm",
    "rtt_ms", "loss_pct", "down_mbps", "up_mbps",
    "building", "floor", "zone", "campus_confidence",
    "is_verified", "is_simulated", "timestamp", "verification_method",
    "verification_note",
)

NULLABLE_METRICS = ("rtt_ms", "loss_pct", "down_mbps", "up_mbps")


class SQLiteMeasurementStore:
    """SQLite tabanlı ölçüm deposu."""

    def __init__(self, db_path: str | Path, busy_timeout_ms: int = 5000, wal_mode: bool = True):
        self.db_path = Path(db_path).resolve()
        if not isinstance(busy_timeout_ms, int) or busy_timeout_ms < 0:
            raise ValueError("busy_timeout_ms sıfır veya pozitif bir tam sayı olmalı.")
        self.busy_timeout_ms = busy_timeout_ms
        self.wal_mode = wal_mode

    def _ensure_dir(self) -> None:
        self.db_path.parent.mkdir(parents=True, exist_ok=True)

    @contextmanager
    def _write_connection(self) -> Generator[sqlite3.Connection, None, None]:
        self._ensure_dir()
        conn = sqlite3.connect(self.db_path, timeout=self.busy_timeout_ms / 1000.0)
        conn.row_factory = sqlite3.Row
        try:
            conn.execute(f"PRAGMA busy_timeout = {self.busy_timeout_ms};")
            expected_timeout = conn.execute("PRAGMA busy_timeout;").fetchone()[0]
            if expected_timeout != self.busy_timeout_ms:
                raise RuntimeError("SQLite busy_timeout ayarı etkinleştirilemedi.")

            # İstenen günlük modunu ayarla ve SQLite yanıtından doğrula.
            journal_mode = "WAL" if self.wal_mode else "DELETE"
            actual_mode = conn.execute(f"PRAGMA journal_mode = {journal_mode};").fetchone()[0]
            if actual_mode.casefold() != journal_mode.casefold():
                raise RuntimeError(
                    f"SQLite journal_mode {journal_mode} olarak ayarlanamadı; etkin mod: {actual_mode}."
                )
            yield conn
            conn.commit()
        except Exception:
            conn.rollback()
            raise
        finally:
            conn.close()

    def _get_ro_connection(self) -> sqlite3.Connection:
        if not self.db_path.exists():
            raise FileNotFoundError(f"Veritabanı dosyası bulunamadı: {self.db_path}")
        uri = f"{self.db_path.as_uri()}?mode=ro"
        try:
            conn = sqlite3.connect(uri, uri=True, timeout=self.busy_timeout_ms / 1000.0)
            conn.row_factory = sqlite3.Row
            return conn
        except sqlite3.Error as error:
            raise RuntimeError(f"Veritabanı salt okunur açılamadı: {self.db_path}") from error

    def init_schema(self) -> None:
        """Tabloyu oluşturur, WAL modunu doğrular ve eski şemaları geçirir."""
        with self._write_connection() as conn:
            conn.execute(CREATE_TABLE_SQL)
            conn.execute(CREATE_ISSUE_STATUS_SQL)
            # Simüle kolon geçişi
            columns = {row["name"] for row in conn.execute("PRAGMA table_info(measurements)")}
            if "is_simulated" not in columns:
                conn.execute(
                    "ALTER TABLE measurements ADD COLUMN is_simulated INTEGER NOT NULL "
                    "DEFAULT 0 CHECK (is_simulated IN (0, 1));"
                )
            if "verification_method" not in columns:
                conn.execute("ALTER TABLE measurements ADD COLUMN verification_method TEXT NOT NULL DEFAULT 'server' CHECK (verification_method IN ('server', 'manual'));")
            if "verification_note" not in columns:
                conn.execute("ALTER TABLE measurements ADD COLUMN verification_note TEXT;")
            # Nullable metrik geçişi
            table_info = {
                row["name"]: row for row in conn.execute("PRAGMA table_info(measurements)")
            }
            if any(table_info[field]["notnull"] for field in NULLABLE_METRICS if field in table_info):
                conn.execute("ALTER TABLE measurements RENAME TO measurements_legacy;")
                conn.execute(CREATE_TABLE_SQL)
                old_cols = {
                    row["name"] for row in conn.execute("PRAGMA table_info(measurements_legacy)")
                }
                defaults = {
                    "source": "'desktop'",
                    "campus_confidence": "1.0",
                    "is_verified": "1",
                    "is_simulated": "0",
                    "verification_method": "'server'",
                    "verification_note": "NULL",
                }
                source_cols = [
                    c if c in old_cols else defaults.get(c, "NULL")
                    for c in MEASUREMENT_COLUMNS
                ]
                cols_sql = ", ".join(MEASUREMENT_COLUMNS)
                src_sql = ", ".join(source_cols)
                conn.execute(
                    f"INSERT INTO measurements ({cols_sql}) SELECT {src_sql} FROM measurements_legacy;"
                )
                conn.execute("DROP TABLE measurements_legacy;")

    def insert_measurement(self, record: dict[str, Any]) -> int:
        """Yeni bir ölçüm kaydeder ve üretilen kayıt kimliğini döner."""
        if record.get("verification_method", "server") not in ("server", "manual"):
            raise ValueError("verification_method yalnızca 'server' veya 'manual' olabilir.")
        # Savunma katmanı: sonlu olmayan sayısal değerlerin (NaN, Inf) DB'ye yazılmasını engelle
        for num_col in _NUMERIC_COLUMNS:
            val = record.get(num_col)
            if isinstance(val, (int, float)) and not math.isfinite(float(val)):
                raise ValueError(f"'{num_col}' alanı sonlu bir sayı olmalıdır (NaN/Inf kabul edilmez).")

        sql = f"""
        INSERT INTO measurements (
            {', '.join(INSERT_COLUMNS)}
        ) VALUES ({', '.join(['?'] * len(INSERT_COLUMNS))});
        """
        defaults = {
            "source": "desktop",
            "campus_confidence": 1.0,
            "is_verified": 1,
            "is_simulated": 0,
            "verification_method": "server",
        }
        values = []
        for col in INSERT_COLUMNS:
            value = record.get(col)
            # Yalnızca eksik veya None olan alanlarda varsayılanı kullan.
            if value is None:
                value = defaults.get(col)
            values.append(value)
        with self._write_connection() as conn:
            cursor = conn.cursor()
            cursor.execute(sql, values)
            record_id = cursor.lastrowid
            if record_id is None:
                raise RuntimeError("Kayıt eklendi fakat son satır kimliği alınamadı.")
            return record_id


    def fetch_measurements(
        self,
        *,
        is_simulated: int | None = None,
        zone: str | None = None,
        limit: int = 100,
        offset: int = 0,
    ) -> list[dict[str, Any]]:
        """API sorgusu için ölçümleri listeler (salt okunur)."""
        query = "SELECT * FROM measurements WHERE 1=1"
        params: list[Any] = []

        if is_simulated is not None:
            query += " AND is_simulated = ?"
            params.append(is_simulated)

        if zone is not None:
            query += " AND zone = ?"
            params.append(zone)

        query += " ORDER BY id DESC LIMIT ? OFFSET ?;"
        params.extend([limit, offset])

        conn = self._get_ro_connection()
        try:
            rows = conn.execute(query, params).fetchall()
            safe_rows = []
            for row in rows:
                item = dict(row)
                # DB'de bozuk (NaN/Inf) float varsa JSON serileştirmesinin 500 vermesini önle
                for col in _NUMERIC_COLUMNS:
                    val = item.get(col)
                    if isinstance(val, float) and not math.isfinite(val):
                        item[col] = None
                safe_rows.append(item)
            return safe_rows
        finally:
            conn.close()

    def load_dataframe(
        self,
        data_kind: Literal["simulated", "real", "all"] = "simulated",
        verified_only: bool = True,
    ) -> pd.DataFrame:
        """Analiz için verileri salt okunur SQLite bağlantısıyla DataFrame olarak yükler."""
        query = "SELECT * FROM measurements WHERE 1=1"
        params: list[Any] = []

        if data_kind == "simulated":
            query += " AND is_simulated = 1"
        elif data_kind == "real":
            query += " AND is_simulated = 0"
        elif data_kind != "all":
            raise ValueError(f"Geçersiz data_kind: {data_kind}. 'simulated', 'real' veya 'all' olmalı.")

        if verified_only:
            query += " AND is_verified = 1"

        query += " ORDER BY id ASC;"

        conn = self._get_ro_connection()
        try:
            return pd.read_sql_query(query, conn, params=params)
        finally:
            conn.close()

    def count_summary(self, data_kind: Literal["simulated", "real", "all"] = "all") -> dict[str, int]:
        """Kayıt sayıları özetini döner."""
        conditions = {
            "simulated": "WHERE is_simulated = 1",
            "real": "WHERE is_simulated = 0",
            "all": "",
        }
        if data_kind not in conditions:
            raise ValueError(f"Geçersiz data_kind: {data_kind}. 'simulated', 'real' veya 'all' olmalı.")

        sql = f"""
        SELECT
            COUNT(*),
            COALESCE(SUM(is_verified), 0),
            COALESCE(SUM(is_simulated), 0),
            COALESCE(SUM(CASE WHEN is_simulated = 0 AND verification_method = 'server' THEN 1 ELSE 0 END), 0),
            COALESCE(SUM(CASE WHEN is_simulated = 0 AND verification_method = 'manual' THEN 1 ELSE 0 END), 0)
        FROM measurements
        {conditions[data_kind]};
        """

        conn = self._get_ro_connection()
        try:
            row = conn.execute(sql).fetchone()
            total = int(row[0]) if row else 0
            verified = int(row[1]) if row else 0
            simulated = int(row[2]) if row else 0
            server_verified = int(row[3]) if row else 0
            manual_verified = int(row[4]) if row else 0
            return {
                "total": total,
                "verified": verified,
                "unverified": total - verified,
                "simulated": simulated,
                "real": total - simulated,
                "server_verified": server_verified,
                "manual_verified": manual_verified,
            }
        finally:
            conn.close()

    def backup_to(self, destination: str | Path) -> Path:
        """Yedek alırken kaynak veritabanını salt okunur açar."""
        target = Path(destination).resolve()
        target.parent.mkdir(parents=True, exist_ok=True)
        source = self._get_ro_connection()
        try:
            with sqlite3.connect(target) as backup:
                source.backup(backup)
        finally:
            source.close()
        return target

    def manual_verify_measurements(
        self, *, reason: str, note: str, zone: str | None = None,
        since: str | None = None, until: str | None = None,
    ) -> int:
        """Yalnızca seçili doğrulanmamış gerçek kayıtları elle doğrular."""
        clauses = ["is_simulated = 0", "is_verified = 0"]
        params: list[Any] = []
        if zone is not None:
            clauses.append("zone = ?")
            params.append(zone)
        if since is not None:
            clauses.append("timestamp >= ?")
            params.append(since)
        if until is not None:
            clauses.append("timestamp <= ?")
            params.append(until)
        with self._write_connection() as conn:
            cursor = conn.execute(
                "UPDATE measurements SET is_verified = 1, "
                "verification_method = 'manual', verification_note = ? WHERE "
                + " AND ".join(clauses),
                [note, *params],
            )
            return cursor.rowcount

    def update_manual_session(self, note: str) -> int:
        """İzinli 8c geçişi: ağ adı boş olan tüm gerçek oturum kayıtlarını işaretler."""
        with self._write_connection() as conn:
            cursor = conn.execute(
                "UPDATE measurements SET verification_method = 'manual', verification_note = ?, "
                "campus_confidence = 0.0, is_verified = 1 "
                "WHERE is_simulated = 0 AND (ssid IS NULL OR ssid = '')",
                (note,),
            )
            return cursor.rowcount

    def get_issue_statuses(self) -> dict[str, dict[str, Any]]:
        """Kayıtlı sorun durumlarını salt okunur bağlantıyla döner."""
        if not self.db_path.exists():
            return {}
        conn = self._get_ro_connection()
        try:
            has_table = conn.execute(
                "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'issue_status';"
            ).fetchone()
            if not has_table:
                return {}
            rows = conn.execute(
                "SELECT issue_id, status, note, updated_at FROM issue_status;"
            ).fetchall()
            return {
                str(row["issue_id"]): {
                    "issue_id": str(row["issue_id"]),
                    "status": str(row["status"]),
                    "note": row["note"],
                    "updated_at": str(row["updated_at"]),
                }
                for row in rows
            }
        finally:
            conn.close()

    def set_issue_status(
        self,
        issue_id: str,
        status: Literal["acik", "inceleniyor", "cozuldu"],
        note: str | None,
        updated_at: str,
    ) -> dict[str, Any]:
        """Sorun durumunu ve notunu kalıcı olarak kaydeder veya günceller."""
        if status not in VALID_ISSUE_STATUSES:
            raise ValueError("Geçersiz sorun durumu; 'acik', 'inceleniyor' veya 'cozuldu' olmalıdır.")
        if note is not None and len(note) > 300:
            raise ValueError("Sorun notu en fazla 300 karakter olabilir.")
        with self._write_connection() as conn:
            conn.execute(CREATE_ISSUE_STATUS_SQL)
            conn.execute(
                """
                INSERT INTO issue_status (issue_id, status, note, updated_at)
                VALUES (?, ?, ?, ?)
                ON CONFLICT(issue_id) DO UPDATE SET
                    status = excluded.status,
                    note = excluded.note,
                    updated_at = excluded.updated_at;
                """,
                (issue_id, status, note, updated_at),
            )
        return {
            "issue_id": issue_id,
            "status": status,
            "note": note,
            "updated_at": updated_at,
        }
