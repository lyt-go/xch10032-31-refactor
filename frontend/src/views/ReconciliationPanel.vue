<template>
  <section class="recon" data-testid="reconciliation-entry">
    <header class="recon-head">
      <div>
        <h3>指标核对</h3>
        <p class="page-desc">
          指标数量与名单明细分别取数，进入核对时冻结当时的名单；重新打开会按当前数据比对。
        </p>
      </div>
      <span class="recon-time" data-testid="metrics-as-of">
        指标取数时点 {{ metrics?.as_of || '读取中…' }}
      </span>
    </header>

    <p v-if="errorMessage" class="error-text" role="alert">{{ errorMessage }}</p>

    <div class="recon-metrics" data-testid="reconciliation-metrics">
      <button
        v-for="metric in metricItems"
        :key="metric.key"
        class="recon-metric"
        :class="{ active: activeMetricKey === metric.key }"
        type="button"
        :data-testid="`open-metric-${metric.key}`"
        @click="openMetric(metric)"
      >
        <span class="recon-metric-label">{{ metric.label }}</span>
        <strong class="recon-metric-value">{{ metric.count }}</strong>
        <span v-if="metric.overlap_ids.length" class="recon-overlap" :title="`同时属于异常记录：${metric.overlap_ids.join('、')}`">
          异常重叠 {{ metric.overlap_ids.length }}
        </span>
      </button>
    </div>

    <div v-if="detail" class="recon-panel" data-testid="reconciliation-panel">
      <header class="recon-panel-head">
        <div>
          <h4>{{ detail.label }} · 核对名单</h4>
          <p class="recon-line">
            <span data-testid="metric-as-of">指标取数时点 {{ formatTime(detail.metric_as_of) }}（{{ detail.metric_count }} 条）</span>
            <span data-testid="roster-as-of">名单取数时点 {{ formatTime(detail.roster_as_of) }}（{{ detail.roster_count }} 条）</span>
          </p>
        </div>
        <button class="btn" data-testid="reopen-reconciliation" type="button" @click="reopen">
          重新打开核对状态
        </button>
      </header>

      <div class="recon-summary" data-testid="reconciliation-summary">
        <span data-testid="changed-count">已变化 {{ detail.changed_count }}</span>
        <span data-testid="actionable-count">仍可继续办理 {{ detail.actionable_count }}</span>
        <span data-testid="view-only-count">仅可回查 {{ detail.view_only_count }}</span>
        <span v-if="detail.left_ids.length">已离开原名单：{{ detail.left_ids.join('、') }}</span>
        <span v-if="detail.joined_ids.length">新进入名单：{{ detail.joined_ids.join('、') }}</span>
      </div>

      <div class="table-scroll"><table class="data-table compact">
        <thead>
          <tr>
            <th>#</th>
            <th>原名单状态</th>
            <th>当前状态</th>
            <th>变化</th>
            <th>核对结论</th>
            <th>卷号 / 历史签发号</th>
            <th>操作</th>
          </tr>
        </thead>
        <tbody>
          <tr
            v-for="item in detail.items"
            :key="item.id"
            :data-testid="`recon-entry-${item.id}`"
            :data-changed="item.changed"
          >
            <td>{{ item.id }}</td>
            <td>{{ item.original_status }}<span v-if="item.original_abnormal" class="mini-badge danger">异常</span></td>
            <td>{{ item.current_status ?? '已不存在' }}<span v-if="item.current_abnormal" class="mini-badge danger">异常</span></td>
            <td>
              <span :class="['mini-badge', item.changed ? 'warn' : 'ok']">
                {{ item.changed ? '已变化' : '未变化' }}
              </span>
            </td>
            <td>
              <span :class="['mini-badge', item.can_continue ? 'ok' : 'danger']">
                {{ item.can_continue ? '可继续办理' : '仅可回查' }}
              </span>
              <div class="recon-reason">{{ item.reason }}</div>
            </td>
            <td>
              <template v-if="item.archive">
                <span data-testid="entry-volume">{{ item.archive['卷号'] }}</span>
                <div class="recon-reason">
                  历史签发号 {{ item.archive['历史签发号'] }}
                  <span v-if="item.archive['签发更正']" class="mini-badge warn">
                    更正 {{ item.archive['签发更正']['更正签发号'] }}
                  </span>
                </div>
              </template>
              <span v-else class="text-muted">未关联整编卷</span>
            </td>
            <td class="row-actions">
              <button
                v-if="item.can_continue"
                class="link"
                data-testid="continue-entry"
                type="button"
                :disabled="busyEntry === item.id"
                @click="continueEntry(item)"
              >
                {{ item.continue_action }}（继续办理）
              </button>
              <button
                v-else
                class="link"
                data-testid="view-original"
                type="button"
                @click="viewOriginal(item)"
              >
                回看原件
              </button>
            </td>
          </tr>
          <tr v-if="!detail.items.length">
            <td colspan="7" class="empty-state">本次核对名单为空</td>
          </tr>
        </tbody>
      </table></div>

      <div v-if="originalView" class="recon-original" data-testid="original-view">
        <h5>原件回看 · 记录 {{ originalView.id }}</h5>
        <dl class="recon-fields">
          <template v-for="(value, field) in originalView.fields" :key="field">
            <dt>{{ field }}</dt>
            <dd>{{ value ?? '—' }}</dd>
          </template>
        </dl>
        <p v-if="originalView.archive" class="recon-reason">
          引用整编卷 {{ originalView.archive['卷号'] }}（{{ originalView.archive['引用依据'] }}）；
          历史签发号 {{ originalView.archive['历史签发号'] }}。
        </p>
      </div>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import { loadReconciliationMetrics, loadReconciliationSnapshot, openReconciliationSnapshot, continueReconciliationEntry } from '@/api/reconciliation'
