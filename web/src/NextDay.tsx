import { useState } from 'react'
import type { Forecast, Performance } from './api'
import { average, clock, day, nextClock, number } from './format'
import { compareDay, REGION_TEXT } from './text'

type Props = { region: string; forecast: Forecast; isToday: boolean; performance: Performance | null }

export function NextDay({ region, forecast, isToday, performance }: Props) {
  const [chosen, setChosen] = useState<number | null>(null)
  const text = REGION_TEXT[region]
  const values = forecast.hours.map((hour) => hour.forecast_mwh)
  const peak = values.indexOf(Math.max(...values))
  const quiet = values.indexOf(Math.min(...values))
  const at = chosen ?? peak
  const mean = average(values)
  const temperatures = forecast.hours.flatMap((hour) => hour.temperature_c ?? [])
  const date = day(forecast.date, { weekday: 'long', day: 'numeric', month: 'long' })

  return (
    <section className="band next-day">
      <div className="opening">
        <div className="claim">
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
        <div className={at === peak ? 'readout peak' : 'readout'} aria-live="polite">
          <p className="readout-time">
            {clock(forecast.hours[at].time)} to {nextClock(forecast.hours[at].time)}
          </p>
          <p className="readout-value">{number(values[at])} MWh</p>
          {performance && <p>Lately off by about {number(performance.error_mwh)} MWh</p>}
        </div>
      </div>

      <div>
        <div
          className="bars"
          role="group"
          aria-label="Electricity use for each hour. Choose an hour to read its value."
          style={{ gridTemplateColumns: `repeat(${values.length}, minmax(0, 1fr))` }}
        >
          {values.map((value, index) => (
            <button
              key={forecast.hours[index].time}
              type="button"
              className={index === peak ? 'peak' : undefined}
              aria-pressed={index === at}
              aria-label={`${clock(forecast.hours[index].time)}, ${number(value)} megawatt hours`}
              onClick={() => setChosen(index)}
              onMouseEnter={() => setChosen(index)}
              onFocus={() => setChosen(index)}
            >
              <span style={{ height: `${(value / values[peak]) * 100}%` }} />
            </button>
          ))}
        </div>
        <div
          className="ticks"
          aria-hidden="true"
          style={{ gridTemplateColumns: `repeat(${values.length}, minmax(0, 1fr))` }}
        >
          {forecast.hours.map((hour) => {
            const start = Number(hour.time.slice(11, 13))
            return (
              <span key={hour.time} className={start % 6 ? 'wide-only' : undefined}>
                {start % 3 === 0 && clock(hour.time)}
              </span>
            )
          })}
        </div>
      </div>

      <dl className="facts">
        <div>
          <dt>Quietest hour</dt>
          <dd className="value">{number(values[quiet])} MWh</dd>
          <dd>at {clock(forecast.hours[quiet].time)}</dd>
        </div>
        <div>
          <dt>Whole day</dt>
          <dd className="value">{number(mean * values.length)} MWh</dd>
          <dd>{number(mean)} MWh in an average hour</dd>
        </div>
        {temperatures.length > 0 && (
          <div>
            <dt>Weather forecast</dt>
            <dd className="value">
              {Math.round(Math.min(...temperatures))} to {Math.round(Math.max(...temperatures))} °C
            </dd>
            <dd>{text.weatherIn}</dd>
          </div>
        )}
      </dl>
      <p className="hint">1 MWh is 1,000 kWh, the unit on an electricity bill. Point at or tap a bar to read any hour.</p>
    </section>
  )
}
