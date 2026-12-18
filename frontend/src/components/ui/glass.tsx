/**
 * The only door between the pages and the Liquid Glass kit (vendor/liquid-glass/README.md). With
 * VITE_CONTROLS=plain every control here is its native counterpart from `plain.tsx`.
 */
import { GlassButton as LiquidButton } from '../../../vendor/liquid-glass/glass-button'
import { GlassCard as LiquidCard } from '../../../vendor/liquid-glass/glass-card'
import { GlassLayer as LiquidLayer } from '../../../vendor/liquid-glass/glass-layer'
import { GlassLens as LiquidLens } from '../../../vendor/liquid-glass/glass-lens'
import { GlassTabs as LiquidTabs } from '../../../vendor/liquid-glass/glass-tabs'
import { PLAIN_CONTROLS } from './controls'
import { Nothing, PlainButton, PlainCard, PlainTabs } from './plain'

export const GlassButton = PLAIN_CONTROLS ? PlainButton : LiquidButton
export const GlassCard = PLAIN_CONTROLS ? PlainCard : LiquidCard
export const GlassLayer: typeof LiquidLayer = PLAIN_CONTROLS ? Nothing : LiquidLayer
export const GlassLens: typeof LiquidLens = PLAIN_CONTROLS ? Nothing : LiquidLens
export const GlassTabs: typeof LiquidTabs = PLAIN_CONTROLS ? PlainTabs : LiquidTabs
