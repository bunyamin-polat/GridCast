import { useEffect, useState } from 'react'
import { Accuracy } from './Accuracy'
import { type Forecast, type Performance, readNextForecast, readPerformance, readRegions, type Region } from './api'
import { clock, fullDay, longDay } from './format'
import { HowItWorks } from './HowItWorks'
import { NextDay } from './NextDay'
import { REGION_TEXT } from './text'
import { WhatIf } from './WhatIf'

const FIRST_REGION = 'zurich'

type Data = { region: string; forecast: Forecast; isToday: boolean; performance: Performance | null }

export function App() {
  const [regions, setRegions] = useState<Region[]>([])
  // The region is part of the address, so a link can point to one of them.
  const [chosen, setChosen] = useState(() => window.location.hash.slice(1) || FIRST_REGION)
  const [data, setData] = useState<Data | null>(null)
  const [failed, setFailed] = useState(false)
  const region = regions.find(({ key }) => key === chosen) ?? regions[0]

  useEffect(() => {
    readRegions()
      .then((found) => setRegions(sortRegions(found.filter(({ key }) => key in REGION_TEXT))))
      .catch(() => setFailed(true))
    const follow = () => setChosen(window.location.hash.slice(1) || FIRST_REGION)
    window.addEventListener('hashchange', follow)
    return () => window.removeEventListener('hashchange', follow)
  }, [])

  useEffect(() => {
    if (!region) return
    let current = true
    Promise.all([
      readNextForecast(region),
      // Without known demand there is still a forecast to show.
      readPerformance(region.key).catch(() => null),
    ])
      .then(([next, performance]) => {
        if (!current) return
        setFailed(false)
        setData({ region: region.key, ...next, performance })
      })
      .catch(() => current && setFailed(true))
    return () => {
      current = false
    }
  }, [region])

  const ready = data !== null && data.region === region?.key

  return (
    <>
      <header>
        <div className="band">
        <a className="name" href={`#${region?.key ?? ''}`} onClick={() => window.scrollTo(0, 0)}>
          <img src="/icon.svg" alt="" width="26" height="26" />
          GridCast
        </a>
        {ready && (
          <p className={data.forecast.source === 'model' ? 'status' : 'status warning'}>
            <span>
              {data.forecast.source === 'model' ? 'Forecast' : 'Simple forecast,'} made{' '}
              {longDay(data.forecast.issued_at)} at {clock(data.forecast.issued_at)}
            </span>
            {data.forecast.source === 'model' && data.forecast.model_trained_at && (
              <span className="trained">Model trained {fullDay(data.forecast.model_trained_at)}</span>
            )}
          </p>
        )}
        <div className="regions" role="group" aria-label="Choose a place">
          {regions.map(({ key }) => (
            <button
              key={key}
              type="button"
              aria-pressed={key === region?.key}
              onClick={() => {
                window.location.hash = key
                setChosen(key)
                setFailed(false)
              }}
            >
              {REGION_TEXT[key].short}
            </button>
          ))}
        </div>
        </div>
      </header>
      <main aria-busy={!ready && !failed}>
        {failed ? (
          <section className="band message" role="alert">
            <h1>There is no forecast to show right now</h1>
            <p className="lead">The service may be starting or being updated. Please try again in a few minutes.</p>
          </section>
        ) : ready ? (
          <>
            <NextDay key={data.region} {...data} />
            {data.performance && <Accuracy region={data.region} performance={data.performance} />}
            {data.forecast.source === 'model' && (
              <WhatIf key={`${data.region} ${data.forecast.date}`} region={data.region} forecast={data.forecast} />
            )}
            <HowItWorks region={data.region} />
          </>
        ) : (
          <section className="band message">
            <p className="lead">Loading the forecast…</p>
          </section>
        )}
      </main>
      <footer className="band">
        <p>
          {region && REGION_TEXT[region.key].source} Weather by{' '}
          <a href="https://open-meteo.com/">Open-Meteo.com</a> (CC BY 4.0). GridCast is a personal project and not an
          official forecast.
        </p>
      </footer>
    </>
  )
}

const sortRegions = (regions: Region[]) =>
  regions.toSorted((a, b) => Number(b.key === FIRST_REGION) - Number(a.key === FIRST_REGION))
