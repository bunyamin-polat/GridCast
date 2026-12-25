import { useEffect, useState } from 'react'
import { askScenario, type Forecast, type Scenario } from './api'
import { axis, curve, type Point, useWidth } from './chart'
import { average, clock, number, percent } from './format'
import { REGION_TEXT } from './text'

const LIMIT = 10
const CHOICES = [-10, -5, 0, 5, 10]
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

  return (
    <section className="band" id="what-if">
      <h2>What if the weather were different?</h2>
      <div className="card what-if">
        <div className="question">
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
              onChange={(event) => setChange(Number(event.target.value))}
            />
            <div className="choices" role="group" aria-label="Quick choices">
              {CHOICES.map((choice) => (
                <button key={choice} type="button" aria-pressed={choice === change} onClick={() => setChange(choice)}>
                  {signed(choice)}°
                </button>
              ))}
            </div>
          </div>
          <div className="effect" aria-live="polite">
            {answer && !failed && change !== 0 && (
              <p className="big" aria-hidden="true">
                {signed(answer.average_change_mwh)} <small>MWh per hour</small>
              </p>
            )}
            <p>
              {failed ? 'The model cannot answer right now. Please try again later.' : describe(region, answer, change)}
            </p>
          </div>
        </div>
        <Compared forecast={forecast} answer={answer} label={label} />
      </div>
    </section>
  )
}

const signed = (value: number) => `${value > 0 ? '+' : value < 0 ? '−' : ''}${number(Math.abs(value))}`

function describe(region: string, answer: Scenario | undefined, change: number): string {
  if (!answer) return 'Asking the model…'
  if (change === 0) return 'Nothing changes. Move the slider to see what the weather does.'
  const effect = answer.average_change_mwh
  const share = Math.abs(effect) / average(answer.hours.map((hour) => hour.forecast_mwh))
  const [word, sign] = effect > 0 ? ['more', 'plus'] : ['less', 'minus']
  return `${REGION_TEXT[region].whole} would use about ${number(Math.abs(effect))} MWh ${word} in an average hour, ${sign} ${percent(share)}.`
}

const [TOP, BOTTOM, LEFT, RIGHT, HEIGHT] = [14, 32, 58, 8, 340]

/** The forecast and the changed day in one chart. The scale has room for both ends of the slider. */
function Compared({ forecast, answer, label }: { forecast: Forecast; answer: Scenario | undefined; label: string }) {
  const [frame, width] = useWidth()
  const usual = forecast.hours.map((hour) => hour.forecast_mwh)
  const changed = answer?.hours.map((hour) => hour.scenario_mwh) ?? usual
  const room = average(usual) * 0.1
  const ticks = axis([Math.min(...usual) - room, Math.max(...usual) + room, ...changed])
  const [low, high] = [ticks[0], ticks[ticks.length - 1]]
  const step = (width - LEFT - RIGHT) / usual.length
  const x = (index: number) => LEFT + (index + 0.5) * step
  const y = (value: number) => TOP + ((high - value) / (high - low)) * (HEIGHT - TOP - BOTTOM)
  const points = (list: number[]) => list.map((value, index): Point => [x(index), y(value)])
  const every = width < 620 ? 6 : 3
  const between = `${curve(points(changed))}${curve(points(usual).toReversed()).replace('M', 'L')}Z`

  return (
    <figure>
      <figcaption>
        <strong>MWh per hour</strong>
        <span className="key before">As forecast</span>
        {label !== 'As forecast' && <span className="key ours">{label}</span>}
      </figcaption>
      <div className="chart" ref={frame} style={{ height: HEIGHT }}>
        <svg width={width} height={HEIGHT} role="img" aria-label={`Electricity use as forecast, and ${label}`}>
          {ticks.map((tick) => (
            <g key={tick}>
              <line className="grid" x1={LEFT} x2={width - RIGHT} y1={y(tick)} y2={y(tick)} />
              <text x={LEFT - 12} y={y(tick) + 5} textAnchor="end">
                {number(tick)}
              </text>
            </g>
          ))}
          {forecast.hours.map(({ time }, index) =>
            Number(time.slice(11, 13)) % every === 0 ? (
              <text key={time} x={x(index)} y={HEIGHT - 8} textAnchor="middle">
                {clock(time)}
              </text>
            ) : null,
          )}
          <path className="between" d={between} />
          <path className="ours" d={curve(points(changed))} />
          <path className="before" d={curve(points(usual))} />
        </svg>
      </div>
    </figure>
  )
}
