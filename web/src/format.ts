export const number = (value: number) => Math.round(value).toLocaleString('en-US')

export const percent = (share: number) => `${(share * 100).toFixed(1)}%`

/** The API sends local time with its offset, such as 2026-12-26T18:00:00+01:00. */
export const clock = (time: string) => time.slice(11, 16)

export const nextClock = (time: string) =>
  `${String((Number(time.slice(11, 13)) + 1) % 24).padStart(2, '0')}:00`

export const day = (date: string, options: Intl.DateTimeFormatOptions) =>
  new Date(`${date.slice(0, 10)}T12:00:00Z`).toLocaleDateString('en-GB', { timeZone: 'UTC', ...options })

export const longDay = (date: string) => day(date, { day: 'numeric', month: 'long' })

export const fullDay = (date: string) => day(date, { day: 'numeric', month: 'long', year: 'numeric' })

export const average = (values: number[]) => values.reduce((sum, value) => sum + value, 0) / values.length
