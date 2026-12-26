import { type RefObject, useEffect, useRef, useState } from 'react'

export type Point = [x: number, y: number]

/** The width of an element, so a chart can be drawn at its real size and text keeps its shape. */
export function useWidth(): [RefObject<HTMLDivElement | null>, number] {
  const element = useRef<HTMLDivElement>(null)
  const [width, setWidth] = useState(960)
  useEffect(() => {
    if (!element.current || typeof ResizeObserver === 'undefined') return
    const observer = new ResizeObserver(([entry]) => setWidth(entry.contentRect.width))
    observer.observe(element.current)
    return () => observer.disconnect()
  }, [])
  return [element, width]
}

/** Space at the left for the numbers of the scale, and a little at the right. */
export const [LEFT, RIGHT] = [58, 8]

type Size = { height: number; top: number; bottom: number }

/** What all our charts share: one place per hour from left to right, and a scale around the values. */
export function useChart(count: number, values: number[], { height, top, bottom }: Size) {
  const [frame, width] = useWidth()
  const ticks = axis(values)
  const [low, high] = [ticks[0], ticks[ticks.length - 1]]
  const step = (width - LEFT - RIGHT) / count
  return {
    frame,
    width,
    height,
    ticks,
    step,
    /** On a small screen, there is only room for every sixth hour. */
    narrow: width < 620,
    floor: height - bottom,
    x: (index: number) => LEFT + (index + 0.5) * step,
    y: (value: number) => top + ((high - value) / (high - low)) * (height - top - bottom),
  }
}

export type Chart = ReturnType<typeof useChart>

/** Whether the time of this hour is written below the chart. */
export const isLabelled = (time: string, chart: Chart) => Number(time.slice(11, 13)) % (chart.narrow ? 6 : 3) === 0

/** Round axis values around the data, such as 200, 250 and 300. */
export function axis(values: number[], steps = 4): number[] {
  const [low, high] = [Math.min(...values), Math.max(...values)]
  const rough = (high - low || Math.abs(high) || 1) / steps
  const power = 10 ** Math.floor(Math.log10(rough))
  const step = ([1, 2, 5].find((nice) => nice * power >= rough) ?? 10) * power
  const first = Math.floor(low / step)
  const last = Math.ceil(high / step)
  return Array.from({ length: Math.max(last - first, 1) + 1 }, (_, index) => (first + index) * step)
}

/** A smooth line through all points. It never goes above or below the values next to it. */
export function curve(points: Point[]): string {
  if (points.length === 0) return ''
  const slopes = points.slice(1).map(([x, y], i) => (y - points[i][1]) / (x - points[i][0]))
  const tangent = (i: number) => {
    if (slopes.length === 0) return 0
    if (i === 0) return slopes[0]
    if (i === points.length - 1) return slopes[i - 1]
    const [before, after] = [slopes[i - 1], slopes[i]]
    return before * after <= 0 ? 0 : (2 * before * after) / (before + after)
  }
  const at = (x: number, y: number) => `${x.toFixed(1)} ${y.toFixed(1)}`
  return points.reduce((path, [x, y], i) => {
    if (i === 0) return `M${at(x, y)}`
    const [x0, y0] = points[i - 1]
    const third = (x - x0) / 3
    return `${path}C${at(x0 + third, y0 + tangent(i - 1) * third)} ${at(x - third, y - tangent(i) * third)} ${at(x, y)}`
  }, '')
}

/** The area between two lines. */
export const band = (first: Point[], second: Point[]) =>
  `${curve(first)}${curve(second.toReversed()).replace('M', 'L')}Z`

/** A smooth line for values with missing hours. Each missing hour leaves a gap in the line. */
export function curveWithGaps(points: (Point | null)[]): string {
  const parts: Point[][] = [[]]
  for (const point of points) {
    if (point) parts[parts.length - 1].push(point)
    else parts.push([])
  }
  return parts.map(curve).join('')
}
