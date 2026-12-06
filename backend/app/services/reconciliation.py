"""管理链路的指标核对：指标取数快照、实际办件明细和整编卷回查。

指标（数量）与名单（明细）是两次独立取数，各自记录取数时点。指标打开时
把当时的名单冻结成快照，之后重新核对时用当前记录和快照逐条比较，因此
“原名单”和“当前状态”的差异不会被同一次查询抹平。

整编卷的卷号、历史签发号和签发更正信息只作为核对链路的引用信息，不写入
业务模块记录本身；模块原有的统计口径、详情字段和动作规则保持不变。
"""
from __future__ import annotations

from contextlib import closing
from datetime import datetime, timezone
import json
from typing import Any

from app.services import service_for
from app.store import store


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="milliseconds")


def _ensure_table() -> None:
    with closing(store.connect()) as db, db:
        db.execute(
            "CREATE TABLE IF NOT EXISTS reconciliation_snapshots ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, module TEXT NOT NULL, "
            "kind TEXT NOT NULL, status TEXT, created_at TEXT NOT NULL, payload TEXT NOT NULL)"
        )


_ensure_table()


# ---------------------------------------------------------------- 整编卷引用

# 公众服务办件按服务内容/对象/备注里的流域关键词引用对应整编卷。
BASIN_KEYWORDS: list[tuple[str, str]] = [
    ("长江", "长江流域"), ("三峡", "长江流域"), ("宜昌", "长江流域"),
    ("黄河", "黄河流域"), ("花园口", "黄河流域"), ("郑州", "黄河流域"),
    ("珠江", "珠江流域"), ("梧州", "珠江流域"), ("西江", "珠江流域"),
    ("淮河", "淮河流域"), ("王家坝", "淮河流域"), ("阜南", "淮河流域"), ("蒙洼", "淮河流域"),
    ("海河", "海河流域"), ("河北", "海河流域"), ("天津", "海河流域"),
    ("松花江", "松花江流域"), ("哈尔滨", "松花江流域"),
    ("鄱阳湖", "太湖流域"), ("太湖", "太湖流域"), ("江西", "太湖流域"),
    ("塔里木", "内陆河流域"), ("内陆河", "内陆河流域"),
]

# 签发号更正：更正后的签发号随卷归档，历史签发号仍随实际办件进入核对。
# 珠江 id=3（已审查）是签发更正记录，海河 id=5（已刊印）正准备归档。
SIGNING_CORRECTIONS: dict[int, dict[str, Any]] = {
    3: {
        "原签发号": "QF-2025-003",
        "更正签发号": "QF-2025-003-C1",
        "状态": "签发更正",
        "说明": "珠江2025年鉴签发号更正随卷归档",
    },
    5: {
        "原签发号": "QF-2024-005",
        "更正签发号": "QF-2024-005-C1",
        "状态": "准备归档",
        "说明": "海河2024年鉴签发号更正，随卷准备归档",
    },
}

# 各模块“继续办理”使用的原有动作；动作规则本身仍由领域服务执行。
CONTINUATION_ACTIONS: dict[str, dict[str, str]] = {
    "public_service": {"已办结": "收集反馈"},
    "hydrology_archive": {
        "待整编": "开始整编",
        "整编中": "完成整编",
        "已审查": "审查确认",
        "已刊印": "刊印发文",
    },
}


def volume_number(archive: dict[str, Any]) -> str:
    return f"HJ-{archive.get('整编年度', '----')}-{int(archive.get('id', 0)):03d}"


def historical_issue_number(archive: dict[str, Any]) -> str:
    return f"QF-{archive.get('整编年度', '----')}-{int(archive.get('id', 0)):03d}"


def archive_volume(archive: dict[str, Any] | None, basis: str) -> dict[str, Any] | None:
    if archive is None:
        return None
    correction = SIGNING_CORRECTIONS.get(int(archive.get("id", 0)))
    return {
        "archive_id": archive.get("id"),
        "卷号": volume_number(archive),
        "卷名": archive.get("整编项目"),
        "整编年度": archive.get("整编年度"),
        "档案状态": archive.get("status"),
        "历史签发号": historical_issue_number(archive),
        "签发更正": dict(correction) if correction else None,
        "引用依据": basis,
    }


