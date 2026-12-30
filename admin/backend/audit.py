"""
Append-only, hash-chained WORM audit service, integrity verification,
and anomaly detection for the Super Admin Panel.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
import threading
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional

from sqlalchemy.orm import Session

from admin.backend.config import admin_settings
from admin.backend.models import AdminAuditEvent, _now

logger = logging.getLogger(__name__)

_AUDIT_WRITE_LOCK = threading.Lock()
_GENESIS_HASH = "0" * 64

# Keys scrubbed automatically from before/after JSON to maintain zero-leak guarantees
_SENSITIVE_KEY_SUBSTRINGS = (
    "password",
    "hashed_pw",
    "hashed_key",
    "raw_key",
    "secret",
    "token",
    "mfa_secret",
    "recovery_codes",
    "api_key",
    "query_text",
    "document_text",
    "chunk_text",
    "answer_text",
)


def _redact_payload(obj: Any) -> Any:
    if obj is None:
        return None
    if isinstance(obj, dict):
        out = {}
        for k, v in obj.items():
            kl = str(k).lower()
            if any(s in kl for s in _SENSITIVE_KEY_SUBSTRINGS):
                out[k] = "[REDACTED]"
            else:
                out[k] = _redact_payload(v)
        return out
    if isinstance(obj, list):
        return [_redact_payload(item) for item in obj]
    return obj


def _compute_event_hash(
    *,
    sequence_number: int,
    event_id: str,
    timestamp_iso: str,
    actor_id: Optional[str],
    tenant_id: Optional[str],
    action: str,
    resource_type: str,
    resource_id: Optional[str],
    outcome: str,
    before_json: Optional[str],
    after_json: Optional[str],
    reason: Optional[str],
    prev_hash: str,
) -> str:
    canonical = json.dumps(
        {
            "seq": sequence_number,
            "event_id": event_id,
            "timestamp": timestamp_iso,
            "actor_id": actor_id or "",
            "tenant_id": tenant_id or "",
            "action": action,
            "resource_type": resource_type,
            "resource_id": resource_id or "",
            "outcome": outcome,
            "before": before_json or "",
            "after": after_json or "",
            "reason": reason or "",
            "prev_hash": prev_hash,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _worm_file_path() -> Path:
    d = Path(admin_settings.WORM_AUDIT_DIR)
    d.mkdir(parents=True, exist_ok=True)
    return d / "audit_worm.jsonl"


def _append_worm_record(record: Dict[str, Any]) -> None:
    try:
        path = _worm_file_path()
        line = (json.dumps(record, sort_keys=True, separators=(",", ":")) + "\n").encode("utf-8")
        fd = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o640)
        try:
            os.write(fd, line)
        finally:
            os.close(fd)
    except Exception as exc:
        logger.warning("Could not append WORM audit file: %s", exc)


def record_audit_event(
    db: Session,
    *,
    action: str,
    resource_type: str,
    resource_id: Optional[str] = None,
    actor_type: str = "staff",
    actor_id: Optional[str] = None,
    actor_role: Optional[str] = None,
    tenant_id: Optional[str] = None,
    outcome: str = "success",
    before: Optional[Dict[str, Any]] = None,
    after: Optional[Dict[str, Any]] = None,
    reason: Optional[str] = None,
    ticket_ref: Optional[str] = None,
    ip_address: Optional[str] = None,
    user_agent: Optional[str] = None,
    request_id: Optional[str] = None,
    session_id: Optional[str] = None,
    break_glass_session_id: Optional[str] = None,
) -> AdminAuditEvent:
    """Append an immutable, hash-chained audit record to both SQL and WORM JSONL store."""
    with _AUDIT_WRITE_LOCK:
        last_row = (
            db.query(AdminAuditEvent)
            .order_by(AdminAuditEvent.sequence_number.desc())
            .first()
        )
        next_seq = (last_row.sequence_number + 1) if last_row else 1
        prev_hash = last_row.hash if last_row else _GENESIS_HASH

        event_id = str(uuid.uuid4())
        ts = _now().replace(microsecond=0)
        ts_iso = ts.isoformat()
        before_json = json.dumps(_redact_payload(before), sort_keys=True) if before is not None else None
        after_json = json.dumps(_redact_payload(after), sort_keys=True) if after is not None else None

        ev_hash = _compute_event_hash(
            sequence_number=next_seq,
            event_id=event_id,
            timestamp_iso=ts_iso,
            actor_id=actor_id,
            tenant_id=tenant_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            before_json=before_json,
            after_json=after_json,
            reason=reason,
            prev_hash=prev_hash,
        )

        row = AdminAuditEvent(
            event_id=event_id,
            sequence_number=next_seq,
            timestamp=ts,
            actor_type=actor_type,
            actor_id=actor_id,
            actor_role=actor_role,
            tenant_id=tenant_id,
            action=action,
            resource_type=resource_type,
            resource_id=resource_id,
            outcome=outcome,
            before_json=before_json,
            after_json=after_json,
            reason=reason,
            ticket_ref=ticket_ref,
            ip_address=ip_address,
            user_agent=(user_agent or "")[:255] or None,
            request_id=request_id,
            session_id=session_id,
            break_glass_session_id=break_glass_session_id,
            prev_hash=prev_hash,
            hash=ev_hash,
        )
        db.add(row)
        db.commit()
        db.refresh(row)

        _append_worm_record(
            {
                "event_id": event_id,
                "sequence_number": next_seq,
                "timestamp": ts_iso,
                "actor_type": actor_type,
                "actor_id": actor_id,
                "actor_role": actor_role,
                "tenant_id": tenant_id,
                "action": action,
                "resource_type": resource_type,
                "resource_id": resource_id,
                "outcome": outcome,
                "before": json.loads(before_json) if before_json else None,
                "after": json.loads(after_json) if after_json else None,
                "reason": reason,
                "ticket_ref": ticket_ref,
                "ip_address": ip_address,
                "request_id": request_id,
                "session_id": session_id,
                "break_glass_session_id": break_glass_session_id,
                "prev_hash": prev_hash,
                "hash": ev_hash,
            }
        )
        return row


def verify_audit_chain(db: Session) -> Dict[str, Any]:
    """Verify full SHA-256 hash chain integrity across all audit events."""
    events = (
        db.query(AdminAuditEvent)
        .order_by(AdminAuditEvent.sequence_number.asc())
        .all()
    )
    expected_prev = _GENESIS_HASH
    expected_seq = 1
    broken_seq: Optional[int] = None
    reason: Optional[str] = None

    for ev in events:
        if ev.sequence_number != expected_seq:
            broken_seq = ev.sequence_number
            reason = f"Sequence gap: expected {expected_seq}, got {ev.sequence_number}"
            break
        if ev.prev_hash != expected_prev:
            broken_seq = ev.sequence_number
            reason = f"Broken prev_hash link at sequence {ev.sequence_number}"
            break
        recomputed = _compute_event_hash(
            sequence_number=ev.sequence_number,
            event_id=ev.event_id,
            timestamp_iso=ev.timestamp.replace(microsecond=0).isoformat(),
            actor_id=ev.actor_id,
            tenant_id=ev.tenant_id,
            action=ev.action,
            resource_type=ev.resource_type,
            resource_id=ev.resource_id,
            outcome=ev.outcome,
            before_json=ev.before_json,
            after_json=ev.after_json,
            reason=ev.reason,
            prev_hash=ev.prev_hash,
        )
        if ev.hash != recomputed:
            broken_seq = ev.sequence_number
            reason = f"Hash mismatch at sequence {ev.sequence_number} (tamper detected)"
            break
        expected_prev = ev.hash
        expected_seq += 1

    worm_count = 0
    worm_path = _worm_file_path()
    if worm_path.exists():
        try:
            with open(worm_path, "r", encoding="utf-8") as fh:
                worm_count = sum(1 for _ in fh)
        except Exception:
            pass

    return {
        "valid": broken_seq is None,
        "total_events": len(events),
        "first_sequence": events[0].sequence_number if events else 0,
        "last_sequence": events[-1].sequence_number if events else 0,
        "head_hash": events[-1].hash if events else _GENESIS_HASH,
        "broken_sequence": broken_seq,
        "reason": reason,
        "worm_file_records": worm_count,
        "verified_at": _now().isoformat(),
    }


def detect_audit_anomalies(db: Session) -> List[Dict[str, Any]]:
    """Identify off-hours admin actions, mass deletions, privilege escalations, and export spikes."""
    since = _now() - timedelta(days=7)
    recent = (
        db.query(AdminAuditEvent)
        .filter(AdminAuditEvent.timestamp >= since)
        .order_by(AdminAuditEvent.timestamp.desc())
        .limit(500)
        .all()
    )
    anomalies: List[Dict[str, Any]] = []
    export_counts: Dict[str, int] = {}
    delete_counts: Dict[str, int] = {}

    for ev in recent:
        if ev.actor_type == "staff" and ev.timestamp.hour in {0, 1, 2, 3, 4}:
            if ev.action not in {"staff.login", "staff.logout", "audit.verify"}:
                anomalies.append(
                    {
                        "type": "off_hours_activity",
                        "severity": "medium",
                        "event_id": ev.event_id,
                        "actor_id": ev.actor_id,
                        "action": ev.action,
                        "timestamp": ev.timestamp.isoformat(),
                        "detail": f"Privileged action '{ev.action}' executed at {ev.timestamp.strftime('%H:%M')} UTC.",
                    }
                )
        if ev.action in {"staff.role_update", "staff.grant_owner", "keys.global_emergency_revoke"}:
            anomalies.append(
                {
                    "type": "privilege_or_critical_change",
                    "severity": "high",
                    "event_id": ev.event_id,
                    "actor_id": ev.actor_id,
                    "action": ev.action,
                    "timestamp": ev.timestamp.isoformat(),
                    "detail": f"High-privilege change '{ev.action}' recorded.",
                }
            )
        if "export" in ev.action and ev.actor_id:
            export_counts[ev.actor_id] = export_counts.get(ev.actor_id, 0) + 1
        if ("delete" in ev.action or "purge" in ev.action) and ev.actor_id:
            delete_counts[ev.actor_id] = delete_counts.get(ev.actor_id, 0) + 1

    for actor_id, cnt in export_counts.items():
        if cnt >= 5:
            anomalies.append(
                {
                    "type": "unusual_export_volume",
                    "severity": "high",
                    "actor_id": actor_id,
                    "count": cnt,
                    "detail": f"Staff {actor_id} performed {cnt} exports in the last 7 days.",
                }
            )
    for actor_id, cnt in delete_counts.items():
        if cnt >= 5:
            anomalies.append(
                {
                    "type": "mass_deletions",
                    "severity": "critical",
                    "actor_id": actor_id,
                    "count": cnt,
                    "detail": f"Staff {actor_id} executed {cnt} deletion/purge actions in 7 days.",
                }
            )
    return anomalies[:50]
