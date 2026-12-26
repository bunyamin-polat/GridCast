import { REGION_TEXT } from './text'

const CODE = 'https://github.com/bunyamin-polat/GridCast'

const Icon = ({ d }: { d: string }) => (
  <svg className="icon" viewBox="0 0 24 24" width="28" height="28" aria-hidden="true">
    <path d={d} />
  </svg>
)

export function HowItWorks({ region }: { region: string }) {
  const text = REGION_TEXT[region]
  return (
    <section className="how" id="how">
      <div className="band">
        <h2>How a forecast is made</h2>
        <ol>
          <li>
            <Icon d="M4 6c0-4 16-4 16 0v12c0 4-16 4-16 0zM4 6c0 4 16 4 16 0M4 12c0 4 16 4 16 0" />
            <h3>Collect</h3>
            <p>{text.collect}</p>
          </li>
          <li>
            <Icon d="M3 20h18M4 15l5-5 4 3 7-8M15 5h5v5" />
            <h3>Forecast</h3>
            <p>
              At 10:00, the model combines past use, the weather forecast and the calendar. It never sees anything that is
              not known at that moment.
            </p>
          </li>
          <li>
            <Icon d="M12 3l8 3v6c0 5-4 8-8 9-4-1-8-4-8-9V6zM8.500 12l2.500 2.500 4.500-5" />
            <h3>Check</h3>
            <p>
              Every day, old forecasts are compared with what really happened. If something looks wrong, an alert is sent.
            </p>
          </li>
          <li>
            <Icon d="M20 12a8 8 0 1 1-2.500-5.800M20 3v5h-5" />
            <h3>Improve</h3>
            <p>
              Once a month, a newer model may compete with the current one. A person decides whether it takes over.
            </p>
          </li>
        </ol>
        <div className="engineers">
          <div>
            <h3>For engineers</h3>
            <p>
              {text.model} The first version was tested once on January to November 2026, a period it had never seen.{' '}
              {text.test} MLflow keeps the
              models, Prefect runs the jobs, FastAPI serves this page, and Grafana watches all of it.
            </p>
          </div>
          <p className="links">
            <a href={CODE}>Code and decisions on GitHub</a>
            <a href={`${CODE}/blob/main/notebooks/02_results.ipynb`}>What the model looks at</a>
            <a href="/docs">Use the API yourself</a>
          </p>
        </div>
      </div>
    </section>
  )
}
