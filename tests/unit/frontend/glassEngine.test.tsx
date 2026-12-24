/**
 * The first visit on Windows (NFR-21): the browser compiles the glass's shaders for seconds, and the
 * page must stay usable meanwhile. A fake WebGL 2 context stands in for the graphics card: it notes
 * every question a real one answers only when the compiler is done. The look itself is checked in
 * tests/e2e/glass.spec.ts.
 */
import { act, render, screen } from '@testing-library/react'
import { afterEach, beforeEach, expect, it, vi } from 'vitest'

const COMPLETION_STATUS = 0x91b1
/** Values the code compares with an answer; every other constant only has to be a number. */
const CONSTANTS: Record<string, number> = {
  LINK_STATUS: 0x8b82,
  FRAMEBUFFER_COMPLETE: 0x8cd5,
  SYNC_STATUS: 0x9114,
  SIGNALED: 0x9119,
}
/** What a browser answers only once the GPU has caught up. */
const WAITS =
  /^(getShaderParameter|get\w+InfoLog|get(Uniform|Attrib)Location|getError|checkFramebufferStatus|readPixels|finish)$/

/** The graphics card: the test says how far its compiler is, and reads what it was asked. */
const gpu = {
  /** Chrome, Edge and Safari tell how far they are through an extension; Firefox has only fences. */
  parallel: true,
  compiled: false,
  links: true,
  lost: false,
  contexts: 0,
  /** Questions that made the page wait for the compiler. */
  waited: [] as string[],
  /** Programs that Chrome does not keep for the next visit, which then waits for the glass again. */
  forgotten: 0,
  /** Fences made and not deleted again. */
  fences: 0,
}

/** An object that answers every method with `{}`, except those given. */
const fake = (own: Record<string, unknown>) =>
  new Proxy(own, {
    get: (target, name: string) => {
      if (name in target) return target[name]
      return /^[A-Z][A-Z0-9_]+$/.test(name) ? (CONSTANTS[name] ?? 1) : () => ({})
    },
  })

function webgl() {
  gpu.contexts++
  let extended = false
  const answers: Record<string, unknown> = {
    getExtension: (name: string) => {
      if (!gpu.parallel || name !== 'KHR_parallel_shader_compile') return null
      extended = true
      return { COMPLETION_STATUS_KHR: COMPLETION_STATUS }
    },
    // Measured in Chrome 159: linked with the extension on, a program is not written to the disk.
    linkProgram: () => void (gpu.forgotten += Number(extended)),
    isContextLost: () => gpu.lost,
    fenceSync: () => (gpu.lost ? null : (gpu.fences++, {})),
    deleteSync: () => void gpu.fences--,
    getSyncParameter: (fence: object | null) => {
      if (!fence) throw new TypeError('not a WebGLSync')
      return !gpu.lost && gpu.compiled ? CONSTANTS.SIGNALED : 0
    },
    checkFramebufferStatus: () => CONSTANTS.FRAMEBUFFER_COMPLETE,
    getShaderInfoLog: () => 'a compiler message',
    getProgramParameter: (_program: unknown, what: number) => {
      // By the extension's own rule a lost context says it is done, so that nobody asks forever.
      if (what === COMPLETION_STATUS) return gpu.compiled || gpu.lost
      if (!gpu.compiled) gpu.waited.push('getProgramParameter')
      return gpu.links && !gpu.lost
    },
  }
  return new Proxy(fake(answers), {
    get: (target, name: string) => {
      const value = target[name]
      if (!WAITS.test(name)) return value
      return (...args: unknown[]) => {
        if (!gpu.compiled) gpu.waited.push(name)
        return name === 'getShaderParameter' ? gpu.links : (value as (...a: unknown[]) => unknown)(...args)
      }
    },
  })
}

const canvas2d = (canvas: HTMLCanvasElement) =>
  fake({
    canvas,
    getTransform: () => ({ a: 1, b: 0, c: 0, d: 1, e: 0, f: 0 }),
    getImageData: (_x: number, _y: number, w: number, h: number) => ({
      data: new Uint8ClampedArray(w * h * 4).fill(255),
    }),
    measureText: () => ({ width: 10, fontBoundingBoxAscent: 8, fontBoundingBoxDescent: 2 }),
  })

/** What the browser has and JSDOM lacks; everything observed is on the screen. */
class Observer {
  private seen: (entries: { isIntersecting: boolean }[]) => void
  constructor(seen: (entries: { isIntersecting: boolean }[]) => void) {
    this.seen = seen
  }
  observe() {
    this.seen([{ isIntersecting: true }])
  }
  disconnect() {}
}

