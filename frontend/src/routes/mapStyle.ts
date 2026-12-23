import type { ExpressionSpecification, StyleSpecification } from 'maplibre-gl'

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
/** The name on the street signs, in Latin letters. */
const NAME: ExpressionSpecification = ['coalesce', ['get', 'name:latin'], ['get', 'name']]
const roads = (...classes: string[]): ExpressionSpecification => [
  'match',
  ['get', 'class'],
  classes,
  true,
  false,
]
const HALO = { 'text-halo-color': '#fbf8f1', 'text-halo-width': 1.4 }
const map = { source: 'map' } as const

/**
 * The look of the map: blue water, green parks, cream land and few words, so the route stands out.
 * Our own short style over OpenFreeMap's OpenStreetMap data. Zoom levels here are one below
 * Leaflet's. Street names come only at a zoom the whole-day view never reaches; they help to find
 * a hotel in the accommodation picker. Implements FR-56 and NFR-29.
 */
export const mapStyle: StyleSpecification = {
  version: 8,
  glyphs: 'https://tiles.openfreemap.org/fonts/{fontstack}/{range}.pbf',
  sources: { map: { type: 'vector', url: 'https://tiles.openfreemap.org/planet' } },
  layers: [
    { id: 'land', type: 'background', paint: { 'background-color': '#f6f1e6' } },
    {
      id: 'wood',
      type: 'fill',
      ...map,
      'source-layer': 'landcover',
      filter: roads('wood', 'grass'),
      paint: { 'fill-color': '#d5e8c8', 'fill-opacity': 0.8 },
    },
    {
      id: 'park',
      type: 'fill',
      ...map,
      'source-layer': 'park',
      paint: { 'fill-color': '#cfe6c1', 'fill-opacity': 0.7 },
    },
    {
      id: 'water',
      type: 'fill',
      ...map,
      'source-layer': 'water',
      filter: ['!=', ['get', 'brunnel'], 'tunnel'],
      paint: { 'fill-color': '#b5d9ee' },
    },
    {
      id: 'building',
      type: 'fill',
      ...map,
      'source-layer': 'building',
      minzoom: 14,
      paint: { 'fill-color': '#ebe4d6' },
    },
    {
      id: 'rail',
      type: 'line',
      ...map,
      'source-layer': 'transportation',
      minzoom: 12,
      filter: ['all', roads('rail', 'transit'), ['!=', ['get', 'brunnel'], 'tunnel']],
      paint: { 'line-color': '#d3cdc2', 'line-width': 1 },
    },
    {
      id: 'path',
      type: 'line',
      ...map,
      'source-layer': 'transportation',
      minzoom: 15,
      filter: roads('path'),
      paint: { 'line-color': '#ffffff', 'line-width': 1.2 },
    },
    {
      id: 'street',
      type: 'line',
      ...map,
      'source-layer': 'transportation',
      minzoom: 12,
      filter: roads('minor', 'service', 'tertiary'),
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: { 'line-color': '#ffffff', 'line-width': grow(0.3, 14) },
    },
    {
      id: 'main-road-edge',
      type: 'line',
      ...map,
      'source-layer': 'transportation',
      filter: roads('secondary', 'primary', 'trunk', 'motorway'),
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: { 'line-color': '#e6dcc6', 'line-width': grow(1.6, 24) },
    },
    {
      id: 'main-road',
      type: 'line',
      ...map,
      'source-layer': 'transportation',
      filter: roads('secondary', 'primary', 'trunk', 'motorway'),
      layout: { 'line-cap': 'round', 'line-join': 'round' },
      paint: { 'line-color': '#fffdf8', 'line-width': grow(0.9, 21) },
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
      paint: { 'text-color': '#77705f', ...HALO },
    },
    {
      id: 'water-name',
      type: 'symbol',
      ...map,
      'source-layer': 'water_name',
      filter: ['==', ['geometry-type'], 'Point'],
      layout: {
        'text-field': NAME,
        'text-font': ['Noto Sans Italic'],
        'text-size': 12,
        'text-max-width': 6,
      },
      paint: { 'text-color': '#4a7d9c', 'text-halo-color': '#d3e8f4', 'text-halo-width': 1 },
    },
    {
      id: 'neighbourhood-name',
      type: 'symbol',
      ...map,
      'source-layer': 'place',
      minzoom: 12.5,
      filter: roads('suburb', 'quarter', 'neighbourhood'),
      layout: {
        'text-field': NAME,
        'text-font': ['Noto Sans Regular'],
        'text-size': 11,
        'text-max-width': 7,
        'text-padding': 22,
        'symbol-sort-key': ['get', 'rank'],
      },
      paint: { 'text-color': '#7d7768', ...HALO },
    },
    {
      id: 'district-name',
      type: 'symbol',
      ...map,
      'source-layer': 'place',
      // Not the city: its name would lie under the pins of the old town.
      filter: roads('town'),
      layout: {
        'text-field': NAME,
        'text-font': ['Noto Sans Bold'],
        'text-size': 13,
        'text-padding': 8,
        'symbol-sort-key': ['get', 'rank'],
      },
      paint: { 'text-color': '#4d4a42', ...HALO },
    },
  ],
}