def _archive_by_basin(basin: str) -> dict[str, Any] | None:
    candidates = [
        row for row in store.rows("hydrology_archive")
        if basin in str(row.get("整编项目", ""))
    ]
    if not candidates:
        return None
    return max(candidates, key=lambda row: str(row.get("整编年度", "")))


def linked_archive(row: dict[str, Any]) -> tuple[dict[str, Any] | None, str]:
    """从公众服务办件的既有文本字段推断实际引用的整编卷。"""
    text = " ".join(
        str(row.get(field) or "")
        for field in ("服务内容", "服务对象", "备注说明")
    )
    for keyword, basin in BASIN_KEYWORDS:
        if keyword in text:
            return _archive_by_basin(basin), f"服务内容命中「{keyword}」→ {basin}"
    return None, "未找到可引用的整编卷"


def _volume_for_item(module: str, row: dict[str, Any]) -> dict[str, Any] | None:
    if module == "public_service":
        archive, basis = linked_archive(row)
        return archive_volume(archive, basis)
    if module == "hydrology_archive":
        return archive_volume(row, "整编卷自身")
    return None


def item_archive(module: str, row: dict[str, Any]) -> dict[str, Any]:
    """回看条目实际引用/归属的整编卷；找不到卷时如实返回空引用。"""
    return {
        "module": module,
        "id": row.get("id"),
        "status": row.get("status"),
        "archive": _volume_for_item(module, row),
    }


# ---------------------------------------------------------------- 口径与快照

def status_counts(module: str) -> dict[str, int]:
    """按领域服务声明的状态顺序统计，保持各模块原有统计口径。"""
    service = service_for(module)
    rows = store.rows(module)
    order = service.STATUS_ORDER if service else []
    return {status: sum(1 for row in rows if row.get("status") == status) for status in order}


def abnormal_ids(module: str) -> list[int]:
    return [
        int(row["id"]) for row in store.rows(module) if row.get("abnormal")
    ]


def _scope_ids(module: str, kind: str, status: str | None) -> list[int]:
    rows = store.rows(module)
    if kind == "abnormal":
        selected = [row for row in rows if row.get("abnormal")]
    elif kind == "correction":
        selected = [
            row for row in rows
            if int(row.get("id", 0)) in SIGNING_CORRECTIONS
        ]
    else:
        selected = [row for row in rows if row.get("status") == status]
    return [int(row["id"]) for row in selected]


def _metric_label(module: str, kind: str, status: str | None) -> str:
    if kind == "abnormal":
        return "异常记录"
    if kind == "correction":
        return "签发更正准备归档"
    return status or "全部记录"


def metrics_for_module(module: str) -> dict[str, Any]:
    """返回指标核对集合：每个指标都带数量、取数时点和实际记录链接。"""
    service = service_for(module)
    if service is None:
        raise KeyError(module)
    taken_at = _now()
    rows = store.rows(module)
    row_by_id = {int(row["id"]): row for row in rows}
    abnormal = abnormal_ids(module)
    metrics: list[dict[str, Any]] = []
    counts = status_counts(module)
    for status in service.STATUS_ORDER:
        ids = [row_id for row_id, row in row_by_id.items() if row.get("status") == status]
        metrics.append({
            "key": f"status:{status}",
            "kind": "status",
            "status": status,
            "label": status,
            "count": counts[status],
            "as_of": taken_at,
            "items": [
                {"id": row_id, "status": row_by_id[row_id].get("status"),
                 **{field: row_by_id[row_id].get(field) for field in service.LIST_FIELDS[:2]}}
                for row_id in ids
            ],
            "overlap_ids": sorted(set(ids) & set(abnormal)),
        })
    metrics.append({
        "key": "abnormal",
        "kind": "abnormal",
        "status": None,
        "label": "异常记录",
        "count": len(abnormal),
        "as_of": taken_at,
        "items": [
            {"id": row_id, "status": row_by_id[row_id].get("status"),
             **{field: row_by_id[row_id].get(field) for field in service.LIST_FIELDS[:2]}}
            for row_id in abnormal if row_id in row_by_id
        ],
        "overlap_ids": abnormal,
    })
    if module == "hydrology_archive":
        correction_rows = [
            row for row in rows if int(row.get("id", 0)) in SIGNING_CORRECTIONS
        ]
        metrics.append({
            "key": "correction",
            "kind": "correction",
            "status": None,
            "label": "签发更正准备归档",
            "count": len(correction_rows),
            "as_of": taken_at,
            "items": [
                {
                    "id": row["id"],
                    "status": row.get("status"),
                    "整编项目": row.get("整编项目"),
                    "卷号": volume_number(row),
                    "历史签发号": historical_issue_number(row),
                    "签发更正": SIGNING_CORRECTIONS[int(row["id"])],
                }
                for row in correction_rows
            ],
            "overlap_ids": sorted(
                {int(row["id"]) for row in correction_rows} & set(abnormal)
            ),
        })
    return {
        "module": module,
        "entity": service.ENTITY,
        "as_of": taken_at,
        "status_counts": counts,
        "abnormal_count": len(abnormal),
        "abnormal_ids": abnormal,
        "metrics": metrics,
    }