beforeEach(() => {
  Object.assign(gpu, { parallel: true, compiled: false, links: true, lost: false, contexts: 0, forgotten: 0, fences: 0 })
  gpu.waited = []
  vi.resetModules()
  vi.useFakeTimers()
  vi.stubGlobal('IntersectionObserver', Observer)
  vi.stubGlobal('ResizeObserver', Observer)
  vi.stubGlobal('matchMedia', () => ({ matches: false, addEventListener() {} }))
  vi.spyOn(HTMLElement.prototype, 'offsetWidth', 'get').mockReturnValue(200)
  vi.spyOn(HTMLElement.prototype, 'offsetHeight', 'get').mockReturnValue(48)
  vi.spyOn(HTMLCanvasElement.prototype, 'getContext').mockImplementation(function (
    this: HTMLCanvasElement,
    type: string,
  ) {
    return (type === '2d' ? canvas2d(this) : webgl()) as unknown as RenderingContext
  } as HTMLCanvasElement['getContext'])
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
  vi.resetModules()
})

const kit = () => import('../../../frontend/vendor/liquid-glass/engine')
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms))

/** A glass button and a sliding lens, as the pages have them. */
async function page() {
  const { GlassLayer } = await import('../../../frontend/vendor/liquid-glass/glass-layer')
  const { GlassLens } = await import('../../../frontend/vendor/liquid-glass/glass-lens')
  return (
    <>
      <button data-glass-host="">
        <GlassLayer />
        Fit route
      </button>
      <div role="radiogroup" data-glass-host="">
        <GlassLens value="a" />
        <button role="radio" aria-checked="true">
          <span data-glass-highlight="" />
        </button>
      </div>
    </>
  )
}
const button = () => screen.getByRole('button', { name: 'Fit route' })
/** The lens writes this on its track as soon as it has the engine. */
const lensAtWork = () => screen.getByRole('radiogroup').style.touchAction === 'pan-y'

it.each([
  ['with the compile extension (Chrome)', true],
  ['with a fence (Firefox)', false],
])('keeps the CSS look while the shader compiles, waiting for nothing, then draws the glass that is there: %s', async (_how, parallel) => {
  gpu.parallel = parallel
  const { getGlassEngine } = await kit()
  render(await page())

  await pass(6000)
  expect(getGlassEngine()).toBeNull()
  expect(gpu.waited).toEqual([])
  expect(gpu.forgotten).toBe(0)
  expect(gpu.contexts).toBe(1)
  expect(button()).not.toHaveAttribute('data-glass-ready')
  expect(lensAtWork()).toBe(false)

  expect(gpu.fences).toBe(parallel ? 0 : 1)
  gpu.compiled = true
  await pass(200)
  expect(getGlassEngine()).not.toBeNull()
  expect(gpu.waited).toEqual([])
  expect(gpu.fences).toBe(0)
  expect(gpu.contexts).toBe(1)
  expect(button()).toHaveAttribute('data-glass-ready')
  expect(lensAtWork()).toBe(true)
})

/** A browser that tells when it has painted the page; the function returned says so. */
function paints() {
  let tell: ((list: object) => void) | undefined
  vi.stubGlobal(
    'PerformanceObserver',
    class {
      static supportedEntryTypes = ['paint']
      constructor(callback: (list: object) => void) {
        tell = callback
      }
      observe() {}
      disconnect() {
        tell = undefined
      }
    },
  )
  return (what: string) =>
    tell?.({ getEntriesByName: (name: string) => (name === what ? [{}] : []) })
}

it('leaves the graphics card alone until the content of the page is on the screen', async () => {
  const painted = paints()
  const { getGlassEngine } = await kit()
  render(await page())
  await pass(1000)
  painted('first-paint')
  expect(getGlassEngine()).toBeNull()
  expect(gpu.contexts).toBe(0)

  painted('first-contentful-paint')
  expect(gpu.contexts).toBe(1)
  gpu.compiled = true
  await pass(5000)
  expect(button()).toHaveAttribute('data-glass-ready')
  expect(gpu.contexts).toBe(1)
})

it('starts all the same when the browser does not tell that the page is shown', async () => {
  paints()
  render(await page())
  gpu.compiled = true
  await pass(4000)
  expect(button()).toHaveAttribute('data-glass-ready')
  expect(gpu.contexts).toBe(1)
})

it('does not fail in an old browser that cannot tell what it observes', async () => {
  vi.stubGlobal('PerformanceObserver', class {})
  render(await page())
  expect(gpu.contexts).toBe(1)
})

