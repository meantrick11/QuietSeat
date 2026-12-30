const ISO_INSTANT = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2})(?:\.(\d{1,9}))?)?(Z|[+-](\d{2}):(\d{2}))$/

function daysInMonth(year: number, month: number): number {
  if (month === 2) {
    const leap = year % 4 === 0 && (year % 100 !== 0 || year % 400 === 0)
    return leap ? 29 : 28
  }
  return [4, 6, 9, 11].includes(month) ? 30 : 31
}

export function parseAbsoluteInstant(value: unknown): number | null {
  if (typeof value !== 'string') return null
  const match = ISO_INSTANT.exec(value)
  if (!match) return null
  const year = Number(match[1])
  const month = Number(match[2])
  const day = Number(match[3])
  const hour = Number(match[4])
  const minute = Number(match[5])
  const second = match[6] === undefined ? 0 : Number(match[6])
  if (month < 1 || month > 12) return null
  if (day < 1 || day > daysInMonth(year, month)) return null
  if (hour > 23 || minute > 59 || second > 59) return null
  if (match[9] !== undefined) {
    const offsetHour = Number(match[9])
    const offsetMinute = Number(match[10])
    if (offsetHour > 23 || offsetMinute > 59) return null
  }
  const parsed = Date.parse(value)
  return Number.isFinite(parsed) ? parsed : null
}

function toNullableInstant(value: unknown): number | null | 'invalid' {
  if (value === null || value === '') return null
  const parsed = parseAbsoluteInstant(value)
  return parsed === null ? 'invalid' : parsed
}

export function sameInstantValue(left: unknown, right: unknown): boolean {
  const a = parseAbsoluteInstant(left)
  const b = parseAbsoluteInstant(right)
  return a !== null && b !== null && a === b
}

export function sameNullableInstantValue(left: unknown, right: unknown): boolean {
  const a = toNullableInstant(left)
  const b = toNullableInstant(right)
  if (a === 'invalid' || b === 'invalid') return false
  return a === b
}

export function normalizeScheduleTime(value: unknown): string | null | undefined {
  if (value === null || value === undefined || value === '') return null
  if (typeof value !== 'string') return undefined
  const match = /^([01]\d|2[0-3]):([0-5]\d)(?::00(?:\.0+)?)?$/.exec(value)
  if (!match) return undefined
  return `${match[1]}:${match[2]}`
}

export function sameScheduleTimeValue(left: unknown, right: unknown): boolean {
  const a = normalizeScheduleTime(left)
  const b = normalizeScheduleTime(right)
  if (a === undefined || b === undefined) return false
  return a === b
}
