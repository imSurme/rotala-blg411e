import type {
  ExpressionSpecification,
  StyleSpecification,
  SymbolLayerSpecification,
} from 'maplibre-gl'

/** A width that grows from `from` px on the whole city to `to` px on one street. */
const grow = (from: number, to: number): ExpressionSpecification => [
  'interpolate',
  ['exponential', 1.6],
  ['zoom'],
  10,
  from,
  18,
  to,
]
/** Appears between two zoom levels instead of at once. */
const appear = (from: number, to: number, opacity = 1): ExpressionSpecification => [
  'interpolate',
  ['linear'],
  ['zoom'],
  from,
  0,
  to,
  opacity,
]
/** The name on the street signs, in Latin letters. */
const NAME: ExpressionSpecification = ['coalesce', ['get', 'name:latin'], ['get', 'name']]
const kinds = (...classes: string[]): ExpressionSpecification => [
  'match',
  ['get', 'class'],
  classes,
  true,
  false,
]
/** Roads, railways and rivers of these kinds, without tunnels: one runs under the Bosphorus. */
const ways = (...classes: string[]): ExpressionSpecification => [
  'all',
  kinds(...classes),
  ['!=', ['get', 'brunnel'], 'tunnel'],
]
// Pale, so the light blue of a ferry leg still shows on it.
const WATER = '#bfe1f1'
const HALO = { 'text-halo-color': '#fbf8f1', 'text-halo-width': 1.5 }
const WATER_NAME = {
  'text-color': '#2c607e',
  'text-halo-color': '#d3ebf6',
  'text-halo-width': 1,
}
const ROUND = { 'line-cap': 'round', 'line-join': 'round' } as const
const map = { source: 'map' } as const

/** Places of these kinds that have a name: `class` or `class/subclass` of OpenFreeMap's data. */
const places = (...of: string[]): ExpressionSpecification => [
  'all',
  ['has', 'name'],
  [
    'any',
    ['in', ['get', 'class'], ['literal', of]],
    ['in', ['concat', ['get', 'class'], '/', ['get', 'subclass']], ['literal', of]],
  ],
]
/** The sights a visitor may look for. */
const SIGHTS = places(
  'museum',
  'castle',
  'monument',
  'attraction',
  'place_of_worship',
  'theatre',
  'grocery/marketplace',
)
/**
 * How well a sight is known: in how many of these languages the data has its name. Hagia Sophia has
 * all of them, the mosque of a neighbourhood one or two. The data's own rank does not tell them apart.
 */
const FAME: ExpressionSpecification = [
  '+',
  ...['en', 'de', 'fr', 'es', 'it', 'ru', 'ja', 'ar', 'zh'].map(
    (language): ExpressionSpecification => ['case', ['has', `name:${language}`], 1, 0],
  ),
]
/** Sights whose name the data has in at least `from`, but fewer than `to`, of the languages. */
const sights = (from: number, to: number): ExpressionSpecification => [
  'all',
  SIGHTS,
  ['>=', FAME, from],
  ['<', FAME, to],
]
const SIGHT_SIGN: ExpressionSpecification = [
  'match',
  ['get', 'subclass'],
  'muslim',
  'sign-mosque',
  'christian',
  'sign-church',
  'jewish',
  'sign-synagogue',
  'sign-sight',
]

/** The names of places, each with its sign (mapSigns.ts); the name takes the side that is free. */
const labels = (
  id: string,
  minzoom: number,
  filter: ExpressionSpecification,
  sign: ExpressionSpecification | string,
  color: string,
  { size = 11, space = 5, first = ['get', 'rank'] as ExpressionSpecification } = {},
): SymbolLayerSpecification => ({
  id,
  type: 'symbol',
  ...map,
  'source-layer': 'poi',
  minzoom,
  filter,
  layout: {
    'icon-image': sign,
    'icon-padding': 3,
    'text-field': NAME,
    'text-font': ['Noto Sans Regular'],
    'text-size': size,
    'text-line-height': 1.1,
    'text-max-width': 8,
    'text-variable-anchor': ['top', 'left', 'right', 'bottom'],
    'text-radial-offset': 0.95,
    'text-justify': 'auto',
    'text-padding': space,
    'symbol-sort-key': first,
  },
  paint: { 'text-color': color, ...HALO },
})

/**
 * The names of streets of these kinds, but not of a tunnel: one runs under the Bosphorus. The names
 * do not come with a mark for tunnels, as the roads do, so their word for it ("Tüneli") decides.
 */