def open_snapshot(module: str, kind: str, status: str | None) -> dict[str, Any]:
    """从指标进入核对：冻结当时的指标人数和名单，并记下取数时点。"""
    service = service_for(module)
    if service is None:
        raise KeyError(module)
    if kind not in {"status", "abnormal", "correction"}:
        raise ValueError("不支持的指标范围")
    taken_at = _now()
    rows = store.rows(module)
    row_by_id = {int(row["id"]): row for row in rows}
    scope_ids = _scope_ids(module, kind, status)
    abnormal = abnormal_ids(module)
    payload = {
        "module": module,
        "entity": service.ENTITY,
        "kind": kind,
        "status": status,
        "label": _metric_label(module, kind, status),
        "created_at": taken_at,
        "scope_ids": scope_ids,
        "abnormal_ids": abnormal,
        "overlap_ids": sorted(set(scope_ids) & set(abnormal)),
        "status_counts": status_counts(module),
        "original_rows": {str(row_id): row_by_id[row_id] for row_id in scope_ids},
    }
    with closing(store.connect()) as db, db:
        cursor = db.execute(
            "INSERT INTO reconciliation_snapshots (module, kind, status, created_at, payload) "
            "VALUES (?,?,?,?,?)",
            (module, kind, status, taken_at, json.dumps(payload, ensure_ascii=False)),
        )
        snapshot_id = int(cursor.lastrowid)
    return {
        "snapshot_id": snapshot_id,
        "module": module,
        "entity": service.ENTITY,
        "kind": kind,
        "status": status,
        "label": payload["label"],
        "metric_as_of": taken_at,
        "metric_count": len(scope_ids),
        "status_counts": payload["status_counts"],
        "abnormal_count": len(abnormal),
        "abnormal_ids": abnormal,
        "overlap_ids": payload["overlap_ids"],
        "overlap_count": len(payload["overlap_ids"]),
        "scope_ids": scope_ids,
    }


def _load_snapshot(snapshot_id: int) -> dict[str, Any] | None:
    with closing(store.connect()) as db:
        row = db.execute(
            "SELECT payload FROM reconciliation_snapshots WHERE id=?", (snapshot_id,)
        ).fetchone()
    return json.loads(row[0]) if row else None


def _current_scope_ids(module: str, kind: str, status: str | None) -> list[int]:
    return _scope_ids(module, kind, status)


