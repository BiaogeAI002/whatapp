import { describe, expect, it } from 'vitest'
import { createContactImportDemo } from '../src/features/workspace/contactImportDemo'

describe('contact import demo workflow', () => {
  it('accepts supported files and rejects unsupported or oversized files', () => {
    const workflow = createContactImportDemo()

    expect(() => workflow.selectFile({ name: 'contacts.txt', size: 100 })).toThrow('CSV 或 XLSX')
    expect(() => workflow.selectFile({ name: 'contacts.csv', size: 11 * 1024 * 1024 })).toThrow('10 MB')

    workflow.selectFile({ name: 'contacts.csv', size: 2048 })
    expect(workflow.file?.name).toBe('contacts.csv')
    expect(workflow.step).toBe(1)
  })

  it('requires a unique phone mapping before building the preview', () => {
    const workflow = createContactImportDemo()
    workflow.selectFile({ name: 'contacts.xlsx', size: 2048 })

    workflow.mapping.phone = ''
    expect(() => workflow.buildPreview()).toThrow('号码列')

    workflow.mapping.phone = 'phone'
    workflow.mapping.firstName = 'phone'
    expect(() => workflow.buildPreview()).toThrow('重复映射')
  })

  it('shows valid, duplicate, invalid and conflicting rows without enumerating accounts', () => {
    const workflow = createContactImportDemo()
    workflow.selectFile({ name: 'contacts.csv', size: 2048 })
    workflow.buildPreview()

    expect(workflow.summary).toEqual({ total: 6, valid: 3, duplicates: 2, errors: 1, conflicts: 1 })
    expect(workflow.rows.some(row => row.status === '格式错误')).toBe(true)
    expect(workflow.rows.every(row => !('registered' in row) && !('active' in row))).toBe(true)
  })

  it('blocks confirmation until duplicate variable conflicts are resolved', () => {
    const workflow = createContactImportDemo()
    workflow.selectFile({ name: 'contacts.csv', size: 2048 })
    workflow.buildPreview()

    expect(() => workflow.confirm()).toThrow('冲突')
    workflow.resolveConflict('contact-13800138001', 'row-2')
    const result = workflow.confirm()

    expect(result.status).toBe('本地演示已确认')
    expect(result.acceptedRows).toBe(3)
    expect(result.createdConsents).toBe(0)
    expect(workflow.step).toBe(3)
  })

  it('isolates instances and resets the local workflow', () => {
    const workflow = createContactImportDemo()
    const other = createContactImportDemo()
    workflow.selectFile({ name: 'contacts.csv', size: 2048 })

    expect(other.file).toBeUndefined()
    workflow.reset()
    expect(workflow.file).toBeUndefined()
    expect(workflow.step).toBe(0)
  })
})
