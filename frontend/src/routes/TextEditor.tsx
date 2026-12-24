import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react'
import { GlassLayer } from '@/components/ui/glass'
import { createPortal } from 'react-dom'
import {
  ArrowCounterClockwiseIcon,
  ArrowUpIcon,
  BankIcon,
  CheckIcon,
  CoinsIcon,
  PersonSimpleWalkIcon,
  PlusIcon,
  SparkleIcon,
  WarningIcon,
  XIcon,
} from '@phosphor-icons/react'
import type { StoredRoute } from '@/api/savedRoutes'
import { quickEdits } from './quickEdits'
import { messageText, placeName, texts, useTexts } from '@/i18n'
import { en } from '@/i18n/en'

import {
  MAX_SENTENCE,
  type ChatTurn,
  type SuggestedPlace,
  type TextEditResult,
  type TextEditSentence,
} from '@/api/textEdits'
import type { Problem, Result } from '@/api/visits'
import { changeText, isWarning, noticeText, rejectionText, supportedText } from './textEditCopy'

export type TextEditClient = (
  route: StoredRoute,
  sentence: TextEditSentence,
) => Promise<Result<TextEditResult>>
interface Props {
  route: StoredRoute
  submit: TextEditClient
  /** Takes back the last applied edit; without it there is no undo button (CR-16). */
  undo?: (route: StoredRoute) => Promise<Result<StoredRoute>>
  onApply: (route: StoredRoute) => void
  onReload: () => void
  /** Opens the place search for a place the sentence could not name exactly (FR-46). */
  onFindPlace: (name: string) => void
  /** Adds a DB-verified suggested place directly via the manual add endpoint (FR-52, CR-16). */
  onAddPlace?: (place: SuggestedPlace) => void
  /** Day currently open on screen (1..day_count), so "today" / "bugün" resolves to it (CR-16). */
  activeDay?: number
  /** Incremented by RouteView after a manual edit so stale clarifications clear without losing chat history. */
  externalEdit?: number
  locked?: boolean
  onBusy?: (busy: boolean) => void
}

const MAX_HISTORY_TURNS = 8

const QUICK_EDIT_ICONS = {
  walking: PersonSimpleWalkIcon,
  category: BankIcon,
  budget: CoinsIcon,
} as const

/** Summarize an assistant response into plain text for subsequent multi-turn context (CR-16). */
function assistantSummary(result: TextEditResult): string {
  switch (result.status) {
    case 'reply':
      return result.reply
    case 'clarification':
      return result.question
    case 'applied': {
      const warnings = result.notices.filter(isWarning).map(noticeText)
      const said =
        result.reply ||
        result.changes.map(changeText).join(' ') ||
        result.notices
          .filter((notice) => !isWarning(notice))
          .map(noticeText)
          .join(' ') ||
        texts().editor.updated
      return [said, ...warnings].join(' ')
    }
    case 'unchanged':
      return (
        result.reply || result.notices.map(noticeText).join(' ') || texts().editor.nothingChanged
      )
    case 'rejected':
      return rejectionText(result)
  }
}

/**
 * FR-44 to FR-49, NFR-15, CR-16. Multi-turn Rotala AI assistant and natural-language route editor.
 * Keeps conversation turns in browser memory only (never stored on the server); only an `applied`
 * answer updates the stored route version.
 */
