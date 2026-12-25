import { useEffect, useState } from 'react'
import { askScenario, type Forecast, type Scenario } from './api'
import { average, number, percent } from './format'
import { REGION_TEXT } from './text'

const LIMIT = 10
const WAIT_MS = 150 // while the slider moves, only ask for the place where it stops

type Props = { region: string; forecast: Forecast }

export function WhatIf({ region, forecast }: Props) {
  const [change, setChange] = useState(-5)
  const [answers, setAnswers] = useState<Record<number, Scenario>>({})
  const [failed, setFailed] = useState(false)
  const known = change in answers

  useEffect(() => {
    if (known) return
    const stop = new AbortController()
    const timer = setTimeout(() => {
      askScenario(region, forecast.date, change, stop.signal)
        .then((answer) => {
          setFailed(false)
          setAnswers((before) => ({ ...before, [change]: answer }))
        })
        .catch(() => {
          if (!stop.signal.aborted) setFailed(true)
        })
    }, WAIT_MS)
    return () => {
      clearTimeout(timer)
      stop.abort()
    }
  }, [region, forecast.date, change, known])

  const temperatures = forecast.hours.flatMap((hour) => hour.temperature_c ?? [])
  const label = change === 0 ? 'As forecast' : `${Math.abs(change)} °C ${change < 0 ? 'colder' : 'warmer'}`
  const answer = answers[change]
  const changes = answer?.hours.map((hour) => hour.scenario_mwh - hour.forecast_mwh)

  return (
    <section className="what-if">
      <div className="band">
        <div className="question">
          <h2>What if the weather were different?</h2>
          <p>
            {temperatures.length > 0 && `The forecast is about ${Math.round(average(temperatures))} °C on average. `}
            Move the slider and ask the model again.
          </p>
          <div>
            <label htmlFor="temperature">{label}</label>
            <input
              id="temperature"
              type="range"
              min={-LIMIT}
              max={LIMIT}
              step={1}
              value={change}
              aria-valuetext={label}
              onChange={(event) => setChange(Number(event.target.value))}
            />
            <div className="ends" aria-hidden="true">
              <span>{LIMIT} °C colder</span>
              <span>As forecast</span>
              <span>{LIMIT} °C warmer</span>
            </div>
          </div>
        </div>
        <div className="answer">
          <p className="effect" aria-live="polite">
            {failed ? 'The model cannot answer right now. Please try again later.' : describe(region, answer, change)}
          </p>
          {changes && <Changes changes={changes} usual={average(forecast.hours.map((hour) => hour.forecast_mwh))} />}
        </div>
      </div>
    </section>
  )
}

function describe(region: string, answer: Scenario | undefined, change: number): string {
  if (!answer) return 'Asking the model…'
  if (change === 0) return 'Nothing changes. Move the slider to see what the weather does.'
  const effect = answer.average_change_mwh
  const share = Math.abs(effect) / average(answer.hours.map((hour) => hour.forecast_mwh))
  const [word, sign] = effect > 0 ? ['more', 'plus'] : ['less', 'minus']
  return `${REGION_TEXT[region].whole} would use about ${number(Math.abs(effect))} MWh ${word} in an average hour, ${sign} ${percent(share)}.`
}

/** Bars above the line mean more, below it less. The scale stays the same while the slider moves. */
function Changes({ changes, usual }: { changes: number[]; usual: number }) {
  const full = usual * 0.25
  return (
    <div>
      <div
        className="changes"
        role="img"
        aria-label={`Change in each hour, on average ${number(average(changes))} megawatt hours`}
        style={{ gridTemplateColumns: `repeat(${changes.length}, minmax(0, 1fr))` }}
      >
        <span className="more">Uses more</span>
        <span className="less">Uses less</span>
        <div className="zero" />
        {changes.map((change, index) => {
          const height = Math.min(Math.abs(change) / full, 1) * 42
          return (
            <div key={index}>
              <span style={{ height: `${height}%`, top: `${change > 0 ? 50 - height : 50}%` }} />
            </div>
          )
        })}
      </div>
      <div className="ends" aria-hidden="true">
        <span>00:00</span>
        <span>Change in each hour</span>
        <span>23:00</span>
      </div>
    </div>
  )
}
