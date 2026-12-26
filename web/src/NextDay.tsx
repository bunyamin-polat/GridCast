import { useState } from 'react'
import type { Forecast, KnownHour, Performance } from './api'
import { band, type Chart, curve, isLabelled, LEFT, type Point, RIGHT, useChart } from './chart'
import { Grid, HourLabels } from './ChartParts'
import { average, clock, day, longDay, nextClock, number, percent } from './format'
import { compareDay, REGION_TEXT } from './text'

type Props = { region: string; forecast: Forecast; isToday: boolean; performance: Performance | null }

export function NextDay({ region, forecast, isToday, performance }: Props) {
  const text = REGION_TEXT[region]
  const values = forecast.hours.map((hour) => hour.forecast_mwh)
  const peak = values.indexOf(Math.max(...values))
  const quiet = values.indexOf(Math.min(...values))
  const mean = average(values)
  const temperatures = forecast.hours.flatMap((hour) => hour.temperature_c ?? [])
  const date = day(forecast.date, { weekday: 'long', day: 'numeric', month: 'long' })

  return (
    <section className="next-day" id="forecast">
      <div className="band">
        <div className="opening">
          <p className="when">
            {isToday ? 'Today' : 'Tomorrow'}, {date}
          </p>
          <h1>
            {text.short} will use the most electricity at {clock(forecast.hours[peak].time)}
          </h1>
          {performance && <p className="lead">{compareDay(mean, performance.recent_average_mwh)}</p>}
          {forecast.source === 'fallback' && (
            <p className="lead">The model could not run, so this is simply what was used some weeks ago.</p>
          )}
        </div>

        <DayChart place={text.weatherIn} forecast={forecast} peak={peak} week={performance?.last_week ?? []} />

        <dl className="facts">
          <Fact name="Whole day" value={number(mean * values.length)} unit="MWh">
            {number(mean)} MWh in an average hour
          </Fact>
          <Fact name="Quietest hour" value={number(values[quiet])} unit="MWh">
            {clock(forecast.hours[quiet].time)} to {nextClock(forecast.hours[quiet].time)}
          </Fact>
          {temperatures.length > 0 && (
            <Fact
              name="Weather forecast"
              value={`${Math.round(Math.min(...temperatures))} to ${Math.round(Math.max(...temperatures))}`}
              unit="°C"
            >
              {text.weatherIn}
            </Fact>
          )}
          {performance && (
            <Fact name="Usual error" value={`± ${number(performance.error_mwh)}`} unit="MWh">
              {percent(performance.error_share)} on average lately
            </Fact>
          )}
        </dl>
        <p className="hint">1 MWh is 1,000 kWh, the unit on an electricity bill.</p>
      </div>
    </section>
  )
}

function Fact(props: { name: string; value: string; unit: string; children: React.ReactNode }) {
  return (
    <div>
      <dt>{props.name}</dt>
      <dd className="value">
        {props.value} <small>{props.unit}</small>
      </dd>
      <dd>{props.children}</dd>
    </div>
  )
}

/** Average real use at each hour of the last known week. Null when an hour is not known. */
function usualDay(week: KnownHour[], forecast: Forecast): number[] | null {
  const usual = forecast.hours.map(({ time }) => {
    const known = week.flatMap((hour) => (clock(hour.time) === clock(time) ? (hour.demand_mwh ?? []) : []))
    return known.length ? average(known) : null
  })
  return usual.every((value) => value !== null) ? usual : null
}

/** The lowest and the highest likely use of each hour. Null when one of them is not known. */
function likelyRange({ hours }: Forecast): [number[], number[]] | null {
  const low = hours.flatMap((hour) => hour.low_mwh ?? [])
  const high = hours.flatMap((hour) => hour.high_mwh ?? [])
  return low.length === hours.length && high.length === hours.length ? [low, high] : null
}

const SIZE = { height: 420, top: 96, bottom: 34 }

type DayChartProps = { place: string; forecast: Forecast; peak: number; week: KnownHour[] }

