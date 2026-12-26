// Words that are different for each region. A new region needs an entry here.

type RegionText = {
  short: string
  whole: string
  weatherIn: string
  collect: string
  model: string
  test: string
  source: string
  note?: string
}

export const REGION_TEXT: Record<string, RegionText> = {
  zurich: {
    short: 'Zurich',
    whole: 'The city',
    weatherIn: 'in Zurich',
    collect:
      'Past use from ewz, the electricity company of the city, and a weather forecast. The data on past use is about a week late, so the model works without the newest days.',
    model: 'The model is XGBoost.',
    test: 'Its average error was 8.0 MWh per hour, or 2.6%. The simple forecast had 6.0%.',
    source: 'Electricity data by ewz and the city of Zurich (CC0).',
    note: 'This is a short period. In the test from January to November 2026, the error was 56% smaller.',
  },
  new_york: {
    short: 'New York State',
    whole: 'The state',
    weatherIn: 'in New York City',
    collect:
      'Past use from NYISO, the operator of the state’s grid, and weather forecasts for all 11 zones of that grid.',
    model:
      'The model has two steps: a linear model learns how much each degree matters, and XGBoost learns the rest.',
    test: 'Its average error was 688 MWh per hour, or 4.0%. The simple forecast had 9.5%.',
    source: 'Electricity data by the New York Independent System Operator (NYISO).',
  },
}

export const weeksAgo = (weeks: number) =>
  weeks === 1 ? 'same hour last week' : weeks === 2 ? 'same hour two weeks ago' : `same hour ${weeks} weeks ago`

/** Compare a day with an average day. Below 2% nobody would notice a difference. */
export function compareDay(mean: number, usual: number): string {
  const difference = Math.round((mean / usual - 1) * 100)
  if (Math.abs(difference) < 2) {
    return 'The day as a whole will be about as busy as an average day of the last three weeks.'
  }
  const [word, direction] = difference < 0 ? ['quiet', 'less'] : ['busy', 'more']
  return `The day as a whole will be ${word}: about ${Math.abs(difference)}% ${direction} than an average day of the last three weeks.`
}
