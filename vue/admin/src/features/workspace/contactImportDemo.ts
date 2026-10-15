export type ImportStep = 0 | 1 | 2 | 3
export type MappingKey = 'phone' | 'displayName' | 'firstName' | 'lastName' | 'other'
export type RowStatus = '可导入' | '重复折叠' | '变量冲突' | '格式错误'

export interface ImportFile {
  name: string
  size: number
}

export interface ImportMapping {
  phone: string
  displayName: string
  firstName: string
  lastName: string
  other: string
}

export interface ImportPreviewRow {
  id: string
  sourceRow: number
  originalPhone: string
  normalizedPhone: string
  displayName: string
  firstName: string
  status: RowStatus
  reason: string
  conflictKey?: string
}

export interface ImportSummary {
  total: number
  valid: number
  duplicates: number
  errors: number
  conflicts: number
}

export interface ImportResult {
  status: '本地演示已确认'
  acceptedRows: number
  skippedRows: number
  createdConsents: 0
}

const columns = ['phone', 'display_name', 'first_name', 'last_name', 'other']

const previewRows: ImportPreviewRow[] = [
  { id: 'row-1', sourceRow: 2, originalPhone: '138 0013 8000', normalizedPhone: '+8613800138000', displayName: '示例客户 A', firstName: '安', status: '可导入', reason: '格式可解析；未检查账号注册或活跃状态' },
  { id: 'row-2', sourceRow: 3, originalPhone: '13800138001', normalizedPhone: '+8613800138001', displayName: '示例客户 B', firstName: '李', status: '变量冲突', reason: '同一号码存在不同 first_name，请选择保留行', conflictKey: 'contact-13800138001' },
  { id: 'row-3', sourceRow: 4, originalPhone: '+86 13800138001', normalizedPhone: '+8613800138001', displayName: '示例客户 B2', firstName: '王', status: '变量冲突', reason: '同一号码存在不同 first_name，请选择保留行', conflictKey: 'contact-13800138001' },
  { id: 'row-4', sourceRow: 5, originalPhone: 'not-a-phone', normalizedPhone: '—', displayName: '错误示例', firstName: '', status: '格式错误', reason: '无法解析号码格式' },
  { id: 'row-5', sourceRow: 6, originalPhone: '13900139000', normalizedPhone: '+8613900139000', displayName: '示例客户 C', firstName: '陈', status: '可导入', reason: '格式可解析；未检查账号注册或活跃状态' },
  { id: 'row-6', sourceRow: 7, originalPhone: '+8613900139000', normalizedPhone: '+8613900139000', displayName: '示例客户 C', firstName: '陈', status: '重复折叠', reason: '号码与变量完全相同，确认时折叠为一条' },
]

export function createContactImportDemo() {
  const state = {
    step: 0 as ImportStep,
    file: undefined as ImportFile | undefined,
    columns: [...columns],
    mapping: {
      phone: 'phone',
      displayName: 'display_name',
      firstName: 'first_name',
      lastName: 'last_name',
      other: 'other',
    } as ImportMapping,
    defaultRegion: 'CN',
    rows: [] as ImportPreviewRow[],
    summary: { total: 0, valid: 0, duplicates: 0, errors: 0, conflicts: 0 } as ImportSummary,
    resolutions: {} as Record<string, string>,
    result: undefined as ImportResult | undefined,
    selectFile(file: ImportFile) {
      if (!/\.(csv|xlsx)$/i.test(file.name)) throw new Error('请选择 CSV 或 XLSX 文件')
      if (file.size > 10 * 1024 * 1024) throw new Error('文件不能超过 10 MB')
      state.file = { name: file.name, size: file.size }
      state.step = 1
      state.rows = []
      state.resolutions = {}
      state.result = undefined
    },
    buildPreview() {
      if (!state.file) throw new Error('请先选择文件')
      if (!state.mapping.phone) throw new Error('请选择号码列')
      const selected = Object.values(state.mapping).filter(Boolean)
      if (new Set(selected).size !== selected.length) throw new Error('同一文件列不能重复映射')
      state.rows = previewRows.map(row => ({ ...row }))
      state.summary = { total: 6, valid: 3, duplicates: 2, errors: 1, conflicts: 1 }
      state.resolutions = {}
      state.step = 2
    },
    resolveConflict(conflictKey: string, rowId: string) {
      const candidates = state.rows.filter(row => row.conflictKey === conflictKey)
      if (!candidates.some(row => row.id === rowId)) throw new Error('所选行不属于当前冲突')
      state.resolutions[conflictKey] = rowId
    },
    confirm() {
      if (state.step !== 2) throw new Error('请先完成预览')
      const conflicts = [...new Set(state.rows.flatMap(row => row.conflictKey ? [row.conflictKey] : []))]
      if (conflicts.some(key => !state.resolutions[key])) throw new Error('请先解决全部变量冲突')
      state.result = {
        status: '本地演示已确认',
        acceptedRows: state.summary.valid,
        skippedRows: state.summary.total - state.summary.valid,
        createdConsents: 0,
      }
      state.step = 3
      return state.result
    },
    reset() {
      state.step = 0
      state.file = undefined
      state.mapping = { phone: 'phone', displayName: 'display_name', firstName: 'first_name', lastName: 'last_name', other: 'other' }
      state.defaultRegion = 'CN'
      state.rows = []
      state.summary = { total: 0, valid: 0, duplicates: 0, errors: 0, conflicts: 0 }
      state.resolutions = {}
      state.result = undefined
    },
  }
  return state
}

export type ContactImportDemo = ReturnType<typeof createContactImportDemo>
