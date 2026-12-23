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

/** The names of stations of these kinds, which a public transport leg starts and ends at. */
const stations = (
  id: string,
  minzoom: number,
  ...subclasses: string[]
): SymbolLayerSpecification => ({
  id,
  type: 'symbol',
  ...map,
  'source-layer': 'poi',
  minzoom,
  filter: [
    'all',
    kinds('railway'),
    ['match', ['get', 'subclass'], subclasses, true, false],
    ['has', 'name'],
  ],
  layout: {
    'text-field': ['format', '•', { 'font-scale': 1.7 }, '\n', {}, NAME, {}],
    'text-font': ['Noto Sans Regular'],
    'text-size': 11,
    'text-line-height': 0.9,
    'text-max-width': 8,
    'text-padding': 14,
    'symbol-sort-key': ['get', 'rank'],
  },
  paint: { 'text-color': '#475a92', ...HALO },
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
 * Zoom levels here are one below Leaflet's. Street names come only at a zoom the whole-day view
 * never reaches; they help to find a hotel in the accommodation picker. Implements FR-56 and NFR-29.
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
    {
      id: 'street-name',
      type: 'symbol',
      ...map,
      'source-layer': 'transportation_name',
      minzoom: 16,
      layout: {
        'symbol-placement': 'line',
        'text-field': NAME,
        'text-font': ['Noto Sans Regular'],
        'text-size': 11,
      },
      paint: { 'text-color': '#6b6454', ...HALO },
    },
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
    stations('tram-stop-name', 14.5, 'tram_stop'),
    stations('station-name', 13, 'station', 'subway', 'halt'),
    {
      id: 'district-name',
      type: 'symbol',
      ...map,
      'source-layer': 'place',
      // Not the city: its name would lie under the pins of the old town.
      filter: kinds('town'),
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