const streetNames = (
  id: string,
  minzoom: number,
  kind: ExpressionSpecification,
): SymbolLayerSpecification => ({
  id,
  type: 'symbol',
  ...map,
  'source-layer': 'transportation_name',
  minzoom,
  filter: ['all', kind, ['!', ['in', 'Tüneli', ['coalesce', ['get', 'name'], '']]]],
  layout: {
    'symbol-placement': 'line',
    'symbol-spacing': 320,
    'text-field': NAME,
    'text-font': ['Noto Sans Regular'],
    'text-size': 11,
    'text-padding': 6,
  },
  paint: { 'text-color': '#625b4b', ...HALO },
})

/** The two names a visitor looks for and OpenFreeMap's data does not have, along the water. */
const STRAITS: [name: string, line: [number, number][]][] = [
  [
    'İstanbul Boğazı',
    [
      [28.9875, 41.0205],
      [28.999, 41.0265],
      [29.0115, 41.0355],
      [29.0335, 41.0455],
      [29.0465, 41.0625],
      [29.0575, 41.0825],
      [29.0615, 41.0915],
      [29.0665, 41.108],
    ],
  ],
  [
    'Marmara Denizi',
    [
      [28.905, 40.975],
      [28.945, 40.984],
      [28.985, 40.989],
      [29.005, 40.985],
    ],
  ],
]

/**
 * The look of the map: blue water with a light shore, green parks, cream land, warm main roads and
 * few words, so the route stands out. Our own short style over OpenFreeMap's OpenStreetMap data.
 * The words come step by step: districts, stations and piers; then the famous sights, tram stops
 * and parks; streets, the other sights and bus stops only close in. No shops, restaurants or hotels.
 * Zoom levels here are one below Leaflet's. Implements FR-56 and NFR-29.
 */