function DayChart({ place, forecast, peak, week }: DayChartProps) {
  const [chosen, setChosen] = useState<number | null>(null)
  const { hours } = forecast
  const usual = usualDay(week, forecast)
  const values = hours.map((hour) => hour.forecast_mwh)
  const range = likelyRange(forecast)
  const chart = useChart(hours.length, [...values, ...(usual ?? []), ...(range?.flat() ?? [])], SIZE)
  const { frame, width, height, floor, x, y } = chart
  const points = (list: number[]) => list.map((value, index): Point => [x(index), y(value)])
  const line = curve(points(values))
  const at = chosen ?? peak
  const hour = hours[at]
  const difference = usual && Math.round((values[at] / usual[at] - 1) * 100)

  return (
    <figure className="panel">
      <figcaption>
        <strong>Electricity use per hour, in MWh</strong>
        <span className="key ours">Forecast</span>
        {range && <span className="key range">Likely range, true 8 out of 10 times</span>}
        {usual && (
          <span className="key usual">
            Average day, {longDay(week[0].time)} to {longDay(week[week.length - 1].time)}
          </span>
        )}
      </figcaption>
      <div className="chart" ref={frame} style={{ height }} onMouseLeave={() => setChosen(null)}>
        <svg width={width} height={height} aria-hidden="true">
          <defs>
            <linearGradient id="glow" x1="0" y1="0" x2="0" y2="1">
              <stop offset="0" stopColor="#5aa5ff" stopOpacity="0.42" />
              <stop offset="1" stopColor="#5aa5ff" stopOpacity="0" />
            </linearGradient>
          </defs>
          <Grid chart={chart} />
          <HourLabels chart={chart} times={hours.map((one) => one.time)} y={height - 8} />
          {/* Without a range, the light goes all the way down. */}
          {!range && <path className="area" d={`${line}L${x(hours.length - 1)} ${floor}L${x(0)} ${floor}Z`} />}
          {range && <path className="range" d={band(points(range[0]), points(range[1]))} />}
          {usual && <path className="usual" d={curve(points(usual))} />}
          <path className="ours" d={line} />
          <line className="cursor" x1={x(at)} x2={x(at)} y1={SIZE.top - 14} y2={floor} />
          <circle className="peak" cx={x(peak)} cy={y(values[peak])} r="6" />
          {at !== peak && <circle className="here" cx={x(at)} cy={y(values[at])} r="6" />}
        </svg>
        <div
          className={at === peak ? 'tip peak' : 'tip'}
          aria-live="polite"
          style={{ left: Math.min(Math.max(x(at), 116), width - 116) }}
        >
          <p>
            <span>
              {clock(hour.time)} to {nextClock(hour.time)}
            </span>
            {at === peak && <b>Peak</b>}
          </p>
          <p className="tip-value">{number(values[at])} MWh</p>
          {range && (
            <p>
              likely {number(range[0][at])} to {number(range[1][at])}
            </p>
          )}
          <p>
            {difference !== null && `${difference > 0 ? '+' : difference < 0 ? '−' : ''}${Math.abs(difference)}% to average`}
            {hour.temperature_c !== null && `${difference === null ? '' : ', '}${Math.round(hour.temperature_c)} °C`}
          </p>
        </div>
        <div
          className="hours"
          role="group"
          aria-label="Electricity use for each hour. Choose an hour to read its value."
          style={{ left: LEFT, right: RIGHT, top: SIZE.top - 14, bottom: 0 }}
        >
          {hours.map(({ time }, index) => (
            <button
              key={time}
              type="button"
              aria-pressed={index === at}
              aria-label={`${clock(time)}, ${number(values[index])} megawatt hours`}
              onClick={() => setChosen(index)}
              onMouseEnter={() => setChosen(index)}
              onFocus={() => setChosen(index)}
            />
          ))}
        </div>
      </div>
      <Temperatures hours={hours} chart={chart} />
      {hours.some((hour) => hour.temperature_c !== null) && (
        <p className="hint">
          Temperature {place}, forecast about two days earlier by the American weather service NOAA (GFS
          model), through <a href="https://open-meteo.com/">Open-Meteo</a>. Our forecast uses the same values.
        </p>
      )}
    </figure>
  )
}

function Temperatures({ hours, chart }: { hours: Forecast['hours']; chart: Chart }) {
  const { width, x } = chart
  const known = hours.flatMap((hour, index) => (hour.temperature_c === null ? [] : [[index, hour.temperature_c]]))
  if (known.length < 2) return null
  const degrees = known.map(([, value]) => value)
  const [low, high] = [Math.min(...degrees), Math.max(...degrees)]
  const y = (value: number) => 28 + ((high - value) / (high - low || 1)) * 24
  return (
    <svg className="temperatures" width={width} height="64" role="img" aria-label="Temperature forecast for each hour">
      <text x={LEFT - 12} y="45" textAnchor="end">
        °C
      </text>
      <path className="warmth" d={curve(known.map(([index, value]): Point => [x(index), y(value)]))} />
      {known.map(([index, value]) =>
        isLabelled(hours[index].time, chart) ? (
          <g key={index}>
            <circle className="warmth" cx={x(index)} cy={y(value)} r="3" />
            <text x={x(index)} y={y(value) - 10} textAnchor="middle">
              {Math.round(value)}°
            </text>
          </g>
        ) : null,
      )}
    </svg>
  )
}
