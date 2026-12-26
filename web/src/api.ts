// What the API answers. The same shapes are described on /docs.

export type Region = { key: string; name: string; timezone: string }

type Hour = {
  time: string
  forecast_mwh: number
  temperature_c: number | null
  /** The real value is between these two 8 out of 10 times. Forecasts of the simple rule have no range. */
  low_mwh: number | null
  high_mwh: number | null
}

export type Forecast = {
  date: string
  source: 'model' | 'fallback'
  model_version: string
  /** Empty when it is not known. */
  model_trained_at: string | null
  issued_at: string
  hours: Hour[]
}

export type KnownHour = {
  time: string
  forecast_mwh: number
  demand_mwh: number | null
  calculated_later: boolean
}

export type Performance = {
  recent_average_mwh: number
  first_day: string
  last_day: string
  error_mwh: number
  error_share: number
  simple_error_share: number
  simple_weeks_back: number
  last_week: KnownHour[]
}

export type Scenario = {
  average_change_mwh: number
  hours: { time: string; forecast_mwh: number; scenario_mwh: number }[]
}

class ApiError extends Error {
  readonly status: number

  constructor(status: number) {
    super(`the API answered with ${status}`)
    this.status = status
  }
}

async function ask<T>(address: string, options?: RequestInit): Promise<T> {
  const response = await fetch(address, options)
  if (!response.ok) throw new ApiError(response.status)
  return (await response.json()) as T
}

export const readRegions = () => ask<Region[]>('/regions')

export const readHistory = (region: string) => ask<{ hours: KnownHour[] }>(`/history?region=${region}`)

export const readPerformance = (region: string) => ask<Performance>(`/performance?region=${region}`)

/** Tomorrow's forecast. It is made at 10:00, so earlier in the day this is the one for today. */
export async function readNextForecast(region: Region): Promise<{ forecast: Forecast; isToday: boolean }> {
  try {
    return { forecast: await ask<Forecast>(`/forecast?region=${region.key}`), isToday: false }
  } catch (error) {
    if (!(error instanceof ApiError) || error.status !== 404) throw error
    // "sv" writes dates as 2026-12-26. The day is the one in the region, not where the reader is.
    const today = new Date().toLocaleDateString('sv', { timeZone: region.timezone })
    const forecast = await ask<Forecast>(`/forecast?region=${region.key}&date=${today}`)
    return { forecast, isToday: true }
  }
}

export const askScenario = (region: string, date: string, change: number, signal: AbortSignal) =>
  ask<Scenario>('/scenario', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ region, date, temperature_change_c: change }),
    signal,
  })
