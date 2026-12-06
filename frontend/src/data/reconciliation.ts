/** 指标核对：指标取数、名单快照、差异比对与回看/继续办理。 */

export type ReconciliationItem = {
  id: number
  status: string
  [field: string]: string | number | boolean | null
}

export type ReconciliationMetric = {
  key: string
  kind: 'status' | 'abnormal' | 'correction'
  status: string | null
  label: string
  count: number
  as_of: string
  items: ReconciliationItem[]
  overlap_ids: number[]
}

export type ReconciliationMetrics = {
  module: string
  entity: string
  as_of: string
  status_counts: Record<string, number>
  abnormal_count: number
  abnormal_ids: number[]
  metrics: ReconciliationMetric[]
}

export type ReconciliationSnapshot = {
  snapshot_id: number
  module: string
  entity: string
  kind: string
  status: string | null
  label: string
  metric_as_of: string
  metric_count: number
  status_counts: Record<string, number>
  abnormal_count: number
  abnormal_ids: number[]
  overlap_ids: number[]
  overlap_count: number
  scope_ids: number[]
}

export type ArchiveVolume = {
  archive_id: number
  卷号: string
  卷名: string
  整编年度: string
  档案状态: string
  历史签发号: string
  签发更正: Record<string, string> | null
  引用依据: string
}

export type ReconciliationEntry = {
  id: number
  fields: Record<string, unknown>
  original_fields: Record<string, unknown>
  original_status: string
  current_status: string | null
  original_abnormal: boolean
  current_abnormal: boolean
  changed: boolean
  status_changed: boolean
  abnormal_changed: boolean
  still_in_scope: boolean
  can_continue: boolean
  continue_action: string | null
  view_only: boolean
  can_view_original: boolean
  reason: string
  archive: ArchiveVolume | null
}

export type ReconciliationDetail = {
  snapshot_id: number
  module: string
  entity: string
  kind: string
  status: string | null
  label: string
  metric_as_of: string
  metric_count: number
  roster_as_of: string
  roster_count: number
  original_ids: number[]
  abnormal_ids_at_snapshot: number[]
  overlap_ids_at_snapshot: number[]
  status_counts_at_snapshot: Record<string, number>
  current_scope_count: number
  current_scope_ids: number[]
  current_abnormal_ids: number[]
  changed_count: number
  actionable_count: number
  view_only_count: number
  joined_ids: number[]
  left_ids: number[]
  items: ReconciliationEntry[]
}