import type {
  ReconciliationDetail,
  ReconciliationEntry,
  ReconciliationMetric,
  ReconciliationMetrics,
} from '@/data/reconciliation'

const props = defineProps<{ moduleKey: string }>()

const metrics = ref<ReconciliationMetrics | null>(null)
const detail = ref<ReconciliationDetail | null>(null)
const activeMetricKey = ref('')
const errorMessage = ref('')
const busyEntry = ref<number | null>(null)
const originalView = ref<ReconciliationEntry | null>(null)

const metricItems = computed<ReconciliationMetric[]>(() => metrics.value?.metrics ?? [])

function formatTime(value: string): string {
  const date = new Date(value)
  if (Number.isNaN(date.getTime())) return value
  return date.toLocaleString('zh-CN', { hour12: false })
}

async function reloadMetrics() {
  errorMessage.value = ''
  try {
    metrics.value = await loadReconciliationMetrics(props.moduleKey)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '核对指标读取失败'
  }
}

async function openMetric(metric: ReconciliationMetric) {
  errorMessage.value = ''
  activeMetricKey.value = metric.key
  originalView.value = null
  try {
    const snapshot = await openReconciliationSnapshot(
      props.moduleKey,
      metric.kind,
      metric.status,
    )
    detail.value = await loadReconciliationSnapshot(props.moduleKey, snapshot.snapshot_id)
    await reloadMetrics()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '核对名单打开失败'
  }
}

async function reopen() {
  const snapshotId = detail.value?.snapshot_id
  if (!snapshotId) return
  errorMessage.value = ''
  try {
    detail.value = await loadReconciliationSnapshot(props.moduleKey, snapshotId)
    await reloadMetrics()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '核对状态读取失败'
  }
}

async function continueEntry(item: ReconciliationEntry) {
  const snapshotId = detail.value?.snapshot_id
  if (!snapshotId) return
  busyEntry.value = item.id
  errorMessage.value = ''
  try {
    const result = await continueReconciliationEntry(
      props.moduleKey,
      snapshotId,
      item.id,
    )
    if (!result.ok) throw new Error(result.message)
    detail.value = await loadReconciliationSnapshot(props.moduleKey, snapshotId)
    await reloadMetrics()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '继续办理失败'
  } finally {
    busyEntry.value = null
  }
}

function viewOriginal(item: ReconciliationEntry) {
  originalView.value = item
}

onMounted(reloadMetrics)
</script>

<style scoped>
.recon {
  margin-top: 26px;
  border-top: 1px solid var(--border);
  padding-top: 18px;
}
.recon-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
}
.recon-head h3 { margin: 0 0 4px; font-size: 18px; }
.recon-time { font-size: 12px; color: var(--muted); white-space: nowrap; }
.recon-metrics {
  display: grid;
  grid-template-columns: repeat(auto-fit, minmax(140px, 1fr));
  gap: 10px;
  margin: 14px 0;
}
.recon-metric {
  text-align: left;
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 10px 12px;
  cursor: pointer;
  display: flex;
  flex-direction: column;
  gap: 2px;
}
.recon-metric.active { border-color: var(--brand); box-shadow: 0 0 0 2px rgb(23 88 73 / 18%); }
.recon-metric-label { font-size: 12px; color: var(--muted); }
.recon-metric-value { font-size: 22px; }
.recon-overlap { font-size: 11px; color: #b06000; }
.recon-panel {
  background: #fff;
  border: 1px solid var(--border);
  border-radius: 10px;
  padding: 14px;
}
.recon-panel-head {
  display: flex;
  justify-content: space-between;
  align-items: flex-start;
  gap: 12px;
  flex-wrap: wrap;
  margin-bottom: 10px;
}
.recon-panel-head h4 { margin: 0 0 4px; font-size: 15px; }
.recon-line { display: flex; flex-wrap: wrap; gap: 14px; margin: 0; font-size: 12px; color: var(--muted); }
.recon-summary { display: flex; flex-wrap: wrap; gap: 16px; margin-bottom: 10px; font-size: 12px; color: var(--muted); }
.recon-reason { font-size: 11px; color: var(--muted); margin-top: 3px; }
.recon-original { margin-top: 14px; border-top: 1px dashed var(--border); padding-top: 12px; }
.recon-original h5 { margin: 0 0 8px; font-size: 14px; }
.recon-fields { display: grid; grid-template-columns: max-content 1fr; gap: 4px 14px; margin: 0; }
.recon-fields dt { font-size: 12px; color: var(--muted); }
.recon-fields dd { font-size: 13px; margin: 0; }
.mini-badge { display: inline-block; padding: 1px 5px; border-radius: 3px; font-size: 11px; margin-left: 4px; }
.mini-badge.ok { background: #e6f4ea; color: #137333; }
.mini-badge.danger { background: #fce8e6; color: #c5221f; }
.mini-badge.warn { background: #fef7e0; color: #b06000; }
.text-muted { color: #94a3b8; font-size: 12px; }
</style>
