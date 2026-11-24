/** Reading the API's 422 body into per-field messages (Q-47 format). Tests FR-20. */
import { describe, expect, it } from 'vitest'

import { fieldErrorsFrom422 } from '@/api/fieldErrors'

describe('fieldErrorsFrom422', () => {
  it('maps each body field to its message', () => {
    expect(
      fieldErrorsFrom422({
        detail: [
          { type: 'too_short', loc: ['body', 'interests'], msg: 'Choose at least one interest' },
          { type: 'value_error', loc: ['body', 'day_count'], msg: 'Choose between 1 and 7 days' },
        ],
      }),
    ).toEqual({
      interests: 'Choose at least one interest',
      day_count: 'Choose between 1 and 7 days',
    })
  })

  it('uses the top-level field for a nested location and keeps the first message', () => {
    expect(
      fieldErrorsFrom422({
        detail: [
          { type: 'value_error', loc: ['body', 'accommodation', 'location'], msg: 'The accommodation must be in Istanbul' },
          { type: 'value_error', loc: ['body', 'accommodation', 'name'], msg: 'Too long' },
        ],
      }),
    ).toEqual({ accommodation: 'The accommodation must be in Istanbul' })
  })

  it('ignores errors that are not about a body field and bodies of another shape', () => {
    expect(fieldErrorsFrom422({ detail: [{ type: 'x', loc: ['query', 'page'], msg: 'Bad' }] })).toEqual({})
    expect(fieldErrorsFrom422({ detail: 'Not authenticated' })).toEqual({})
    expect(fieldErrorsFrom422(null)).toEqual({})
  })
})
