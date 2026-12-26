import { cleanup, fireEvent, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { App } from './App'

const REGIONS = [
  { key: 'new_york', name: 'New York State', timezone: 'America/New_York' },
  { key: 'zurich', name: 'City of Zurich', timezone: 'Europe/Zurich' },
]

/** 24 hours in which the evening is the highest. */
const hours = (base: number) =>
  Array.from({ length: 24 }, (_, hour) => ({
    time: `2026-12-26T${String(hour).padStart(2, '0')}:00:00+01:00`,
    forecast_mwh: hour === 18 ? base * 1.5 : base,
    temperature_c: 5,
    low_mwh: base * 0.9,
    high_mwh: base * 1.6,
  }))

const MADE = {
  model_version: '1',
  model_trained_at: '2026-12-24T17:29:00+01:00' as string | null,
  issued_at: '2026-12-25T10:00:00+01:00',
}

const PERFORMANCE = {
  recent_average_mwh: 250,
  first_day: '2026-12-08',
  last_day: '2026-12-18',
  error_mwh: 8.2,
  error_share: 0.024,
  simple_error_share: 0.048,
  simple_weeks_back: 2,
  last_week: [
    { time: '2026-12-12T00:00:00+01:00', forecast_mwh: 200, demand_mwh: 210, calculated_later: true },
    { time: '2026-12-12T01:00:00+01:00', forecast_mwh: 220, demand_mwh: null, calculated_later: true },
    { time: '2026-12-12T02:00:00+01:00', forecast_mwh: 230, demand_mwh: 240, calculated_later: true },
  ],
}

/** Nine days. The forecast is always 200, and real use is 200 plus the day of the month. The real
 *  daily forecasts start on the 17th. */
const HISTORY = Array.from({ length: 9 }, (_, index) => index + 10).flatMap((date) =>
  hours(200).map(({ time }) => ({
    time: time.replace('-26T', `-${date}T`),
    forecast_mwh: 200,
    demand_mwh: 200 + date,
    calculated_later: date < 17,
  })),
)

type Answer = { status?: number; body?: unknown }
let answer: (address: string, body: { temperature_change_c?: number }) => Answer
const asked: string[] = []

beforeEach(() => {
  asked.length = 0
  answer = (address, body) => {
    if (address === '/regions') return { body: REGIONS }
    if (address.startsWith('/performance')) return { body: PERFORMANCE }
    if (address.startsWith('/history')) return { body: { hours: HISTORY } }
    if (address.startsWith('/scenario')) {
      const effect = -2 * (body.temperature_change_c ?? 0)
      const changed = hours(200).map((hour) => ({ ...hour, scenario_mwh: hour.forecast_mwh + effect }))
      return { body: { average_change_mwh: effect, hours: changed } }
    }
    const base = address.includes('new_york') ? 16_000 : 200
    return { body: { date: '2026-12-26', source: 'model', ...MADE, hours: hours(base) } }
  }
  vi.stubGlobal('fetch', async (address: string, options?: RequestInit) => {
    asked.push(address)
    const { status = 200, body } = answer(address, JSON.parse((options?.body as string) ?? '{}'))
    return new Response(JSON.stringify(body ?? {}), { status })
  })
})

afterEach(() => {
  cleanup()
  window.location.hash = ''
})

test('says when most electricity is used, and starts with Zurich', async () => {
  render(<App />)

  expect(await screen.findByRole('heading', { level: 1 })).toHaveProperty(
    'textContent',
    'Zurich will use the most electricity at 18:00',
  )
  expect(screen.getByText('Tomorrow, Saturday 26 December')).toBeTruthy()
  expect(screen.getByText('300 MWh')).toBeTruthy()
  expect(screen.getByText('Forecast made 25 December at 10:00')).toBeTruthy()
  expect(screen.getByText('Model trained 24 December 2026')).toBeTruthy()
  // The number of the model means nothing to a visitor.
  expect(screen.queryByText(/Model 1/)).toBeNull()
  expect(screen.getByText(/^Temperature in Zurich, forecast about two days earlier/)).toBeTruthy()
  expect(screen.getByText(/The model is XGBoost\. The first version was tested once/)).toBeTruthy()
  expect(screen.getByText(/quiet: about 18% less/)).toBeTruthy()
  expect(screen.getByRole('heading', { name: 'Lately, the forecast was off by 2.4% on average' })).toBeTruthy()
  expect(screen.getByText(/50% smaller than with a simple rule: take the value from the same hour two weeks ago/)).toBeTruthy()
})

test('leaves out the training date when it is not known', async () => {
  const usual = answer
  answer = (address, body) => {
    const { body: found } = usual(address, body)
    return { body: address.startsWith('/forecast') ? { ...(found as object), model_trained_at: null } : found }
  }
  render(<App />)

  expect(await screen.findByText('Forecast made 25 December at 10:00')).toBeTruthy()
  expect(screen.queryByText(/Model trained/)).toBeNull()
})

test('every hour can be read', async () => {
  render(<App />)

  fireEvent.click(await screen.findByRole('button', { name: '04:00, 200 megawatt hours' }))

  expect(screen.getByText('04:00 to 05:00')).toBeTruthy()
})

test('the other region can be chosen, and opened with a link', async () => {
  render(<App />)
  await screen.findByRole('heading', { name: /^Zurich/ })

  fireEvent.click(screen.getByRole('button', { name: 'New York State' }))

  expect(await screen.findByRole('heading', { name: /^New York State will/ })).toBeTruthy()
  expect(window.location.hash).toBe('#new_york')
  cleanup()
  render(<App />)
  expect(await screen.findByRole('heading', { name: /^New York State will/ })).toBeTruthy()
})

test('the slider asks the model again', async () => {
  render(<App />)

  expect(await screen.findByText(/The city would use about 10 MWh more in an average hour, plus 4.9%/)).toBeTruthy()
  fireEvent.change(screen.getByLabelText('5 °C colder'), { target: { value: '10' } })
  expect(await screen.findByText(/about 20 MWh less in an average hour, minus 9.8%/)).toBeTruthy()

  // Going back does not ask again.
  const before = asked.length
  fireEvent.change(screen.getByLabelText('10 °C warmer'), { target: { value: '-5' } })
  expect(await screen.findByText(/about 10 MWh more/)).toBeTruthy()
  expect(asked.length).toBe(before)
})

test('before 10:00 it shows today', async () => {
  const normal = answer
  answer = (address, body) =>
    address === '/forecast?region=zurich' ? { status: 404 } : normal(address, body)
  render(<App />)

  expect(await screen.findByText(/^Today, /)).toBeTruthy()
  expect(asked.some((address) => /^\/forecast\?region=zurich&date=\d{4}-\d\d-\d\d$/.test(address))).toBe(true)
})

test('a fallback is explained, and there is no what-if without the model', async () => {
  const normal = answer
  answer = (address, body) =>
    address.startsWith('/forecast')
      ? { body: { date: '2026-12-26', source: 'fallback', ...MADE, hours: hours(200).map((h) => ({ ...h, temperature_c: null })) } }
      : normal(address, body)
  render(<App />)

  expect(await screen.findByText(/The model could not run/)).toBeTruthy()
  expect(screen.getByText(/^Simple forecast, made/)).toBeTruthy()
  expect(screen.queryByRole('slider')).toBeNull()
  expect(screen.queryByText('Weather forecast')).toBeNull()
})

test('a problem with the API gives a clear message', async () => {
  const normal = answer
  answer = (address, body) => (address.startsWith('/forecast') ? { status: 503 } : normal(address, body))
  render(<App />)

  expect(await screen.findByRole('alert')).toHaveProperty(
    'textContent',
    expect.stringContaining('There is no forecast to show right now'),
  )
})

test('says which forecasts were calculated later', async () => {
  render(<App />)
  // The newest week is 12 to 18 December.
  expect(
    await screen.findByText(
      /The forecast for 12 December, 13 December, 14 December, 15 December and 16 December was calculated later/,
    ),
  ).toBeTruthy()
  fireEvent.click(screen.getByRole('button', { name: 'Earlier week' }))
  expect(screen.getByText(/^These forecasts were calculated later/)).toBeTruthy()
})

test('does not say it once all shown days are real daily forecasts', async () => {
  const usual = answer
  const week = [
    { time: '2026-12-26T00:00:00+01:00', forecast_mwh: 200, demand_mwh: 210, calculated_later: false },
  ]
  answer = (address, body) =>
    address.startsWith('/performance')
      ? { body: { ...PERFORMANCE, last_week: week } }
      : address.startsWith('/history')
        ? { status: 503 }
        : usual(address, body)
  render(<App />)
  await screen.findByRole('heading', { name: 'Saturday 26 December' })
  expect(screen.queryByText(/calculated later/)).toBeNull()
})

test('the average day is only drawn when every hour of it is known', async () => {
  const usual = answer
  const week = hours(180).map(({ time, forecast_mwh }) => ({
    time: time.replace('-26T', '-18T'),
    forecast_mwh,
    demand_mwh: forecast_mwh,
    calculated_later: false,
  }))
  answer = (address, body) =>
    address.startsWith('/performance') ? { body: { ...PERFORMANCE, last_week: week } } : usual(address, body)
  const { unmount } = render(<App />)
  expect(await screen.findByText(/^Average day, 18 December/)).toBeTruthy()
  expect(screen.getByText('+11% to average, 5 °C')).toBeTruthy()
  unmount()

  answer = usual
  render(<App />)
  await screen.findByRole('heading', { level: 1 })
  expect(screen.queryByText(/^Average day/)).toBeNull()
})

test('past weeks and days show the forecast next to real use', async () => {
  render(<App />)
  expect(await screen.findByRole('heading', { name: '12 December to 18 December' })).toBeTruthy()

  // The oldest week only has the two days that are left.
  fireEvent.click(await screen.findByRole('button', { name: 'Earlier week' }))
  expect(screen.getByRole('heading', { name: '10 December to 11 December' })).toBeTruthy()
  expect(screen.getByRole('button', { name: 'Earlier week' })).toHaveProperty('disabled', true)

  fireEvent.click(screen.getByRole('button', { name: 'Day' }))
  expect(screen.getByRole('heading', { name: 'Friday 18 December' })).toBeTruthy()
  expect(screen.getByText('5,232')).toBeTruthy() // 24 hours of 218
  expect(screen.getByText('4,800')).toBeTruthy() // 24 hours of 200
  expect(screen.getByText('8.3%')).toBeTruthy() // 18 / 218
  expect(screen.getByRole('button', { name: 'Later day' })).toHaveProperty('disabled', true)

  fireEvent.click(screen.getByRole('button', { name: 'Earlier day' }))
  expect(screen.getByRole('heading', { name: 'Thursday 17 December' })).toBeTruthy()
})

test('shows the likely range, and works without one', async () => {
  const { unmount } = render(<App />)
  expect(await screen.findByText(/true 8 out of 10 times/)).toBeTruthy()
  expect(screen.getByText('likely 180 to 320')).toBeTruthy()
  unmount()

  const usual = answer
  answer = (address, body) => {
    const reply = usual(address, body)
    if (!address.startsWith('/forecast')) return reply
    const old = hours(200).map((hour) => ({ ...hour, low_mwh: null, high_mwh: null }))
    return { body: { ...(reply.body as object), hours: old } }
  }
  render(<App />)
  await screen.findByRole('heading', { level: 1 })
  expect(screen.queryByText(/8 out of 10/)).toBeNull()
})
