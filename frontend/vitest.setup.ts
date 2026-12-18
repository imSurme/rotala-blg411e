import '@testing-library/jest-dom/vitest'
import { cleanup } from '@testing-library/react'
import { afterEach } from 'vitest'

afterEach(() => {
  cleanup()
})

// JSDOM has no Canvas implementation. Exercise the kit's no-context path here.
// WebGL drawing, dragging and reduced motion run in Playwright (glass.spec.ts).
if (typeof HTMLCanvasElement !== 'undefined' && typeof CanvasRenderingContext2D === 'undefined') {
  HTMLCanvasElement.prototype.getContext = () => null
}
