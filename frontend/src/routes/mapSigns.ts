/** Draws the white picture of a sign on a square of 16 × 16. */
type Draw = (c: CanvasRenderingContext2D) => void

const letter =
  (text: string): Draw =>
  (c) => {
    c.font = '800 10px system-ui, sans-serif'
    c.textAlign = 'center'
    c.textBaseline = 'alphabetic'
    c.fillText(text, 8, 11.6)
  }
const shape =
  (path: string): Draw =>
  (c) =>
    c.fill(new Path2D(path), 'evenodd')

const RAIL = '#475a92'
const SIGHT = '#8a5530'
/** A coach from the front: body, window and two lights left open. */
const COACH =
  'M5.2 3.6h5.6a1.2 1.2 0 0 1 1.2 1.2v5.4a1.2 1.2 0 0 1-1.2 1.2H5.2A1.2 1.2 0 0 1 4 10.2V4.8a1.2 1.2 0 0 1 1.2-1.2z' +
  'M5.2 5v2.6h5.6V5zM5.4 9h1.3v1.2H5.4zM9.3 9h1.3v1.2H9.3zM5 11.4h1.4l-.7 1.4H4.3zM9.6 11.4H11l.7 1.4h-1.4z'

/**
 * The small signs on the map beside a name, by the name the style asks for: a colour, whether it
 * is square (a stop) or round (a sight), and its picture. Drawn here, so the map needs no picture
 * file from a server.
 */
export const SIGNS: Record<string, { color: string; square?: boolean; draw: Draw }> = {
  'sign-metro': { color: RAIL, square: true, draw: letter('M') },
  'sign-tram': { color: RAIL, square: true, draw: letter('T') },
  'sign-train': { color: RAIL, square: true, draw: shape(COACH) },
  'sign-bus': { color: '#6a6f7c', square: true, draw: letter('B') },
  'sign-airport': {
    color: RAIL,
    square: true,
    draw: shape('M8 2.9c.6 0 .95.6.95 1.3v2.5l4.05 2.6v1.4L8.95 9.5v2l1.35 1v1L8 12.9l-2.3.6v-1l1.35-1v-2L3 10.7V9.3l4.05-2.6V4.2c0-.7.35-1.3.95-1.3z'),
  },
  'sign-ferry': {
    color: '#2c607e',
    square: true,
    draw: shape('M7.3 3.4h1.4v1.4h1.9v2.1l1.9.7-1.3 3H4.8l-1.3-3 1.9-.7V4.8h1.9zM6.6 6v.5L8 6l1.4.5V6zM3.4 11.6h9.2v1.2H3.4z'),
  },
  'sign-mosque': {
    color: SIGHT,
    draw: shape('M8.9 4.2c.5 1.6 3.1 2.3 3.1 4.4H5.8c0-2.1 2.6-2.8 3.1-4.4zM5.8 9.2H12v3h-2.1v-1.3a1 1 0 0 0-2 0v1.3H5.8zM4.5 4.2l.6 1.3v6.7H3.9V5.5z'),
  },
  'sign-church': {
    color: SIGHT,
    draw: shape('M7.2 3.6h1.6v2.3H11v1.6H8.8v4.9H7.2V7.5H5V5.9h2.2z'),
  },
  'sign-synagogue': {
    color: SIGHT,
    draw: shape('M8 3.4l3.9 6.8H4.1zM8 12.6L4.1 5.8h7.8z'),
  },
  'sign-sight': {
    color: SIGHT,
    draw: shape('M8 3.5l4.4 2.4v.9H3.6v-.9zM4.5 7.4h1.3v3H4.5zM7.35 7.4h1.3v3h-1.3zM10.2 7.4h1.3v3h-1.3zM3.6 11h8.8v1.3H3.6z'),
  },
  'sign-park': {
    color: '#3f7437',
    draw: shape('M8 3.2a3.2 3.2 0 0 1 1 6.2v3.2H7V9.4a3.2 3.2 0 0 1 1-6.2z'),
  },
}

const SIZE = 16
/** Pixels of the drawing per pixel of the map, so a sign is sharp on a phone too. */
export const SIGN_SCALE = 3

/** The picture of a sign: its colour, a white edge and the white drawing. */
export function signImage(name: string): ImageData | undefined {
  const sign = SIGNS[name]
  if (!sign) return undefined
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = SIZE * SIGN_SCALE
  const c = canvas.getContext('2d')
  if (!c) return undefined
  c.scale(SIGN_SCALE, SIGN_SCALE)
  const face = (inset: number) => {
    const far = SIZE - inset
    const round = sign.square ? 4 : SIZE / 2 - inset
    // Not `roundRect`: Safari 15 and Firefox before 112 do not have it.
    c.beginPath()
    c.moveTo(SIZE / 2, inset)
    c.arcTo(far, inset, far, SIZE / 2, round)
    c.arcTo(far, far, SIZE / 2, far, round)
    c.arcTo(inset, far, inset, SIZE / 2, round)
    c.arcTo(inset, inset, SIZE / 2, inset, round)
    c.fill()
  }
  c.fillStyle = '#ffffff'
  face(0)
  c.fillStyle = sign.color
  face(1)
  c.fillStyle = '#ffffff'
  sign.draw(c)
  return c.getImageData(0, 0, canvas.width, canvas.height)
}