it('stays with the CSS look when the shader does not link, and does not try again', async () => {
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
  const { getGlassEngine } = await kit()
  render(await page())
  gpu.links = false
  gpu.compiled = true
  await pass(200)

  expect(getGlassEngine()).toBeNull()
  expect(warn).toHaveBeenCalledWith(expect.stringContaining('failed to compile'), 'a compiler message')
  expect(button()).not.toHaveAttribute('data-glass-ready')
  expect(vi.getTimerCount()).toBe(0)
  expect(gpu.contexts).toBe(1)
})

it.each([
  ['with the compile extension', true],
  ['with a fence', false],
])('begins again with the next glass when the graphics context is lost while the shader compiles: %s', async (_how, parallel) => {
  gpu.parallel = parallel
  const { getGlassEngine } = await kit()
  render(await page())
  gpu.lost = true
  await pass(200)
  expect(vi.getTimerCount()).toBe(0)
  expect(gpu.contexts).toBe(1)

  gpu.lost = false
  expect(getGlassEngine()).toBeNull()
  expect(gpu.contexts).toBe(2)
  gpu.compiled = true
  await pass(200)
  expect(getGlassEngine()).not.toBeNull()
  expect(button()).toHaveAttribute('data-glass-ready')
})

/** Presses "Plan my trip" (Action.tsx): the page turns behind a wave once the plan is there. */
async function plan() {
  vi.stubGlobal('scrollX', 0)
  Object.assign(document, {
    startViewTransition: (change: () => Promise<void>) => {
      const changed = Promise.resolve().then(change)
      return { ready: changed, finished: changed, skipTransition() {} }
    },
  })
  const { getGlassEngine } = await kit()
  gpu.compiled = true
  getGlassEngine()
  await pass(200)
  expect(getGlassEngine()).not.toBeNull()

  const { sweepPage } = await import('../../../frontend/vendor/liquid-glass/glass-sweep')
  const change = vi.fn()
  let ready!: () => void
  let refuse!: (reason: Error) => void
  const work = new Promise<void>((done, fail) => {
    ready = done
    refuse = fail
  })
  gpu.compiled = false
  expect(sweepPage({ at: { x: 0, y: 0 }, from: 'right', work, change })).toBe(true)
  return { change, ready, refuse, work }
}
afterEach(() => {
  Reflect.deleteProperty(document, 'startViewTransition')
  document.querySelector('[data-sweep-band]')?.remove()
})
/** The wave has crossed the page and taken its canvas with it. */
const expectTurnOver = () => {
  expect(document.querySelector('[data-sweep-band]')).toBeNull()
  expect(document.documentElement).not.toHaveAttribute('data-sweep')
}

it.each([
  ['with the compile extension', true],
  ['with a fence', false],
])('compiles the wave while the trip is planned, and turns the page when both are done: %s', async (_how, parallel) => {
  gpu.parallel = parallel
  const { change, ready } = await plan()
  await pass(3000)
  ready()
  await pass(1000)
  expect(gpu.waited).toEqual([])
  expect(change).not.toHaveBeenCalled()

  gpu.compiled = true
  await pass(200)
  expect(change).toHaveBeenCalledOnce()
  expect(gpu.waited).toEqual([])
  expect(gpu.forgotten).toBe(0)
  expect(document.querySelector('[data-sweep-band]')).not.toBeNull()
  await pass(5000)
  expectTurnOver()
})

it('does not keep a finished plan waiting for a wave that takes too long to compile', async () => {
  const { change, ready } = await plan()
  ready()
  await pass(2000)
  expect(change).toHaveBeenCalledOnce()
  expect(gpu.waited).toEqual([])
  expectTurnOver()

  gpu.compiled = true
  await pass(2000)
  expect(change).toHaveBeenCalledOnce()
  expectTurnOver()
})

it('turns the page without the wave when its shaders do not link', async () => {
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
  const { change, ready } = await plan()
  ready()
  gpu.links = false
  gpu.compiled = true
  await pass(100)
  expect(change).toHaveBeenCalledOnce()
  expect(warn).toHaveBeenCalledWith(expect.stringContaining('failed to compile'), expect.any(String))
  expectTurnOver()
})

it('turns the page without a word about shaders when the graphics context of the wave is lost', async () => {
  const warn = vi.spyOn(console, 'warn').mockImplementation(() => {})
  const { change, ready } = await plan()
  ready()
  gpu.lost = true
  await pass(100)
  expect(change).toHaveBeenCalledOnce()
  expect(warn).not.toHaveBeenCalled()
  expectTurnOver()
})

it('turns nothing when the plan is refused while the wave compiles', async () => {
  const { change, refuse, work } = await plan()
  refuse(new Error('Try planning again.'))
  await expect(work).rejects.toThrow('Try planning again.')
  await pass(2000)
  gpu.compiled = true
  await pass(2000)
  expect(change).not.toHaveBeenCalled()
  expectTurnOver()
})
