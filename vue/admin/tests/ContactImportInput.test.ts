import { describe, expect, it } from 'vitest'
import {
  parseContactImportPlainNumbers,
  parseContactImportStructuredRows,
} from '../src/features/workspace/contactImportInput'

describe('manual contact import input', () => {
  it('parses plain phone lists with commas, semicolons and newlines', () => {
    expect(
      parseContactImportPlainNumbers(
        '13900000001, 13900000002;+8613900000003\n',
      ),
    ).toEqual([
      { phone: '13900000001' },
      { phone: '13900000002' },
      { phone: '+8613900000003' },
    ])
  })

  it('parses structured rows with a header and quoted commas', () => {
    expect(
      parseContactImportStructuredRows(
        [
          'phone,display_name,first_name,order_id',
          '13900000001,"客户, A",Alice,X-1',
          '13900000002,客户 B,Bob,',
        ].join('\n'),
      ),
    ).toEqual([
      {
        phone: '13900000001',
        display_name: '客户, A',
        variables: { first_name: 'Alice', order_id: 'X-1' },
      },
      {
        phone: '13900000002',
        display_name: '客户 B',
        variables: { first_name: 'Bob' },
      },
    ])
  })

  it('accepts fixed columns without a header', () => {
    expect(
      parseContactImportStructuredRows(
        '13900000001,客户 A,A,示例,备注',
      ),
    ).toEqual([
      {
        phone: '13900000001',
        display_name: '客户 A',
        variables: {
          first_name: 'A',
          last_name: '示例',
          other: '备注',
        },
      },
    ])
  })

  it('rejects empty input and more than 1000 rows', () => {
    expect(() => parseContactImportPlainNumbers('')).toThrow('至少')
    expect(() =>
      parseContactImportPlainNumbers(
        Array.from({ length: 1001 }, (_, index) => `139${String(index).padStart(8, '0')}`).join('\n'),
      ),
    ).toThrow('1000')
  })
})
