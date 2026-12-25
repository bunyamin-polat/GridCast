import { expect, test } from 'vitest'
import { axis, curve, curveWithGaps } from './chart'

test('the axis has round values and covers the data', () => {
  expect(axis([210, 297])).toEqual([200, 250, 300])
  expect(axis([14_909, 18_489])).toEqual([14_000, 15_000, 16_000, 17_000, 18_000, 19_000])
  expect(axis([5, 5]).length).toBeGreaterThan(1)
})

test('the line goes through every point and is flat at a peak', () => {
  expect(curve([[0, 10], [3, 4], [6, 10]])).toBe('M0.0 10.0C1.0 8.0 2.0 4.0 3.0 4.0C4.0 4.0 5.0 8.0 6.0 10.0')
})

test('a missing hour leaves a gap', () => {
  expect(curveWithGaps([[0, 1], [1, 1], null, [3, 1], [4, 1]]).match(/M/g)).toHaveLength(2)
})
