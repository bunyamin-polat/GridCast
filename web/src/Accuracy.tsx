import type { Performance } from './api'
import { longDay, percent } from './format'
import { Past } from './Past'
import { REGION_TEXT, weeksAgo } from './text'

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
        <Past key={region} region={region} lastWeek={week} />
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
