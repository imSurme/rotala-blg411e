/** Native counterparts of the Liquid Glass controls, with the same props (VITE_CONTROLS=plain). */
import { useId, type ComponentProps } from 'react'
import type { GlassButtonProps } from '../../../vendor/liquid-glass/glass-button'
import type { GlassCardProps } from '../../../vendor/liquid-glass/glass-card'
import type { GlassTabs } from '../../../vendor/liquid-glass/glass-tabs'

/** The moving lens and the glass layer: the selected item and the panels have their own colors. */
export const Nothing = () => <></>

/** The props that only describe the glass; the rest belongs to the native element. */
const GLASS_PROPS = [
  'material',
  'tint',
  'blur',
  'live',
  'optics',
  'pull',
  'tempo',
  'size',
  'asChild',
]

function native<P extends object>(props: P): P {
  return Object.fromEntries(
    Object.entries(props).filter(([name]) => !GLASS_PROPS.includes(name)),
  ) as P
}

export function PlainCard({ children, className = '', ...props }: GlassCardProps) {
  return (
    <div {...native(props)} className={`plain-card ${className}`}>
      {children}
    </div>
  )
}

export function PlainButton({
  children,
  className = '',
  icon,
  iconPosition = 'end',
  type = 'button',
  ...props
}: GlassButtonProps) {
  return (
    <button
      {...(native(props) as ComponentProps<'button'>)}
      type={type}
      className={`plain-button ${className}`}
    >
      {iconPosition === 'start' && icon}
      {children}
      {iconPosition === 'end' && icon}
    </button>
  )
}

/** A radio group drawn as cards, as the trip form had before Liquid Glass. Implements FR-18. */
export function PlainTabs<V extends string>({
  options,
  value,
  onValueChange,
  className = '',
  name,
}: Parameters<typeof GlassTabs<V>>[0]) {
  const id = useId()
  return (
    <div className={`plain-choices ${className}`}>
      {options.map((option) => (
        <label key={option.value} className="choice">
          <input
            type="radio"
            name={name ?? id}
            value={option.value}
            checked={value === option.value}
            aria-label={option['aria-label']}
            onChange={() => onValueChange(option.value)}
          />
          {option.icon}
          <span className="choice-label">{option.label}</span>
        </label>
      ))}
    </div>
  )
}
