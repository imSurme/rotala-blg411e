import { useEffect, useRef, useState, type FormEvent } from 'react'
import { GlassLayer } from '@/components/ui/glass'
import { createPortal } from 'react-dom'
import {
  ArrowUpIcon,
  BankIcon,
  PersonSimpleWalkIcon,
  SparkleIcon,
  XIcon,
} from '@phosphor-icons/react'
import type { StoredRoute } from '@/api/savedRoutes'

// Local UI states only. WBS-6.2 (#144) owns the endpoint and wire format.
type Request = { text: string; question?: string; answer?: string }
type Question = { kind: 'question'; question: string; options: string[] }
type Reply =
  | Question
  | { kind: 'applied'; route: StoredRoute; summary: string }
  | { kind: 'refused'; message: string; reload?: boolean }
export type TextEditClient = (route: StoredRoute, request: Request) => Promise<Reply>
interface Props {
  route: StoredRoute
  submit?: TextEditClient
  onApply: (route: StoredRoute) => void
  onReload: () => void
  locked?: boolean
  onBusy?: (busy: boolean) => void
}

/** FR-44–49, NFR-15. Keep clarification text in memory for this version of this route only. */
export function TextEditor({ route, submit, onApply, onReload, locked, onBusy }: Props) {
  const [text, write] = useState(''),
    [answer, reply] = useState('')
  const [result, setResult] = useState<Reply>()
  const [pending, setPending] = useState(false)
  const busy = useRef(false)
  const input = useRef<HTMLInputElement>(null)
  const edges = useRef<HTMLDivElement>(null)
  const host = useRef<HTMLFormElement>(null)
  const [expanded, expand] = useState(false)
  // NFR-19. Mobile keyboards can shrink only the visual viewport.
  useEffect(() => {
    const viewport = window.visualViewport
    if (!viewport || !expanded) return
    const node = host.current
    const frame = edges.current
    function position() {
      if (!viewport) return
      const keyboard = Math.max(0, window.innerHeight - viewport.height - viewport.offsetTop)
      node?.style.setProperty('--keyboard', keyboard + 'px')
      node?.style.setProperty('--available', viewport.height + 'px')
      if (frame) {
        frame.style.top = viewport.offsetTop + 'px'
        frame.style.height = viewport.height + 'px'
      }
    }
    position()
    viewport.addEventListener('resize', position)
    viewport.addEventListener('scroll', position)
    return () => {
      viewport.removeEventListener('resize', position)
      viewport.removeEventListener('scroll', position)
      node?.style.removeProperty('--keyboard')
      node?.style.removeProperty('--available')
      frame?.style.removeProperty('top')
      frame?.style.removeProperty('height')
    }
  }, [expanded])
  const question = result?.kind === 'question' ? result : null
  const [problem, setProblem] = useState<Extract<Reply, { kind: 'refused' }>>()
  const disabled = pending || locked || !submit
  async function run(value: string) {
    if (!submit || busy.current || locked || !value.trim()) return
    busy.current = true
    setPending(true)
    expand(false)
    input.current?.blur()
    onBusy?.(true)
    setProblem(undefined)
    try {
      const next = await submit(
        route,
        question ? { text, question: question.question, answer: value } : { text: value },
      )
      if (next.kind === 'refused') {
        setProblem(next)
        return
      }
      if (next.kind === 'applied') {
        onApply(next.route)
        write('')
      }
      setResult(next)
      reply('')
    } catch {
      setProblem({ kind: 'refused', message: 'Unable to apply your change. Try again.' })
    } finally {
      busy.current = false
      setPending(false)
      onBusy?.(false)
    }
  }
  function send(e: FormEvent) {
    e.preventDefault()
    void run(question ? answer : text)
  }
  const value = question ? answer : text
  const summary = result?.kind === 'applied' ? result.summary : undefined
  const showPanel = !!(expanded || pending || problem || question || summary)
  const showSuggestions = expanded && !value && !question && !summary && !problem && !pending
  function dismiss() {
    if (pending) return
    expand(false)
    setProblem(undefined)
    if (question) {
      write('')
      reply('')
    }
    setResult(undefined)
    input.current?.blur()
  }
  return (
    <form
      ref={host}
      className="ai-dock"
      data-pending={pending}
      aria-label="Rotala AI"
      onSubmit={send}
      onKeyDown={(e) => {
        if (e.key === 'Escape' && !e.nativeEvent.isComposing) dismiss()
      }}
      onBlur={(e) => {
        if (!e.currentTarget.contains(e.relatedTarget)) expand(false)
      }}
    >
      {(expanded || pending || question) &&
        createPortal(
          <div className="ai-edges" aria-hidden="true" ref={edges}>
            <i className="ai-north" />
            <i className="ai-east" />
            <i className="ai-south" />
            <i className="ai-west" />
          </div>,
          document.body,
        )}
      <div className="ai-rim" data-open={showPanel}>
        {showPanel && (
          <div
            key={pending ? 'waiting' : problem ? 'error' : result?.kind ?? 'suggestions'}
            className="ai-panel"
            onMouseDown={(e) => {
              // Keep the input focused when Safari clicks a suggestion.
              if ((e.target as Element).closest('button')) e.preventDefault()
            }}
          >
            {!pending && (
              <button
                type="button"
                className="ai-close"
                aria-label={question ? 'Cancel' : 'Dismiss'}
                onClick={dismiss}
              >
                <XIcon size={16} aria-hidden="true" />
              </button>
            )}
            {pending ? (
              <p role="status">Updating your trip…</p>
            ) : (
              <>
                {problem && (
                  <div role="alert" className="ai-error">
                    {problem.message}{' '}
                    {problem.reload && (
                      <button type="button" className="inline-link" onClick={onReload}>
                        Reload
                      </button>
                    )}
                  </div>
                )}
                {summary && <p role="status">{summary}</p>}
                {question && <p role="status">{question.question}</p>}
                {showSuggestions && (
                  <>
                    <p className="ai-heading">What would you change?</p>
                    <div className="ai-suggestions" role="group" aria-label="Quick edits">
                      {[
                        { label: 'Add more museums', Icon: BankIcon },
                        { label: 'Reduce walking', Icon: PersonSimpleWalkIcon },
                      ].map(({ label, Icon }) => (
                        <button
                          type="button"
                          key={label}
                          disabled={locked}
                          onClick={() => {
                            write(label)
                            input.current?.focus()
                          }}
                        >
                          <Icon size={22} weight="duotone" aria-hidden="true" />
                          {label}
                        </button>
                      ))}
                    </div>
                  </>
                )}
                {question && question.options.length > 0 && (
                  <div className="ai-options">
                    {question.options.map((item) => (
                      <button
                        type="button"
                        key={item}
                        disabled={locked}
                        onClick={() => void run(item)}
                      >
                        {item}
                      </button>
                    ))}
                  </div>
                )}
                {expanded && !submit && (
                  <p className="ai-offline">Text editing is not connected yet.</p>
                )}
                {(expanded || question) && (
                  <p className="hint" id="edit-note">
                    English or Turkish · No personal information, please.
                  </p>
                )}
              </>
            )}
          </div>
        )}
        <div className="ai-capsule" data-glass-host="">
          <GlassLayer material="clear" tint={0.94} blur={14} pull={false} />
          <label className="ai-brand" htmlFor="route-edit">
            <SparkleIcon weight="fill" size={21} aria-hidden="true" />
            Rotala AI
          </label>
          <input
            id="route-edit"
            ref={input}
            autoComplete="off"
            aria-label={question ? 'Your answer' : 'Describe a change'}
            aria-describedby={expanded && !pending ? 'edit-note' : undefined}
            disabled={pending || locked}
            value={value}
            placeholder={question ? 'Your answer…' : 'Change my trip…'}
            onFocus={() => expand(true)}
            onChange={(e) => {
              setProblem(undefined)
              if (question) reply(e.target.value)
              else {
                write(e.target.value)
                setResult(undefined)
              }
            }}
          />
          <button
            type="submit"
            className="ai-send"
            aria-label="Apply change"
            disabled={disabled || !value.trim()}
          >
            <ArrowUpIcon size={22} weight="bold" aria-hidden="true" />
          </button>
        </div>
      </div>
    </form>
  )
}
