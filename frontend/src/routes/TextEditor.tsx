import { useEffect, useRef, useState, type FormEvent } from 'react'
import { GlassLayer } from '@/components/ui/glass'
import { createPortal } from 'react-dom'
import {
  ArrowUpIcon,
  BankIcon,
  CoinsIcon,
  PersonSimpleWalkIcon,
  SparkleIcon,
  XIcon,
} from '@phosphor-icons/react'
import type { StoredRoute } from '@/api/savedRoutes'

import {
  MAX_SENTENCE,
  type TextEditResult,
  type TextEditSentence,
} from '@/api/textEdits'
import type { Problem, Result } from '@/api/visits'
import { changeText, noticeText, rejectionText, supportedText } from './textEditCopy'

export type TextEditClient = (
  route: StoredRoute,
  sentence: TextEditSentence,
) => Promise<Result<TextEditResult>>
interface Props {
  route: StoredRoute
  submit: TextEditClient
  onApply: (route: StoredRoute) => void
  onReload: () => void
  /** Opens the place search for a place the sentence could not name exactly (FR-46). */
  onFindPlace: (name: string) => void
  locked?: boolean
  onBusy?: (busy: boolean) => void
}

const QUICK_EDITS = [
  { label: 'Walk at most 10 minutes', Icon: PersonSimpleWalkIcon },
  { label: 'No museums', Icon: BankIcon },
  { label: 'Make the budget 8000 TL', Icon: CoinsIcon },
]

/**
 * FR-44 to FR-49, NFR-15. One sentence changes the route. Only an `applied` answer changes what is
 * on the page; a question is kept in memory for this version of this route only (BR-13).
 */
export function TextEditor({
  route,
  submit,
  onApply,
  onReload,
  onFindPlace,
  locked,
  onBusy,
}: Props) {
  const [text, write] = useState(''),
    [answer, reply] = useState('')
  const [result, setResult] = useState<TextEditResult>()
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
  const question = result?.status === 'clarification' ? result : null
  const [problem, setProblem] = useState<Problem>()
  const disabled = pending || locked
  async function run(value: string) {
    const sentence = value.trim()
    if (busy.current || locked || !sentence) return
    busy.current = true
    setPending(true)
    expand(false)
    input.current?.blur()
    onBusy?.(true)
    setProblem(undefined)
    try {
      const next = await submit(
        route,
        question
          ? {
              text: sentence,
              clarification: { original_request: text.trim(), question: question.question },
            }
          : { text: sentence },
      )
      if (!next.ok) {
        setProblem(next)
        return
      }
      if (next.data.status === 'applied') {
        onApply(next.data.route)
        write('')
      }
      setResult(next.data)
      reply('')
    } catch {
      setProblem({
        ok: false,
        reload: false,
        message: 'Unable to apply your change. Try again.',
      })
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
  const outcome = result && result.status !== 'clarification' ? result : undefined
  const showPanel = !!(expanded || pending || problem || question || outcome)
  const showSuggestions = expanded && !value && !question && !outcome && !problem && !pending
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
            key={pending ? 'waiting' : problem ? 'error' : result?.status ?? 'suggestions'}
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
                {outcome && !problem && (
                  <Outcome
                    result={outcome}
                    findPlace={(name) => {
                      dismiss()
                      onFindPlace(name)
                    }}
                  />
                )}
                {question && <p role="status">{question.question}</p>}
                {showSuggestions && (
                  <>
                    <p className="ai-heading">What would you change?</p>
                    <div className="ai-suggestions" role="group" aria-label="Quick edits">
                      {QUICK_EDITS.map(({ label, Icon }) => (
                        <button
                          type="button"
                          key={label}
                          disabled={disabled}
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
                        disabled={disabled}
                        onClick={() => void run(item)}
                      >
                        {item}
                      </button>
                    ))}
                  </div>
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
            maxLength={MAX_SENTENCE}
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

/** The summary of an applied edit (FR-48), or why a request changed nothing (BR-13, FR-46). */
function Outcome({
  result,
  findPlace,
}: {
  result: Exclude<TextEditResult, { status: 'clarification' }>
  findPlace: (name: string) => void
}) {
  if (result.status === 'rejected') {
    const supported = supportedText(result.supported_changes)
    const search = result.reason === 'unknown_place' || result.reason === 'ambiguous_place'
    return (
      <div role="status" className="ai-outcome">
        <p>{rejectionText(result)}</p>
        {supported && <p className="hint">You can change: {supported}.</p>}
        {search && (
          <button
            type="button"
            className="inline-link"
            onClick={() => findPlace(result.place_name ?? '')}
          >
            Search for a place
          </button>
        )}
      </div>
    )
  }
  const changes = result.status === 'applied' ? result.changes.map(changeText) : []
  const notices = result.notices.map(noticeText)
  return (
    <div role="status" className="ai-outcome">
      {changes.length > 0 && (
        <ul aria-label="Changes">
          {changes.map((line, index) => (
            <li key={index}>{line}</li>
          ))}
        </ul>
      )}
      {changes.length + notices.length === 0 && (
        <p>{result.status === 'applied' ? 'Your trip was updated.' : 'Nothing was changed.'}</p>
      )}
      {notices.map((line, index) => (
        <p key={index} className={changes.length ? 'hint' : undefined}>
          {line}
        </p>
      ))}
    </div>
  )
}
