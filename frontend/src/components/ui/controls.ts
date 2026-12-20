/**
 * The build setting VITE_CONTROLS: `plain` uses native controls instead of Liquid Glass, without
 * a change to any page (the PO's condition in #168). Anything else keeps Liquid Glass.
 */
export const PLAIN_CONTROLS = import.meta.env.VITE_CONTROLS?.trim() === 'plain'