export function TextEditor({
  route,
  submit,
  undo,
  onApply,
  onReload,
  onFindPlace,
  onAddPlace,
  activeDay,
  externalEdit,
  locked,
  onBusy,
}: Props) {
  const t = useTexts()
  const [text, write] = useState(''),
    [answer, reply] = useState('')
  const [asked, setAsked] = useState('')
  const [result, setResult] = useState<TextEditResult>()
  const [history, setHistory] = useState<ChatTurn[]>([])
  const [pending, setPending] = useState(false)
  // The version the last edit made: any other change of the route ends the undo (FR-63).
  const [undoVersion, setUndoVersion] = useState<number>()
  const [undoing, setUndoing] = useState(false)
  const [undone, setUndone] = useState(false)
  const undoneNote = useRef<HTMLParagraphElement>(null)
  const busy = useRef(false)
  const input = useRef<HTMLInputElement>(null)
  const panel = useRef<HTMLDivElement>(null)
  const edges = useRef<HTMLDivElement>(null)
  const host = useRef<HTMLFormElement>(null)
  const [expanded, expand] = useState(false)
  // The field has the focus without the panel for typing: after an answer, or after Escape.
  const quiet = useRef(false)
  const answered = useRef(false)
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

  useEffect(() => {
    if (panel.current) panel.current.scrollTop = panel.current.scrollHeight
  }, [history, result, pending])

  // The button is gone after an undo, so the focus moves to what happened (NFR-20).
  useEffect(() => {
    if (undone) undoneNote.current?.focus()
  }, [undone])

  const lastExternalEdit = useRef(externalEdit)
  useEffect(() => {
    if (externalEdit === lastExternalEdit.current) return
    lastExternalEdit.current = externalEdit
    setProblem(undefined)
    setAsked('')
    reply('')
    setResult((prev) => (prev?.status === 'clarification' ? undefined : prev))
  }, [externalEdit])

  const question = result?.status === 'clarification' ? result : null
  const [problem, setProblem] = useState<Problem>()
  const disabled = pending || locked

  /** Puts the focus on the field. A phone would open its keyboard over the answer, so not there. */
  const focusField = useCallback(() => {
    if (window.matchMedia?.('(pointer: coarse)')?.matches) return
    quiet.current = true
    input.current?.focus()
    quiet.current = false
  }, [])

  // The field is disabled while the assistant works, which drops the focus. It comes back with the
  // answer, unless the traveler has moved on by then (NFR-20).
  useEffect(() => {
    if (disabled || !answered.current) return
    answered.current = false
    if (document.activeElement === document.body) focusField()
  }, [disabled, focusField])

  async function run(value: string) {
    const sentence = value.trim()
    if (busy.current || locked || !sentence) return
    busy.current = true
    setPending(true)
    expand(false)
    input.current?.blur()
    onBusy?.(true)
    setProblem(undefined)
    setUndone(false)
    try {
      const dayContext = activeDay != null ? { active_day: activeDay } : {}
      const payload: TextEditSentence = question
        ? {
            text: sentence,
            clarification: {
              original_request: asked || text.trim() || sentence,
              question: question.question,
            },
            ...dayContext,
          }
        : history.length > 0
          ? { text: sentence, history: history.slice(-MAX_HISTORY_TURNS), ...dayContext }
          : { text: sentence, ...dayContext }
      const next = await submit(route, payload)
      if (!next.ok) {
        setProblem(next)
        // A conflict (FR-63) leaves a question about the old route: it is not asked again.
        if (next.reload) {
          setAsked('')
          reply('')
          setResult((prev) => (prev?.status === 'clarification' ? undefined : prev))
        }
        return
      }
      if (next.data.status === 'clarification') {
        setAsked((prev) => (question ? prev || sentence : sentence))
      } else {
        setAsked('')
      }
      if (next.data.status === 'applied') {
        onApply(next.data.route)
        setUndoVersion(next.data.route.version)
        write('')
      } else if (next.data.status === 'reply') {
        write('')
      }
      setHistory((prev) =>
        [
          ...prev,
          { role: 'user' as const, text: sentence },
          { role: 'assistant' as const, text: assistantSummary(next.data).slice(0, MAX_SENTENCE) },
        ].slice(-MAX_HISTORY_TURNS),
      )
      setResult(next.data)
      reply('')
    } catch {
      setProblem({
        ok: false,
        reload: false,
        message: en.messages.editFailed,
      })
    } finally {
      busy.current = false
      answered.current = true
      setPending(false)
      onBusy?.(false)
    }
  }

  /** CR-16. One step back, without the LLM. The conversation keeps it as a turn, so the assistant
   * knows that the change is gone. */
  async function takeBack() {
    if (busy.current || locked || !undo) return
    busy.current = true
    setPending(true)
    setUndoing(true)
    onBusy?.(true)
    setProblem(undefined)
    try {
      const next = await undo(route)
      if (!next.ok) {
        setProblem(next)
        if (next.reload) setUndoVersion(undefined)
        return
      }
      onApply(next.data)
      setUndoVersion(undefined)
      setResult(undefined)
      setHistory((prev) =>
        [...prev, { role: 'assistant' as const, text: t.editor.undone }].slice(-MAX_HISTORY_TURNS),
      )
      setUndone(true)
    } catch {
      setProblem({ ok: false, reload: false, message: en.messages.editFailed })
    } finally {
      busy.current = false
      setPending(false)
      setUndoing(false)
      onBusy?.(false)
    }
  }

  function send(e: FormEvent) {
    e.preventDefault()
    void run(question ? answer : text)
  }

  const value = question ? answer : text
  const outcome = result && result.status !== 'clarification' ? result : undefined
  const showingLatest = !pending && (!!(outcome && !problem) || !!question || undone)
  const canUndo = !!undo && !question && undoVersion === route.version
  const shownHistory = showingLatest ? history.slice(0, -1) : history
  const showPanel = !!(expanded || pending || problem || question || outcome || undone)
  const showSuggestions =
    expanded && !value && !question && !outcome && !problem && !pending && history.length === 0

  useEffect(() => {
    if (!showPanel || pending) return
    function onOutside(e: PointerEvent) {
      if (host.current && !host.current.contains(e.target as Node)) {
        expand(false)
        setProblem(undefined)
        if (question) {
          write('')
          reply('')
        }
        setAsked('')
        setResult(undefined)
        setUndone(false)
      }
    }
    document.addEventListener('pointerdown', onOutside)
    return () => document.removeEventListener('pointerdown', onOutside)
  }, [showPanel, pending, question])

  function dismiss() {
    if (pending) return
    expand(false)
    setProblem(undefined)
    if (question) {
      write('')
      reply('')
    }
    setAsked('')
    setResult(undefined)
    setUndone(false)
    input.current?.blur()
  }

  // Escape closes the panel wherever the focus is: it can be on the page behind it (NFR-20). A
  // window over the page, such as a visit's details, has its own Escape.
  useEffect(() => {
    if (!showPanel || pending) return
    function onEscape(e: KeyboardEvent) {
      if (e.key !== 'Escape' || e.isComposing || document.querySelector('dialog[open]')) return
      const inside = host.current?.contains(document.activeElement)
      dismiss()
      if (inside || document.activeElement === document.body) focusField()
    }
    document.addEventListener('keydown', onEscape)
    return () => document.removeEventListener('keydown', onEscape)
  })

  function clearChat() {
    if (pending) return
    setHistory([])
    setResult(undefined)
    setUndone(false)
    setProblem(undefined)
    setAsked('')
    reply('')
  }

  return (
    <form
      ref={host}
      className="ai-dock"
      data-pending={pending}
      aria-label="Rotala AI"
      onSubmit={send}
      onBlur={(e) => {
        if (e.relatedTarget && !e.currentTarget.contains(e.relatedTarget)) expand(false)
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
            ref={panel}
            key={pending ? 'waiting' : problem ? 'error' : (result?.status ?? 'suggestions')}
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
                aria-label={question ? t.common.cancel : t.editor.dismiss}
                onClick={dismiss}
              >
                <XIcon size={16} aria-hidden="true" />
              </button>
            )}
            {shownHistory.length > 0 && (
              <div className="ai-thread" role="log" aria-label={t.editor.chatLabel}>
                {!pending && (
                  <div className="ai-thread-bar">
                    <button type="button" className="inline-link" onClick={clearChat}>
                      {t.editor.clearChat}
                    </button>
                  </div>
                )}
                {shownHistory.map((turn, idx) => (
                  <p key={idx} className={`ai-msg ai-msg-${turn.role}`}>
                    {turn.text}
                  </p>
                ))}
              </div>
            )}
            {pending ? (
              <p role="status">{undoing ? t.editor.undoing : t.editor.updating}</p>
            ) : (
              <>
                {problem && (
                  <div role="alert" className="ai-error">
                    {messageText(problem.message)}{' '}
                    {problem.reload && (
                      <button type="button" className="inline-link" onClick={onReload}>
                        {t.common.reload}
                      </button>
                    )}
                  </div>
                )}
                {outcome && !problem && (
                  <Outcome
                    route={route}
                    result={outcome}
                    disabled={disabled}
                    onSend={(msg) => void run(msg)}
                    onAddPlace={onAddPlace}
                    findPlace={(name) => {
                      dismiss()
                      onFindPlace(name)
                    }}
                  />
                )}
                {undone && !problem && (
                  <p role="status" ref={undoneNote} tabIndex={-1} className="ai-reply-text">
                    {t.editor.undone}
                  </p>
                )}
                {canUndo && (
                  <div className="ai-options">
                    <button type="button" disabled={disabled} onClick={() => void takeBack()}>
                      <ArrowCounterClockwiseIcon size={16} weight="bold" aria-hidden="true" />
                      {t.editor.undo}
                    </button>
                  </div>
                )}
                {question && <p role="status">{question.question}</p>}
                {showSuggestions && (
                  <>
                    <p className="ai-heading">{t.editor.heading}</p>
                    <div
                      className="ai-suggestions"
                      role="group"
                      aria-label={t.editor.quickEditsLabel}
                    >
                      {quickEdits(route).map(({ id, text }) => {
                        const Icon = QUICK_EDIT_ICONS[id]
                        return (
                          <button
                            type="button"
                            key={id}
                            disabled={disabled}
                            onClick={() => {
                              write(text)
                              input.current?.focus()
                            }}
                          >
                            <Icon size={22} weight="duotone" aria-hidden="true" />
                            {text}
                          </button>
                        )
                      })}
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
                    {t.editor.note}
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
            aria-label={question ? t.editor.yourAnswer : t.editor.describe}
            aria-describedby={(expanded || question) && !pending ? 'edit-note' : undefined}
            disabled={pending || locked}
            value={value}
            placeholder={question ? t.editor.answerPlaceholder : t.editor.placeholder}
            onFocus={() => {
              if (!quiet.current) expand(true)
            }}
            onClick={() => expand(true)}
            onChange={(e) => {
              expand(true)
              setProblem(undefined)
              if (question) reply(e.target.value)
              else {
                write(e.target.value)
                setResult(undefined)
                setUndone(false)
              }
            }}
          />
          <button
            type="submit"
            className="ai-send"
            aria-label={t.editor.apply}
            disabled={disabled || !value.trim()}
          >
            <ArrowUpIcon size={22} weight="bold" aria-hidden="true" />
          </button>
        </div>
      </div>
    </form>
  )
}

/** The summary of an applied edit (FR-48), a grounded reply (CR-16), or why nothing changed. */
function Outcome({
  route,
  result,
  disabled,
  onSend,
  onAddPlace,
  findPlace,
}: {
  route: StoredRoute
  result: Exclude<TextEditResult, { status: 'clarification' }>
  disabled?: boolean
  onSend: (text: string) => void
  onAddPlace?: (place: SuggestedPlace) => void
  findPlace: (name: string) => void
}) {
  const t = useTexts()
  if (result.status === 'reply') {
    const inRoute = new Set(
      route.route.days.flatMap((d) =>
        d.stops.flatMap((s) => (s.place_id != null ? [s.place_id] : [])),
      ),
    )
    const hasCards = (result.suggested_places?.length ?? 0) > 0
    const extraOptions = (result.options ?? []).filter((opt) => {
      if (!hasCards) return true
      const lower = opt.toLocaleLowerCase('tr')
      return !(/\bekle\b/.test(lower) || /^add\b/.test(lower))
    })
    return (
      <div role="status" className="ai-outcome ai-reply">
        <p className="ai-reply-text">{result.reply}</p>
        {result.suggested_places && result.suggested_places.length > 0 && (
          <div className="ai-place-cards">
            {result.suggested_places.map((place: SuggestedPlace) => {
              const display = placeName(place)
              const category = t.route.categories[place.category_code] ?? place.category_code
              const added = inRoute.has(place.place_id)
              return (
                <div key={place.place_id} className="ai-place-card">
                  <div>
                    <strong>{display}</strong>
                    <span className="hint">
                      {category} · {place.district}
                    </span>
                  </div>
                  <button
                    type="button"
                    data-added={added || undefined}
                    disabled={disabled || added}
                    aria-label={t.editor.addSuggestion(display)}
                    onClick={() =>
                      onAddPlace
                        ? onAddPlace(place)
                        : onSend(t.editor.addSuggestion(place.name))
                    }
                  >
                    {added ? (
                      <CheckIcon size={14} weight="bold" aria-hidden="true" />
                    ) : (
                      <PlusIcon size={14} weight="bold" aria-hidden="true" />
                    )}
                    {added ? t.changes.added : t.search.add}
                  </button>
                </div>
              )
            })}
          </div>
        )}
        {extraOptions.length > 0 && (
          <div className="ai-options">
            {extraOptions.map((item) => (
              <button type="button" key={item} disabled={disabled} onClick={() => onSend(item)}>
                {item}
              </button>
            ))}
          </div>
        )}
      </div>
    )
  }
  if (result.status === 'rejected') {
    const supported = supportedText(result.supported_changes)
    const search = result.reason === 'unknown_place' || result.reason === 'ambiguous_place'
    return (
      <div role="status" className="ai-outcome">
        <p>{rejectionText(result)}</p>
        {supported && <p className="hint">{t.editor.youCanChange(supported)}</p>}
        {search && (
          <button
            type="button"
            className="inline-link"
            onClick={() => findPlace(result.place_name ?? '')}
          >
            {t.editor.searchForPlace}
          </button>
        )}
      </div>
    )
  }
  const changes = result.status === 'applied' ? result.changes.map(changeText) : []
  const notices = result.notices.filter((notice) => !isWarning(notice)).map(noticeText)
  const warnings = result.notices.filter(isWarning).map(noticeText)
  return (
    <div role="status" className="ai-outcome">
      {result.reply && <p className="ai-reply-text">{result.reply}</p>}
      {changes.length > 0 && (
        <ul aria-label={t.editor.changesLabel}>
          {changes.map((line, index) => (
            <li key={index}>{line}</li>
          ))}
        </ul>
      )}
      {!result.reply && changes.length + notices.length === 0 && (
        <p>{result.status === 'applied' ? t.editor.updated : t.editor.nothingChanged}</p>
      )}
      {notices.map((line, index) => (
        <p key={index} className={changes.length || result.reply ? 'hint' : undefined}>
          {line}
        </p>
      ))}
      {warnings.map((line, index) => (
        <p key={index} className="warn">
          <WarningIcon size={16} aria-hidden="true" />
          <span>{line}</span>
        </p>
      ))}
    </div>
  )
}
