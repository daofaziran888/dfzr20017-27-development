/** 工作台的记录、分页结果与操作回执。 */

export type EntryRow = {
  id: number
  status: string
  pending: boolean
  abnormal: boolean
  [field: string]: string | number | boolean
}

export type ModuleMeta = {
  key: string
  name: string
  entity: string
  desc: string
  fields: string[]
  statuses: string[]
  actions: string[]
  actionTargets: Record<string, string>
  hold?: { action: string; source: string; match_field: string; source_status: string; message: string } | null
  session?: {
    applicationField: string
    sessionField: string
    resultField: string
    dateField: string
    results: string[]
    pendingStatus: string
    closedStatus: string
  }
  report?: { yearField: string; voucherField: string }
  metrics: string[]
}

export type FestivalSession = {
  festival_id: number
  节庆名称: string
  登记编号: string
  场次: string
  安排状态: string
  办理状态: string
  举办日期: string
  办理结果: string
  办结凭证号: string
  核验状态: string
  凭证历史: FestivalVoucher[]
}

export type FestivalVoucher = {
  凭证编号: string
  节庆名称: string
  登记编号: string
  场次: string
  举办日期: string
  办理结果: string
  所属年度: string
  核验状态: string
  版本号: number
  上一凭证: string
  是否有效: boolean
  关联年报: string
  备注说明: string
  是否可关联?: boolean
  待核原因?: string
}

export type FestivalProgress = {
  application: string
  sessions: FestivalSession[]
  total: number
  closed: number
  verified_held: number
  pending: number
}

export type PageResult = {
  items: EntryRow[]
  total: number
  page: number
  size: number
}

export type ActionResult = {
  ok: boolean
  message: string
}

export type OverviewResult = {
  cards: { label: string; value: number }[]
  modules: { name: string; created: number; pending: number; abnormal: number }[]
}
