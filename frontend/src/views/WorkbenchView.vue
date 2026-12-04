<template>
  <section class="page" :data-module="meta.key">
    <header class="page-head">
      <div>
        <h2>{{ meta.name }}</h2>
        <p class="page-desc">{{ meta.desc }}</p>
      </div>
      <div class="page-actions">
        <button class="btn primary" data-testid="open-create" type="button" @click="openCreate">
          登记{{ meta.entity }}
        </button>
        <button class="btn" data-testid="export" type="button" @click="exportRows">
          导出{{ meta.name }}清单
        </button>
      </div>
    </header>

    <div class="stat-row">
      <article v-for="item in stats" :key="item.label" class="stat-card">
        <span class="stat-label">{{ item.label }}</span>
        <strong class="stat-value">{{ item.value }}</strong>
      </article>
    </div>

    <p class="status-legend">
      <span v-for="item in statusSummary" :key="item.status" class="legend-item">
        {{ item.status }}：{{ item.count }}
      </span>
    </p>

    <!-- 民俗节庆：按原申请号查各场真实进度 -->
    <form v-if="sessionMeta" class="filter-bar" data-testid="progress-bar" @submit.prevent="loadProgress()">
      <label class="filter-item">
        <span>原申请号（登记编号）</span>
        <input v-model="progressApplication" data-testid="progress-application" placeholder="按原申请查各场进度" />
      </label>
      <button class="btn" data-testid="query-progress" type="submit">查看逐场进度</button>
      <span v-if="progress" class="legend-item" data-testid="progress-summary">
        共 {{ progress.total }} 场，已办结 {{ progress.closed }} 场，核销成功举办 {{ progress.verified_held }} 场
      </span>
    </form>

    <div v-if="progress" class="table-scroll">
      <table class="data-table" data-testid="progress-table">
        <thead>
          <tr>
            <th>场次</th><th>安排状态</th><th>办理状态</th><th>举办日期</th>
            <th>办理结果</th><th>办结凭证</th><th>核验状态</th><th>凭证历史</th>
          </tr>
        </thead>
        <tbody>
          <tr v-for="session in progress.sessions" :key="session.festival_id" :data-testid="`session-${session.festival_id}`">
            <td>{{ session.场次 }}</td>
            <td>{{ session.安排状态 }}</td>
            <td>{{ session.办理状态 }}</td>
            <td>{{ session.举办日期 || '—' }}</td>
            <td>{{ session.办理结果 || '—' }}</td>
            <td>{{ session.办结凭证号 || '—' }}</td>
            <td>{{ session.核验状态 }}</td>
            <td>
              <span v-if="!session.凭证历史.length">—</span>
              <span v-for="voucher in session.凭证历史" :key="voucher.凭证编号" class="legend-item">
                {{ voucher.凭证编号 }}（{{ voucher.举办日期 }}，{{ voucher.办理结果 }}，{{ voucher.是否有效 ? '有效' : '已作废' }}）
              </span>
            </td>
          </tr>
          <tr v-if="!progress.sessions.length">
            <td colspan="8" class="empty-state">没有找到原申请号为「{{ progressApplication }}」的场次</td>
          </tr>
        </tbody>
      </table>
    </div>

    <form class="filter-bar" @submit.prevent="reload">
      <label v-for="field in filterFields" :key="field" class="filter-item">
        <span>{{ field }}</span>
        <input v-model="filters[field]" :data-testid="`filter-${field}`" :placeholder="`按${field}检索`" />
      </label>
      <button class="btn" data-testid="query" type="submit">查询</button>
      <button class="btn ghost" data-testid="reset" type="button" @click="resetFilters">重置条件</button>
    </form>

    <div class="table-scroll"><table class="data-table">
      <thead>
        <tr>
          <th v-for="column in meta.fields" :key="column">{{ column }}</th>
          <th>当前状态</th>
          <th>可执行动作</th>
        </tr>
      </thead>
      <tbody>
        <tr v-for="row in rows" :key="String(row.id)" :data-testid="`row-${row.id}`" :data-status="String(row.status)">
          <td v-for="column in meta.fields" :key="column">{{ row[column] ?? '—' }}</td>
          <td>{{ row.status }}</td>
          <td class="row-actions">
            <button
              v-for="action in meta.actions"
              :key="action"
              class="link"
              type="button"
              :data-testid="`action-${row.id}-${action}`"
              @click="dispatchAction(action, row)"
            >
              {{ action }}
            </button>
            <button
              v-if="sessionMeta"
              class="link"
              type="button"
              :data-testid="`progress-${row.id}`"
              @click="loadProgress(row[sessionMeta.applicationField] as string)"            >
              查看进度
            </button>
          </td>
        </tr>
        <tr v-if="!rows.length">
          <td :colspan="meta.fields.length + 2" class="empty-state">
            暂无{{ meta.name }}数据，可先登记{{ meta.entity }}
          </td>
        </tr>
      </tbody>
    </table></div>

    <div v-if="showCreate" class="modal-backdrop" data-testid="create-modal">
      <form class="modal" @submit.prevent="submitCreate">
        <h3>登记{{ meta.entity }}</h3>
        <label v-for="field in meta.fields" :key="field" class="create-field">
          <span>{{ field }}</span>
          <input v-model="createValues[field]" :data-testid="`create-${field}`" :required="meta.fields.slice(0, 3).includes(field)" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCreate = false">取消</button>
          <button class="btn primary" data-testid="submit-create" type="submit" :disabled="creating">
            {{ creating ? '提交中…' : '确认登记' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 逐场办结：登记实际举办/取消/改期的真实日期 -->
    <div v-if="sessionTarget" class="modal-backdrop" data-testid="closure-modal">
      <form class="modal" @submit.prevent="submitClosure">
        <h3>{{ closureActionLabel }}：{{ sessionTarget.row.节庆名称 }} / {{ sessionTarget.row.场次 || '第1场' }}</h3>
        <p class="legend-item">
          场次：{{ sessionTarget.row.场次 || '第1场' }}　当前安排状态：{{ sessionTarget.row.status }}
          　已办结凭证：{{ sessionTarget.row.办结凭证号 || '无' }}
        </p>
        <label class="create-field">
          <span>办理结果</span>
          <select v-model="closureValues.办理结果" data-testid="closure-result">
            <option v-for="result in sessionMeta!.results" :key="result" :value="result">{{ result }}</option>
          </select>
        </label>
        <label class="create-field">
          <span>实际举办日期（取消场次可留空；改期请填新的举办日期）</span>
          <input v-model="closureValues.举办日期" data-testid="closure-date" placeholder="例如 2026-10-01" />
        </label>
        <label class="create-field">
          <span>备注说明</span>
          <input v-model="closureValues.备注说明" data-testid="closure-remark" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="sessionTarget = null">取消</button>
          <button class="btn primary" data-testid="submit-closure" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '保存办结凭证' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 年报工作台：关联统筹逐场核销过的节庆办结凭证 -->
    <div v-if="reportTarget" class="modal-backdrop" data-testid="report-modal">
      <form class="modal" @submit.prevent="submitReportLink">
        <h3>关联节庆办结凭证：{{ reportTarget.row.报告年度 }} 年度</h3>
        <p class="legend-item">
          已关联：{{ reportTarget.row.节庆完成事项 || '无' }}
        </p>
        <div class="table-scroll">
          <table class="data-table" data-testid="voucher-table">
            <thead>
              <tr><th>选择</th><th>凭证编号</th><th>场次</th><th>举办日期</th><th>结果</th><th>核验</th><th>待核原因</th></tr>
            </thead>
            <tbody>
              <tr v-for="voucher in reportVouchers" :key="voucher.凭证编号" :data-testid="`voucher-${voucher.凭证编号}`">
                <td>
                  <input
                    v-model="selectedVouchers"
                    type="checkbox"
                    :value="voucher.凭证编号"
                    :disabled="!voucher.是否可关联"
                  />
                </td>
                <td>{{ voucher.凭证编号 }}</td>
                <td>{{ voucher.场次 }}</td>
                <td>{{ voucher.举办日期 }}</td>
                <td>{{ voucher.办理结果 }}</td>
                <td>{{ voucher.核验状态 }}</td>
                <td>{{ voucher.待核原因 || '—' }}</td>
              </tr>
              <tr v-if="!reportVouchers.length">
                <td colspan="7" class="empty-state">本年度暂无可关联的节庆办结凭证</td>
              </tr>
            </tbody>
          </table>
        </div>
        <div class="page-actions">
          <button class="btn" type="button" @click="reportTarget = null">取消</button>
          <button class="btn primary" data-testid="submit-report-link" type="submit" :disabled="submitting">
            {{ submitting ? '提交中…' : '关联为完成事项' }}
          </button>
        </div>
      </form>
    </div>

    <footer class="page-foot">
      <span>共 {{ total }} 条{{ meta.name }}记录</span>
      <span v-if="errorMessage" class="error-text">{{ errorMessage }}</span>
    </footer>
  </section>
</template>

<script setup lang="ts">
import { computed, onMounted, ref } from 'vue'

import {
  createEntry,
  downloadEntries,
  fetchFestivalProgress,
  fetchFestivalVouchers,
  listEntries,
  moduleMeta,
  runAction as applyAction,
} from '@/api/backend-service'
import type { EntryRow, FestivalProgress, FestivalVoucher } from '@/data/types'

const props = defineProps<{ moduleKey: string }>()
const meta = moduleMeta(props.moduleKey)
const sessionMeta = meta.session
const reportMeta = meta.report
const rows = ref<EntryRow[]>([])
const total = ref(0)
const errorMessage = ref('')
const filters = ref<Record<string, string>>({})
const filterFields = meta.fields.slice(0, 3)
const showCreate = ref(false)
const creating = ref(false)
const createValues = ref<Record<string, string>>({})
const submitting = ref(false)

const progressApplication = ref('')
const progress = ref<FestivalProgress | null>(null)

const sessionTarget = ref<{ action: string; row: EntryRow } | null>(null)
const closureValues = ref<Record<string, string>>({})

const reportTarget = ref<{ row: EntryRow } | null>(null)
const reportVouchers = ref<FestivalVoucher[]>([])
const selectedVouchers = ref<string[]>([])

const stats = computed(() => {
  const confirmedLike = sessionMeta
    ? sessionMeta.closedStatus
    : meta.statuses.includes('已确认')
      ? '已确认'
      : meta.statuses[meta.statuses.length - 1]
  return [
    { label: meta.metrics[0], value: total.value },
    { label: meta.metrics[1], value: rows.value.filter((row) => row.status === meta.statuses[1]).length },
    {
      label: meta.metrics[2],
      value: rows.value.filter((row) => row.status === confirmedLike).length,
    },
  ]
})
const statusSummary = computed(() =>
  meta.statuses.map((status) => ({
    status,
    count: rows.value.filter((row) => String(row.status) === status).length,
  })),
)
const closureActionLabel = computed(() =>
  sessionTarget.value?.action === '更正举办日期' ? '更正举办日期' : '提交办结',
)

function resetFilters() {
  filters.value = {}
  void reload()
}

async function exportRows() {
  errorMessage.value = ''
  try {
    await downloadEntries(meta.key, filters.value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '导出失败'
  }
}

function openCreate() {
  createValues.value = Object.fromEntries(meta.fields.map((field) => [field, '']))
  errorMessage.value = ''
  showCreate.value = true
}

async function submitCreate() {
  creating.value = true
  errorMessage.value = ''
  try {
    const result = await createEntry(meta.key, createValues.value)
    if (!result.ok) throw new Error(result.message)
    showCreate.value = false
    await reload()
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '登记失败'
  } finally {
    creating.value = false
  }
}

async function loadProgress(application?: string) {
  const value = String(application ?? progressApplication.value ?? '').trim()
  if (!value) return
  progressApplication.value = value
  errorMessage.value = ''
  try {
    progress.value = await fetchFestivalProgress(value)
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '节庆进度读取失败'
  }
}

function dispatchAction(action: string, row: EntryRow) {
  if (sessionMeta && (action === '提交办结' || action === '更正举办日期')) {
    sessionTarget.value = { action, row }
    closureValues.value = {
      办理结果: action === '更正举办日期' ? String(row[sessionMeta.resultField] || '实际举办') : '实际举办',
      举办日期: String(row[sessionMeta.dateField] || row['时间安排'] || ''),
      备注说明: '',
    }
    errorMessage.value = ''
    return
  }
  if (reportMeta && action === '关联节庆凭证') {
    void openReport(row)
    return
  }
  void executeAction(action, row)
}

async function executeAction(action: string, row: EntryRow, values: Record<string, string> = {}) {
  errorMessage.value = ''
  try {
    const result = await applyAction(meta.key, Number(row.id), action, values)
    if (!result.ok) throw new Error(result.message)
    await reload()
    if (sessionMeta) {
      await loadProgress(String(row[sessionMeta.applicationField] || ''))
    }
  } catch (error) {
    errorMessage.value = error instanceof Error ? error.message : '操作失败'
  }
}

async function submitClosure() {
  if (!sessionTarget.value || !sessionMeta) return
  submitting.value = true
  try {
    await executeAction(sessionTarget.value.action, sessionTarget.value.row, closureValues.value)
    sessionTarget.value = null
  } finally {
    submitting.value = false
  }
}

async function openReport(row: EntryRow) {
  if (!reportMeta) return
  reportTarget.value = { row }
  selectedVouchers.value = []
  errorMessage.value = ''
  try {
    reportVouchers.value = await fetchFestivalVouchers(String(row[reportMeta.yearField] || ''))
  } catch (error) {
    reportVouchers.value = []
    errorMessage.value = error instanceof Error ? error.message : '节庆办结凭证读取失败'
  }
}

async function submitReportLink() {
  if (!reportTarget.value) return
  if (!selectedVouchers.value.length) {
    errorMessage.value = '请选择至少一张已核销的节庆办结凭证'
    return
  }
  submitting.value = true
  try {
    await executeAction('关联节庆凭证', reportTarget.value.row, {
      凭证编号: selectedVouchers.value.join(','),
    })
    reportTarget.value = null
  } finally {
    submitting.value = false
  }
}

let requestNumber = 0
async function reload() {
  const current = ++requestNumber
  errorMessage.value = ''
  try {
    const payload = await listEntries(meta.key, filters.value)
    if (current !== requestNumber) return
    rows.value = payload.items
    total.value = payload.total
  } catch (error) {
    if (current === requestNumber) errorMessage.value = error instanceof Error ? error.message : '业务列表读取失败'
  }
}

onMounted(async () => {
  await reload()
  if (sessionMeta) {
    const first = rows.value.find((row) => row[sessionMeta.applicationField])
    if (first) {
      progressApplication.value = String(first[sessionMeta.applicationField])
    }
  }
})
</script>
