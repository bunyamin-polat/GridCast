import type { KnownHour, Performance } from './api'
import { day, longDay, percent } from './format'
import { REGION_TEXT, weeksAgo } from './text'

const WIDTH = 1000
const HEIGHT = 240
const EDGE = 8
// The daily forecasts started on 25 December 2026, for the day after.
const LAST_DAY_BEFORE_START = '2026-12-25'

export function Accuracy({ region, performance }: { region: string; performance: Performance }) {
  const { error_share: ours, simple_error_share: simple } = performance
  const rule = weeksAgo(performance.simple_weeks_back)
  const better = Math.round((1 - ours / simple) * 100)
  const longest = Math.max(ours, simple)

  return (
    <section className="band accuracy">
      <div className="columns">
        <div className="claim">
          <h2>Lately, the forecast was off by {percent(ours)} on average</h2>
          <p>
            From {longDay(performance.first_day)} to {longDay(performance.last_day)}, the error was{' '}
            {better >= 0 ? `${better}% smaller` : `${-better}% larger`} than with a simple rule: take the value from the{' '}
            {rule}. {REGION_TEXT[region].note}
          </p>
        </div>
        <div className="errors">
          <Error name="GridCast" share={ours} longest={longest} />
          <Error name={rule[0].toUpperCase() + rule.slice(1)} share={simple} longest={longest} simple />
          <p>Average error. Shorter is better.</p>
        </div>
      </div>
      <LastWeek hours={performance.last_week} />
    </section>
  )
}

function Error({ name, share, longest, simple }: { name: string; share: number; longest: number; simple?: boolean }) {
  return (
    <div>
      <div className="error-name">
        <span>{name}</span>
        <span>{percent(share)}</span>
      </div>
      <div className={simple ? 'error-bar simple' : 'error-bar'} style={{ width: `${(share / longest) * 100}%` }} />
    </div>
  )
}

function LastWeek({ hours }: { hours: KnownHour[] }) {
  const values = hours.flatMap((hour) => [hour.forecast_mwh, hour.demand_mwh ?? hour.forecast_mwh])
  const [low, high] = [Math.min(...values), Math.max(...values)]
  const x = (index: number) => (index / (hours.length - 1)) * WIDTH
  const y = (value: number) => HEIGHT - EDGE - ((value - low) / (high - low || 1)) * (HEIGHT - 2 * EDGE)

  // An hour without a value leaves a gap in the line.
  const line = (read: (hour: KnownHour) => number | null) => {
    let pen = 'M'
    return hours
      .map((hour, index) => {
        const value = read(hour)
        const step = value === null ? '' : `${pen}${x(index).toFixed(1)} ${y(value).toFixed(1)}`
        pen = value === null ? 'M' : 'L'
        return step
      })
      .join('')
  }
  const days = [...new Set(hours.map((hour) => hour.time.slice(0, 10)))]

  return (
    <figure>
      <figcaption>
        <strong>The last week with known data</strong>
        <span className="key actual">What really happened</span>
        <span className="key ours">Our forecast, with what was known the day before</span>
      </figcaption>
      <svg
        role="img"
        aria-label="Forecast and real use in the last week with known data"
        viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
        preserveAspectRatio="none"
      >
        <path className="actual" d={line((hour) => hour.demand_mwh)} />
        <path className="ours" d={line((hour) => hour.forecast_mwh)} />
      </svg>
      <div className="days" aria-hidden="true" style={{ gridTemplateColumns: `repeat(${days.length}, minmax(0, 1fr))` }}>
        {days.map((date) => (
          <span key={date}>{day(date, { weekday: 'short', day: 'numeric' })}</span>
        ))}
      </div>
      {days[0] <= LAST_DAY_BEFORE_START && (
        <p className="hint">
          Forecasts for days up to {longDay(LAST_DAY_BEFORE_START)} 2026 were calculated later, with only what was known
          at 10:00 on the day before.
        </p>
      )}
    </figure>
  )
}
