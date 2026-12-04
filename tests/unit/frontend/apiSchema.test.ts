// @vitest-environment node
/**
 * The frontend's API types are generated, never edited by hand (WBS-10.2, #99, R-05):
 * `frontend/src/api/schema.d.ts` must be what openapi-typescript makes from the committed
 * `frontend/src/api/openapi.json`, which a backend test keeps equal to the API's own schema.
 * Regenerate both with `npm run api-types` in `frontend/` (CONTRIBUTING §2). An option added to
 * openapi-typescript in that command must be added to the call below as well.
 */
import { readFileSync } from 'node:fs'
import { fileURLToPath } from 'node:url'

import openapiTS, { astToString, COMMENT_HEADER } from 'openapi-typescript'
import { describe, expect, it } from 'vitest'

const apiDir = fileURLToPath(new URL('../../../frontend/src/api/', import.meta.url))
const read = (name: string) => readFileSync(apiDir + name, 'utf8').replace(/\r\n/g, '\n')

describe('schema.d.ts', () => {
  it('is generated from the committed openapi.json', async () => {
    const generated = astToString(await openapiTS(JSON.parse(read('openapi.json'))))

    // The command writes the library's banner above the types.
    expect(
      read('schema.d.ts'),
      'schema.d.ts is out of date: run `npm run api-types` in frontend/ and commit both generated files',
    ).toBe(COMMENT_HEADER + generated)
  })
})
