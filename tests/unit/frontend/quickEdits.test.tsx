import { afterEach, describe, expect, it } from 'vitest'

import { chooseLanguage } from '@/i18n'
import { quickEdits } from '@/routes/quickEdits'

import { STORED } from './storedRoute'

const texts = (route = STORED) => quickEdits(route).map((edit) => edit.text)

afterEach(() => chooseLanguage('en'))

describe('quick edits fitted to the route', () => {
  it('suggests a smaller budget, a shorter walk and fewer of the most planned interest', () => {
    // 15,000 TL planned for 13,950 TL; longest walk 8 min; one museum, one palace (museum first).
    expect(texts()).toEqual(['Walk at most 5 minutes', 'No museums', 'Make the budget 12000 TL'])
  })

  it('never suggests the budget the route already has, and raises one the route goes over', () => {
    const over = { ...STORED, trip: { ...STORED.trip, budget_try: '8000.00' } }

    expect(texts(over)).toContain('Make the budget 14000 TL')
    expect(texts(over)).not.toContain('Make the budget 8000 TL')
  })

  it('caps a long walk at 10 minutes', () => {
    const route = structuredClone(STORED)
    route.route.days[0].stops[1].travel_minutes_from_previous = 18

    expect(texts(route)[0]).toBe('Walk at most 10 minutes')
  })

  it('asks for more of another category when the trip has one interest (Q-85)', () => {
    const one = { ...STORED, trip: { ...STORED.trip, interests: ['museum' as const] } }

    expect(texts(one)[1]).toBe('More parks')
  })

  // A quick edit must change the route on the screen; a button that would not is left out
  // (PO decision 19 Dec, #219 review).
  it('leaves the walking edit out when no walk is longer than the shortest limit', () => {
    const route = structuredClone(STORED)
    for (const day of route.route.days)
      for (const stop of day.stops)
        if (stop.travel_mode === 'walking') stop.travel_minutes_from_previous = 5

    expect(quickEdits(route).map((edit) => edit.id)).not.toContain('walking')
  })

  it('leaves the walking edit out when every leg is driven', () => {
    const route = structuredClone(STORED)
    for (const day of route.route.days)
      for (const stop of day.stops) if (stop.travel_mode) stop.travel_mode = 'driving'

    expect(quickEdits(route).map((edit) => edit.id)).not.toContain('walking')
  })

  it('leaves the budget out when the lower budget would be the same', () => {
    const tiny = structuredClone(STORED)
    tiny.trip.budget_try = '500.00'
    tiny.route.total_cost_try = '400.00'

    expect(quickEdits(tiny).map((edit) => edit.id)).not.toContain('budget')
  })

  it('never offers a higher budget for a route that fits (#219 re-review, Celil)', () => {
    // 300 TL is under the 500 TL floor of the lower budget: "make it 500" would raise it.
    const small = structuredClone(STORED)
    small.trip.budget_try = '300.00'
    small.route.total_cost_try = '250.00'

    expect(quickEdits(small).map((edit) => edit.id)).not.toContain('budget')
  })

  it("leaves \"fewer\" out when no visit is of the trip's interests", () => {
    const route = {
      ...STORED,
      trip: { ...STORED.trip, interests: ['park' as const, 'market' as const] },
    }

    expect(quickEdits(route).map((edit) => edit.id)).not.toContain('category')
  })

  it('is in Turkish when the traveler chose Turkish (NFR-31)', () => {
    chooseLanguage('tr')

    expect(texts()).toEqual([
      'En fazla 5 dakika yürüyeyim',
      'Müze olmasın',
      'Bütçeyi 12000 TL yap',
    ])
  })
})
