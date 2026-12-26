import { type PointerEvent, useEffect, useState } from 'react'
import { type KnownHour, readHistory } from './api'
import { axis, curveWithGaps, type Point, useWidth } from './chart'
import { average, clock, day, longDay, number, percent } from './format'

type Length = 'week' | 'day'

/** What we forecast for a past week or day, next to what really happened. */
export function Past({ region, lastWeek }: { region: string; lastWeek: KnownHour[] }) {
  // The last week is already here. Older days follow, and the page works without them.
  const [hours, setHours] = useState(lastWeek)
  const [length, setLength] = useState<Length>('week')
  const [back, setBack] = useState(0) // 0 is the newest week or day

  useEffect(() => {
    let current = true
    readHistory(region)
      .then((history) => current && setHours(history.hours))
      .catch(() => undefined)
    return () => {
      current = false
    }
  }, [region])

  const days = splitDays(hours)
  const size = length === 'week' ? 7 : 1
  const pages = Math.ceil(days.length / size)
  // Counted from the newest day, so the oldest week can be shorter.
  const end = days.length - back * size
  const shown = days.slice(Math.max(end - size, 0), end)
  const [first, last] = [shown[0].date, shown[shown.length - 1].date]
  const title =
    first === last
      ? day(first, { weekday: 'long', day: 'numeric', month: 'long' })
      : `${longDay(first)} to ${longDay(last)}`

  return (
    <div className="past">
      <div className="picker">
        <h3 aria-live="polite">{title}</h3>
        <div className="switch" role="group" aria-label="Show a week or a day">
          {(['week', 'day'] as const).map((choice) => (
            <button
              key={choice}
              type="button"
              aria-pressed={choice === length}
              onClick={() => {
                setLength(choice)
                setBack(0)
              }}
            >
              {choice === 'week' ? 'Week' : 'Day'}
            </button>
          ))}
        </div>
        <div className="steps">
          <button type="button" aria-label={`Earlier ${length}`} disabled={back >= pages - 1} onClick={() => setBack(back + 1)}>
            ‹
          </button>
          <button type="button" aria-label={`Later ${length}`} disabled={back === 0} onClick={() => setBack(back - 1)}>
            ›
          </button>
        </div>
      </div>
      <Summary hours={shown.flatMap((one) => one.hours)} oneDay={shown.length === 1} />
      <PastChart key={`${length} ${first}`} hours={shown.flatMap((one) => one.hours)} />
      <p className="hint">
        {back === 0 && `${longDay(last)} is the newest day with known data. `}
        {calculatedLater(shown)}
      </p>
    </div>
  )
}

function Summary({ hours, oneDay }: { hours: KnownHour[]; oneDay: boolean }) {
  const known = withDemand(hours)
  if (known.length === 0) return <p>The real use is not known.</p>
  const total = (values: number[]) => number(values.reduce((sum, value) => sum + value, 0))
  const busiest = (read: (hour: (typeof known)[number]) => number) =>
    clock(known.reduce((best, hour) => (read(hour) > read(best) ? hour : best)).time)
  return (
    <dl className="totals">
      <div>
        <dt>What really happened</dt>
        <dd className="value">
          {total(known.map((hour) => hour.demand_mwh))} <small>MWh</small>
        </dd>
        {oneDay && <dd>busiest at {busiest((hour) => hour.demand_mwh)}</dd>}
      </div>
      <div>
        <dt>Our forecast</dt>
        <dd className="value">
          {total(known.map((hour) => hour.forecast_mwh))} <small>MWh</small>
        </dd>
        {oneDay && <dd>busiest at {busiest((hour) => hour.forecast_mwh)}</dd>}
      </div>
      <div>
        <dt>Average error per hour</dt>
        <dd className="value">{errorShare(hours)}</dd>
      </div>
    </dl>
  )
}

/** Some days have no forecast from the day before, so it was calculated afterwards. */
function calculatedLater(days: ReturnType<typeof splitDays>): string {
  const later = days.filter((one) => one.hours.some((hour) => hour.calculated_later)).map((one) => longDay(one.date))
  if (later.length === 0) return ''
  const which =
    later.length === days.length
      ? 'These forecasts were'
      : `The forecast for ${new Intl.ListFormat('en-GB').format(later)} was`
  return `${which} calculated later, with only what was known at 10:00 on the day before.`
}

const withDemand = (hours: KnownHour[]) =>
  hours.flatMap((hour) => (hour.demand_mwh === null ? [] : [{ ...hour, demand_mwh: hour.demand_mwh }]))

function errorShare(hours: KnownHour[]): string {
  const known = withDemand(hours)
  if (known.length === 0) return ''
  const error = average(known.map((hour) => Math.abs(hour.forecast_mwh - hour.demand_mwh)))
  return percent(error / average(known.map((hour) => hour.demand_mwh)))
}

/** Days can have 23 or 25 hours, so their place comes from the hours themselves. */
const splitDays = (hours: KnownHour[]) =>
  [...new Set(hours.map((hour) => hour.time.slice(0, 10)))].map((date) => ({
    date,
    first: hours.findIndex((hour) => hour.time.startsWith(date)),
    hours: hours.filter((hour) => hour.time.startsWith(date)),
  }))

const [TOP, BOTTOM, LEFT, RIGHT, HEIGHT] = [14, 56, 58, 8, 340]

function PastChart({ hours }: { hours: KnownHour[] }) {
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
  const days = splitDays(hours)
  const oneDay = days.length === 1
  const every = width < 620 ? 6 : 3
  const hour = chosen === null ? null : hours[chosen]
  const follow = (event: PointerEvent<HTMLDivElement>) => {
    const place = event.clientX - event.currentTarget.getBoundingClientRect().left
    setChosen(Math.min(Math.max(Math.floor((place - LEFT) / step), 0), hours.length - 1))
  }

  return (
    <figure>
      <figcaption>
        <strong>MWh per hour</strong>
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
        <svg width={width} height={HEIGHT} role="img" aria-label="Forecast and real use for each hour">
          {ticks.map((tick) => (
            <g key={tick}>
              <line className="grid" x1={LEFT} x2={width - RIGHT} y1={y(tick)} y2={y(tick)} />
              <text x={LEFT - 12} y={y(tick) + 5} textAnchor="end">
                {number(tick)}
              </text>
            </g>
          ))}
          {oneDay &&
            hours.map(({ time }, index) =>
              Number(time.slice(11, 13)) % every === 0 ? (
                <text key={time} x={x(index)} y={HEIGHT - 30} textAnchor="middle">
                  {clock(time)}
                </text>
              ) : null,
            )}
          {!oneDay &&
            days.map(({ date, first, hours: own }) => {
            const middle = LEFT + (first + own.length / 2) * step
            return (
              <g key={date}>
                {first > 0 && <line className="grid" x1={LEFT + first * step} x2={LEFT + first * step} y1={TOP} y2={HEIGHT - 8} />}
                <text className="day" x={middle} y={HEIGHT - 30} textAnchor="middle">
                  {day(date, { weekday: 'short', ...(width < 620 ? {} : { day: 'numeric' }) })}
                </text>
                <text x={middle} y={HEIGHT - 10} textAnchor="middle">
                  {errorShare(own)}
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
      {!oneDay && <p className="hint">Below each day: its average error.</p>}
    </figure>
  )
}
