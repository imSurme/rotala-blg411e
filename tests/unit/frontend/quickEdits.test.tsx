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

  it('is in Turkish when the traveler chose Turkish (NFR-31)', () => {
    chooseLanguage('tr')

    expect(texts()).toEqual([
      'En fazla 5 dakika yürüyeyim',
      'Müze olmasın',
      'Bütçeyi 12000 TL yap',
    ])
  })
})
