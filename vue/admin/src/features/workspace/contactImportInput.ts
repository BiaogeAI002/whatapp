export interface ManualContactImportInputRow {
  phone: string
  display_name?: string
  variables?: Record<string, string>
}

const FIXED_COLUMNS = ['phone', 'display_name', 'first_name', 'last_name', 'other']
const MAX_ROWS = 1000

function parseCsvLine(line: string): string[] {
  const values: string[] = []
  let current = ''
  let quoted = false
  for (let index = 0; index < line.length; index += 1) {
    const character = line[index]
    if (character === '"') {
      if (quoted && line[index + 1] === '"') {
        current += '"'
        index += 1
      } else {
        quoted = !quoted
      }
      continue
    }
    if (character === ',' && !quoted) {
      values.push(current.trim())
      current = ''
      continue
    }
    current += character
  }
  if (quoted) throw new Error('结构化行中存在未闭合的引号')
  values.push(current.trim())
  return values
}

function inputLines(value: string) {
  const lines = value
    .split(/\r?\n/)
    .map(line => line.trim())
    .filter(Boolean)
  if (!lines.length) throw new Error('请至少输入一行联系人数据')
  if (lines.length > MAX_ROWS) throw new Error('手工导入最多支持 1000 行')
  return lines
}

export function parseContactImportPlainNumbers(
  value: string,
): ManualContactImportInputRow[] {
  const numbers = value
    .split(/[,;，；\r\n]+/)
    .map(item => item.trim())
    .filter(Boolean)
  if (!numbers.length) throw new Error('请至少输入一个联系人号码')
  if (numbers.length > MAX_ROWS) throw new Error('手工导入最多支持 1000 行')
  return numbers.map(phone => ({ phone }))
}

export function parseContactImportStructuredRows(
  value: string,
): ManualContactImportInputRow[] {
  const lines = inputLines(value)
  const first = parseCsvLine(lines[0] ?? '')
  const hasHeader = first[0]?.trim().toLowerCase() === 'phone'
  const columns = hasHeader
    ? first.map(item => item.trim().toLowerCase())
    : FIXED_COLUMNS
  const bodyLines = hasHeader ? lines.slice(1) : lines
  if (!bodyLines.length) throw new Error('表头之后至少需要一行联系人数据')

  return bodyLines.map(line => {
    const values = parseCsvLine(line)
    const row: ManualContactImportInputRow = { phone: '' }
    const variables: Record<string, string> = {}
    columns.forEach((column, index) => {
      const item = values[index]?.trim() ?? ''
      if (!item) return
      if (column === 'phone') row.phone = item
      else if (column === 'display_name') row.display_name = item
      else variables[column] = item
    })
    if (!row.phone) throw new Error('每一行都必须包含号码')
    if (Object.keys(variables).length) row.variables = variables
    return row
  })
}
