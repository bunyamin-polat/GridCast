import { REGION_TEXT } from './text'

const CODE = 'https://github.com/bunyamin-polat/GridCast'

export function HowItWorks({ region }: { region: string }) {
  const text = REGION_TEXT[region]
  return (
    <section className="how">
      <div className="band">
        <h2>How a forecast is made</h2>
        <ol>
          <li>
            <h3>Collect</h3>
            <p>{text.collect}</p>
          </li>
          <li>
            <h3>Forecast</h3>
            <p>
              At 10:00, the model combines past use, the weather forecast and the calendar. It never sees anything that is
              not known at that moment.
            </p>
          </li>
          <li>
            <h3>Check</h3>
            <p>
              Every day, old forecasts are compared with what really happened. If something looks wrong, an alert is sent.
            </p>
          </li>
          <li>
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
              XGBoost, tested once on January to November 2026, a period it had never seen. {text.test} MLflow keeps the
              models, Prefect runs the jobs, FastAPI serves this page, and Grafana watches all of it.
            </p>
          </div>
          <p className="links">
            <a href={CODE}>Code and decisions on GitHub</a>
            <a href={`${CODE}/blob/main/notebooks/02_results.ipynb`}>Test results in detail</a>
            <a href="/docs">Use the API yourself</a>
          </p>
        </div>
      </div>
    </section>
  )
}
