import { request } from './client'
import type {
  ReconciliationDetail,
  ReconciliationMetrics,
  ReconciliationSnapshot,
} from '@/data/reconciliation'

export async function loadReconciliationMetrics(
  moduleKey: string,
): Promise<ReconciliationMetrics> {
  const response = await request(`/api/reconciliation/${moduleKey}/metrics`)
  if (!response.ok) throw new Error('核对指标读取失败')
  return await response.json()
}

export async function openReconciliationSnapshot(
  moduleKey: string,
  kind: string,
  status: string | null,
): Promise<ReconciliationSnapshot> {
  const response = await request(`/api/reconciliation/${moduleKey}/snapshots`, {
    method: 'POST',
    body: JSON.stringify({ values: { kind, status } }),
  })
  if (!response.ok) throw new Error('核对名单打开失败')
  return await response.json()
}

export async function loadReconciliationSnapshot(
  moduleKey: string,
  snapshotId: number,
): Promise<ReconciliationDetail> {
  const response = await request(
    `/api/reconciliation/${moduleKey}/snapshots/${snapshotId}`,
  )
  if (!response.ok) throw new Error('核对状态读取失败')
  return await response.json()
}

export async function continueReconciliationEntry(
  moduleKey: string,
  snapshotId: number,
  entryId: number,
): Promise<{ ok: boolean; message: string }> {
  const response = await request(
    `/api/reconciliation/${moduleKey}/snapshots/${snapshotId}/entries/${entryId}/continue`,
    { method: 'POST', body: JSON.stringify({ action: 'continue' }) },
  )
  if (!response.ok) throw new Error('继续办理失败')
  return await response.json()
}
