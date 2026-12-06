"""指标核对接口：指标取数、名单快照、差异比对与名单内继续办理。"""
from __future__ import annotations

from typing import Any

from fastapi import APIRouter, HTTPException, Query

from app.schemas import ActionPayload, ActionResult, EntryPayload
from app.services import reconciliation

router = APIRouter(prefix="/api/reconciliation", tags=["指标核对"])


def _require_module(module: str) -> Any:
    from app.services import service_for

    service = service_for(module)
    if service is None:
        raise HTTPException(status_code=404, detail=f"未知业务模块：{module}")
    return service


@router.get("/{module}/metrics")
def reconciliation_metrics(module: str) -> dict[str, Any]:
    """指标核对集合：每个指标带数量、取数时点和可直接关联的实际办件。"""
    _require_module(module)
    return reconciliation.metrics_for_module(module)


@router.post("/{module}/snapshots")
def open_reconciliation_snapshot(module: str, payload: EntryPayload) -> dict[str, Any]:
    """从指标进入核对，冻结当时的指标人数与名单。"""
    _require_module(module)
    values = payload.values
    kind = str(values.get("kind") or "status")
    raw_status = values.get("status")
    status = str(raw_status) if raw_status not in (None, "", "null") else None
    if kind == "status" and not status:
        raise HTTPException(status_code=400, detail="状态指标必须给出状态值")
    try:
        return reconciliation.open_snapshot(module, kind, status)
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error


@router.get("/{module}/snapshots/{snapshot_id}")
def reconciliation_snapshot_detail(module: str, snapshot_id: int) -> dict[str, Any]:
    """重新打开核对状态：名单按当前时点取数，与指标快照逐条比对。"""
    _require_module(module)
    detail = reconciliation.snapshot_detail(module, snapshot_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="核对快照不存在")
    return detail


@router.post("/{module}/snapshots/{snapshot_id}/entries/{entry_id}/continue")
def continue_reconciliation_entry(
    module: str, snapshot_id: int, entry_id: int, payload: ActionPayload,
) -> ActionResult:
    """在核对名单内继续办理；状态已变化的条目只可回查原件。"""
    _require_module(module)
    if payload.action.strip() != "continue":
        raise HTTPException(status_code=400, detail="核对名单仅支持 continue 动作")
    entry, message = reconciliation.continue_entry(module, snapshot_id, entry_id)
    return ActionResult(ok=entry is not None, message=message, entry=entry)


@router.get("/{module}/entries/{entry_id}/archive")
def entry_archive(module: str, entry_id: int) -> dict[str, Any]:
    """回看实际引用/归属的整编卷：卷号、历史签发号和签发更正。"""
    service = _require_module(module)
    row = service.get_entry(entry_id)
    if row is None:
        raise HTTPException(status_code=404, detail=f"{service.ENTITY} {entry_id} 不存在或已归档")
    return reconciliation.item_archive(module, row)


@router.get("/health")
def reconciliation_health() -> dict[str, Any]:
    """核对能力探针。"""
    return {"ok": True, "module": "reconciliation"}

