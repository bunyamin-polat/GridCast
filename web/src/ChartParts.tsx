import { type Chart, isLabelled, LEFT, RIGHT } from './chart'
import { clock, number } from './format'

/** The horizontal lines and their numbers. */
export function Grid({ chart: { ticks, width, y } }: { chart: Chart }) {
  return ticks.map((tick) => (
    <g key={tick}>
      <line className="grid" x1={LEFT} x2={width - RIGHT} y1={y(tick)} y2={y(tick)} />
      <text x={LEFT - 12} y={y(tick) + 5} textAnchor="end">
        {number(tick)}
      </text>
    </g>
  ))
}

/** The times below the chart. */
export function HourLabels({ chart, times, y }: { chart: Chart; times: string[]; y: number }) {
  return times.map((time, index) =>
    isLabelled(time, chart) ? (
      <text key={time} x={chart.x(index)} y={y} textAnchor="middle">
        {clock(time)}
      </text>
    ) : null,
  )
}