def snapshot_detail(module: str, snapshot_id: int) -> dict[str, Any] | None:
    """重新打开核对状态：名单用当前时点重新取，再与指标快照逐条比对。"""
    payload = _load_snapshot(snapshot_id)
    if payload is None or payload["module"] != module:
        return None
    service = service_for(module)
    rows_now = {int(row["id"]): row for row in store.rows(module)}
    roster_as_of = _now()
    current_scope_ids = _current_scope_ids(module, payload["kind"], payload["status"])
    current_abnormal = abnormal_ids(module)
    original_ids = [int(row_id) for row_id in payload["scope_ids"]]
    original_rows = payload["original_rows"]

    items: list[dict[str, Any]] = []
    changed_count = 0
    actionable_count = 0
    for entry_id in original_ids:
        original: dict[str, Any] = original_rows[str(entry_id)]
        current = rows_now.get(entry_id)
        original_status = original.get("status")
        current_status = current.get("status") if current else None
        absent = current is None
        status_changed = absent or current_status != original_status
        abnormal_changed = (
            absent
            or bool(current.get("abnormal")) != bool(original.get("abnormal"))
        )
        changed = status_changed or abnormal_changed
        if changed:
            changed_count += 1

        action = CONTINUATION_ACTIONS.get(module, {}).get(current_status or "")
        continue_target = service.ACTION_RULES.get(action) if action else None
        still_in_scope = entry_id in current_scope_ids
        can_continue = bool(action) and still_in_scope and not status_changed
        if status_changed:
            reason = (
                f"原状态「{original_status}」已变为「{current_status}」，"
                f"不可继续办理，仅可回查原件"
            )
        elif changed:
            reason = f"异常归属已由「{original.get('abnormal')}」变为「{current.get('abnormal')}」，仍可继续办理"
        else:
            reason = f"仍在原指标范围（{current_status}），可继续办理"
        if can_continue:
            actionable_count += 1

        items.append({
            "id": entry_id,
            "fields": {key: value for key, value in (current or original).items()
                       if key not in {"pending"}},
            "original_fields": {key: value for key, value in original.items()
                                if key not in {"pending"}},
            "original_status": original_status,
            "current_status": current_status,
            "original_abnormal": bool(original.get("abnormal")),
            "current_abnormal": bool(current.get("abnormal")) if current else False,
            "changed": changed,
            "status_changed": status_changed,
            "abnormal_changed": abnormal_changed,
            "still_in_scope": still_in_scope,
            "can_continue": can_continue,
            "continue_action": action if can_continue else None,
            "continue_target": continue_target,
            "view_only": not can_continue,
            "can_view_original": True,
            "reason": reason,
            "archive": _volume_for_item(module, current or original),
        })

    current_scope_minus_original = sorted(set(current_scope_ids) - set(original_ids))
    original_minus_current = sorted(set(original_ids) - set(current_scope_ids))
    view_only_count = len(items) - actionable_count
    return {
        "snapshot_id": snapshot_id,
        "module": module,
        "entity": service.ENTITY,
        "kind": payload["kind"],
        "status": payload["status"],
        "label": payload["label"],
        "metric_as_of": payload["created_at"],
        "metric_count": len(original_ids),
        "roster_as_of": roster_as_of,
        "roster_count": len(items),
        "original_ids": original_ids,
        "abnormal_ids_at_snapshot": payload["abnormal_ids"],
        "overlap_ids_at_snapshot": payload["overlap_ids"],
        "status_counts_at_snapshot": payload["status_counts"],
        "current_scope_count": len(current_scope_ids),
        "current_scope_ids": current_scope_ids,
        "current_abnormal_ids": current_abnormal,
        "changed_count": changed_count,
        "actionable_count": actionable_count,
        "view_only_count": view_only_count,
        "joined_ids": current_scope_minus_original,
        "left_ids": original_minus_current,
        "items": items,
    }


def continue_entry(
    module: str, snapshot_id: int, entry_id: int
) -> tuple[dict[str, Any] | None, str]:
    """在核对名单内继续办理：只允许仍在原指标范围且未换状态的条目。"""
    payload = _load_snapshot(snapshot_id)
    if payload is None or payload["module"] != module:
        return None, "核对快照不存在"
    if int(entry_id) not in [int(row_id) for row_id in payload["scope_ids"]]:
        return None, "该记录不在此次核对名单内"
    service = service_for(module)
    if service is None:
        return None, f"未知业务模块：{module}"
    row = store.find(module, int(entry_id))
    if row is None:
        return None, f"{service.ENTITY} {entry_id} 不存在或已归档"
    if payload["kind"] == "status" and row.get("status") != payload["status"]:
        return None, (
            f"该记录已由「{payload['status']}」变为「{row.get('status')}」，"
            f"不可继续办理，仅可回查原件"
        )
    action = CONTINUATION_ACTIONS.get(module, {}).get(str(row.get("status")))
    if not action:
        return None, f"当前状态「{row.get('status')}」没有可继续办理的动作"
    return service.run_action(int(entry_id), action)
