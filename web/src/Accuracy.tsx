import { type PointerEvent, useState } from 'react'
import type { KnownHour, Performance } from './api'
import { axis, curveWithGaps, type Point, useWidth } from './chart'
import { average, clock, day, longDay, number, percent } from './format'
import { REGION_TEXT, weeksAgo } from './text'

// The daily forecasts started on 25 December 2026, for the day after.
const LAST_DAY_BEFORE_START = '2026-12-25'

export function Accuracy({ region, performance }: { region: string; performance: Performance }) {
  const { error_share: ours, simple_error_share: simple, last_week: week } = performance
  const rule = weeksAgo(performance.simple_weeks_back)
  const better = Math.round((1 - ours / simple) * 100)
  const longest = Math.max(ours, simple)

  return (
    <section className="band" id="accuracy">
      <h2>Lately, the forecast was off by {percent(ours)} on average</h2>
      <div className="card accuracy">
        <div className="columns">
          <p>
            From {longDay(performance.first_day)} to {longDay(performance.last_day)}, the error was{' '}
            {better >= 0 ? `${better}% smaller` : `${-better}% larger`} than with a simple rule: take the value from the{' '}
            {rule}. {REGION_TEXT[region].note}
          </p>
          <div className="errors">
            <Error name="GridCast" share={ours} longest={longest} />
            <Error name={rule[0].toUpperCase() + rule.slice(1)} share={simple} longest={longest} simple />
            <p className="hint">Average error. Shorter is better.</p>
          </div>
        </div>
        <LastWeek hours={week} />
        {week[0].time.slice(0, 10) <= LAST_DAY_BEFORE_START && (
          <p className="hint">
            Forecasts for days up to {longDay(LAST_DAY_BEFORE_START)} 2026 were calculated later, with only what was
            known at 10:00 on the day before.
          </p>
        )}
      </div>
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

const [TOP, BOTTOM, LEFT, RIGHT, HEIGHT] = [14, 56, 58, 8, 340]

function LastWeek({ hours }: { hours: KnownHour[] }) {
  const [frame, width] = useWidth()
  const [chosen, setChosen] = useState<number | null>(null)
  const ticks = axis(hours.flatMap((hour) => [hour.forecast_mwh, hour.demand_mwh ?? hour.forecast_mwh]))
  const [low, high] = [ticks[0], ticks[ticks.length - 1]]
  const step = (width - LEFT - RIGHT) / hours.length
  const x = (index: number) => LEFT + (index + 0.5) * step
  const y = (value: number) => TOP + ((high - value) / (high - low)) * (HEIGHT - TOP - BOTTOM)
  const line = (read: (hour: KnownHour) => number | null) =>
    curveWithGaps(
      hours.map((hour, index): Point | null => {
        const value = read(hour)
        return value === null ? null : [x(index), y(value)]
      }),
    )
  const days = [...new Set(hours.map((hour) => hour.time.slice(0, 10)))].map((date) => ({
    date,
    // Days can have 23 or 25 hours, so the place comes from the hours themselves.
    first: hours.findIndex((hour) => hour.time.startsWith(date)),
    hours: hours.filter((hour) => hour.time.startsWith(date)),
  }))
  const hour = chosen === null ? null : hours[chosen]
  const follow = (event: PointerEvent<HTMLDivElement>) => {
    const place = event.clientX - event.currentTarget.getBoundingClientRect().left
    setChosen(Math.min(Math.max(Math.floor((place - LEFT) / step), 0), hours.length - 1))
  }

  return (
    <figure>
      <figcaption>
        <strong>The last week with known data</strong>
        <span className="key actual">What really happened</span>
        <span className="key ours">Our forecast, with what was known the day before</span>
      </figcaption>
      <div
        className="chart"
        ref={frame}
        style={{ height: HEIGHT }}
        onPointerMove={follow}
        onPointerDown={follow}
        onPointerLeave={() => setChosen(null)}
      >
        <svg width={width} height={HEIGHT} role="img" aria-label="Forecast and real use in the last week with known data">
          {ticks.map((tick) => (
            <g key={tick}>
              <line className="grid" x1={LEFT} x2={width - RIGHT} y1={y(tick)} y2={y(tick)} />
              <text x={LEFT - 12} y={y(tick) + 5} textAnchor="end">
                {number(tick)}
              </text>
            </g>
          ))}
          {days.map(({ date, first, hours: own }) => {
            const middle = LEFT + (first + own.length / 2) * step
            return (
              <g key={date}>
                {first > 0 && <line className="grid" x1={LEFT + first * step} x2={LEFT + first * step} y1={TOP} y2={HEIGHT - 8} />}
                <text className="day" x={middle} y={HEIGHT - 30} textAnchor="middle">
                  {day(date, { weekday: 'short', ...(width < 620 ? {} : { day: 'numeric' }) })}
                </text>
                <text x={middle} y={HEIGHT - 10} textAnchor="middle">
                  {dayError(own)}
                </text>
              </g>
            )
          })}
          <path className="actual" d={line((known) => known.demand_mwh)} />
          <path className="ours" d={line((known) => known.forecast_mwh)} />
          {hour && chosen !== null && (
            <>
              <line className="cursor" x1={x(chosen)} x2={x(chosen)} y1={TOP} y2={y(low)} />
              {hour.demand_mwh !== null && <circle className="actual" cx={x(chosen)} cy={y(hour.demand_mwh)} r="5" />}
              <circle className="ours" cx={x(chosen)} cy={y(hour.forecast_mwh)} r="5" />
            </>
          )}
        </svg>
        {hour && chosen !== null && (
          <div className="tip" style={{ left: Math.min(Math.max(x(chosen), 116), width - 116) }}>
            <p>
              {day(hour.time, { weekday: 'short', day: 'numeric' })}, {clock(hour.time)}
            </p>
            <p className="tip-value">{number(hour.forecast_mwh)} MWh forecast</p>
            <p>{hour.demand_mwh === null ? 'Real use is not known' : `${number(hour.demand_mwh)} MWh in reality`}</p>
          </div>
        )}
      </div>
      <p className="hint">Below each day: its average error.</p>
    </figure>
  )
}

function dayError(hours: KnownHour[]): string {
  const known = hours.flatMap(({ forecast_mwh, demand_mwh }) => (demand_mwh === null ? [] : [[forecast_mwh, demand_mwh]]))
  if (known.length === 0) return ''
  const error = average(known.map(([forecast, demand]) => Math.abs(forecast - demand)))
  return percent(error / average(known.map(([, demand]) => demand)))
}