export const mapStyle: StyleSpecification = {
  version: 8,
  glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
  sources: {
    map: { type: 'vector', url: 'https://tiles.openfreemap.org/planet' },
    straits: {
      type: 'geojson',
      data: {
        type: 'FeatureCollection',
        features: STRAITS.map(([name, coordinates]) => ({
          type: 'Feature',
          properties: { name },
          geometry: { type: 'LineString', coordinates },
        })),
      },
    },
  },
  layers: [
    // The same colour as the map's frame (map.css), so nothing flashes before the first view.
    { id: 'land', type: 'background', paint: { 'background-color': '#f6f1e6' } },
    {
      id: 'wood',
      type: 'fill',
      ...map,
      'source-layer': 'landcover',
      filter: kinds('wood', 'grass'),
      paint: { 'fill-color': '#cfe6c0', 'fill-opacity': 0.85 },
    },
    {
      id: 'cemetery',
      type: 'fill',
      ...map,
      'source-layer': 'landuse',
      filter: kinds('cemetery'),
      paint: { 'fill-color': '#dbe8cc', 'fill-opacity': 0.8 },
    },
    {
      id: 'park',
      type: 'fill',
      ...map,
      'source-layer': 'park',
      paint: { 'fill-color': '#c8e3b8', 'fill-opacity': 0.7 },
    },
    // Under the water, so only its land side is seen: a light shore.
    {
      id: 'shore',
      type: 'line',
      ...map,
      'source-layer': 'water',
      filter: ways('ocean', 'river', 'lake'),
      layout: ROUND,
      paint: { 'line-color': '#fffdf6', 'line-width': grow(2, 9) },
    },
    {
      id: 'water',
      type: 'fill',
      ...map,
      'source-layer': 'water',
      filter: ['!=', ['get', 'brunnel'], 'tunnel'],
      paint: { 'fill-color': WATER, 'fill-outline-color': '#97cae3' },
    },
    // Squares, piers and bridges, which the data has as areas.
    {
      id: 'square',
      type: 'fill',
      ...map,
      'source-layer': 'transportation',
      minzoom: 13,
      filter: ['all', ways('path', 'pier', 'bridge'), ['==', ['geometry-type'], 'Polygon']],
      paint: { 'fill-color': '#fbf6ea' },
    },
    {
      id: 'building',
      type: 'fill',
      ...map,
      'source-layer': 'building',
      minzoom: 13.5,
      paint: {
        'fill-color': '#ece3d2',
        'fill-outline-color': '#dfd3bd',
        'fill-opacity': appear(13.5, 14.5),
      },
    },
    {
      id: 'path',
      type: 'line',
      ...map,
      'source-layer': 'transportation',
      minzoom: 14.5,
      filter: ways('path'),
      paint: {
        'line-color': '#fffdf8',
        'line-width': 1.2,
        'line-opacity': appear(14.5, 15.5),
      },
    },
    {
      id: 'street',
      type: 'line',
      ...map,
      'source-layer': 'transportation',
      minzoom: 12,
      filter: ways('minor', 'service', 'tertiary'),
      layout: ROUND,
      paint: {
        'line-color': '#fffdf8',
        'line-width': [
          'interpolate',
          ['exponential', 1.6],
          ['zoom'],
          10,
          0.3,
          18,
          ['match', ['get', 'class'], 'service', 7, 14],
        ],
        'line-opacity': appear(12, 13.5),
      },
    },
    {
      id: 'rail',
      type: 'line',
      ...map,
      'source-layer': 'transportation',
      minzoom: 12,
      filter: ways('rail', 'transit'),
      paint: { 'line-color': '#c9c1b3', 'line-width': 1 },
    },
    {
      id: 'main-road-edge',
      type: 'line',
      ...map,
      'source-layer': 'transportation',
      filter: ways('secondary', 'primary', 'trunk', 'motorway'),
      layout: ROUND,
      paint: { 'line-color': '#e6d3a8', 'line-width': grow(1.6, 24) },
    },
    {
      id: 'main-road',
      type: 'line',
      ...map,
      'source-layer': 'transportation',
      filter: ways('secondary', 'primary', 'trunk', 'motorway'),
      layout: ROUND,
      paint: { 'line-color': '#fdf3d7', 'line-width': grow(0.9, 21) },
    },
    // From here on the words. Where two do not fit, the one further down in this list stays.
    streetNames('street-name', 15.5, [
      'any',
      kinds('minor', 'service'),
      ['match', ['get', 'subclass'], ['pedestrian', 'steps'], true, false],
    ]),
    labels('bus-stop-name', 16, places('bus/bus_stop'), 'sign-bus', '#5a5f6b', { size: 10 }),
    labels('sight-name', 16, sights(0, 3), SIGHT_SIGN, '#7a4a28'),
    streetNames('main-road-name', 15, kinds('primary', 'secondary', 'tertiary', 'trunk')),
    labels('park-name', 14.5, places('park/park', 'garden/garden', 'zoo'), 'sign-park', '#38682f'),
    {
      id: 'strait-name',
      type: 'symbol',
      source: 'straits',
      layout: {
        'symbol-placement': 'line',
        'symbol-spacing': 300,
        'text-field': ['get', 'name'],
        'text-font': ['Noto Sans Italic'],
        'text-size': 14,
        'text-letter-spacing': 0.18,
        'text-max-angle': 40,
      },
      paint: WATER_NAME,
    },
    {
      id: 'bay-name',
      type: 'symbol',
      ...map,
      'source-layer': 'water_name',
      filter: kinds('bay'),
      layout: {
        'symbol-placement': 'line',
        'symbol-spacing': 420,
        'text-field': NAME,
        'text-font': ['Noto Sans Italic'],
        'text-size': 13,
        'text-letter-spacing': 0.18,
        'text-max-angle': 40,
      },
      paint: WATER_NAME,
    },
    {
      id: 'neighbourhood-name',
      type: 'symbol',
      ...map,
      'source-layer': 'place',
      minzoom: 12.5,
      filter: kinds('suburb', 'quarter', 'neighbourhood'),
      layout: {
        'text-field': NAME,
        'text-font': ['Noto Sans Regular'],
        'text-size': 11,
        'text-max-width': 7,
        'text-padding': 26,
        'symbol-sort-key': ['get', 'rank'],
      },
      paint: { 'text-color': '#6b6454', ...HALO },
    },
    labels('tram-stop-name', 14, places('railway/tram_stop'), 'sign-tram', '#475a92'),
    labels('known-sight-name', 15, sights(3, 7), SIGHT_SIGN, '#7a4a28', {
      space: 8,
      first: ['-', FAME],
    }),
    labels('famous-sight-name', 14, sights(7, 10), SIGHT_SIGN, '#7a4a28', {
      size: 12,
      space: 8,
      first: ['-', FAME],
    }),
    labels('pier-name', 13, places('ferry_terminal'), 'sign-ferry', '#2c607e'),
    labels(
      'station-name',
      12.5,
      places('railway/station', 'railway/subway', 'railway/halt', 'aerialway/station'),
      ['match', ['get', 'subclass'], 'subway', 'sign-metro', 'sign-train'],
      '#475a92',
    ),
    {
      id: 'district-name',
      type: 'symbol',
      ...map,
      'source-layer': 'place',
      // Not the city: its name would lie under the pins of the old town.
      filter: kinds('town', 'village', 'island'),
      layout: {
        'text-field': NAME,
        'text-font': ['Noto Sans Bold'],
        'text-size': ['interpolate', ['linear'], ['zoom'], 10, 12, 14, 15],
        'text-padding': 8,
        'symbol-sort-key': ['get', 'rank'],
      },
      paint: { 'text-color': '#4a463c', ...HALO },
    },
  ],
}
