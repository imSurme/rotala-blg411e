import { useRef, useState, type FormEvent } from 'react'
import { PencilSimpleLineIcon } from '@phosphor-icons/react'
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
  const input = useRef<HTMLTextAreaElement>(null)
  const question = result?.kind === 'question' ? result : null
  const [problem, setProblem] = useState<Extract<Reply, { kind: 'refused' }>>()
  const disabled = pending || locked || !submit
  function clear() {
    setResult(undefined)
    setProblem(undefined)
    write('')
    reply('')
  }
  async function run(value: string) {
    if (!submit || busy.current || locked || !value.trim()) return
    busy.current = true
    setPending(true)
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
  return (
    <details className="text-editor" open={submit ? true : undefined}>
      <summary>
        <PencilSimpleLineIcon size={19} />
        Edit with text
      </summary>
      <form onSubmit={send}>
        {!submit && (
          <p className="notice">
            Text editing is not connected yet. You can still edit stops by hand.
          </p>
        )}
        {question && (
          <p className="question" role="status">
            {question.question}
          </p>
        )}
        <label className="field">
          {question ? 'Your answer' : 'Describe a change'}
          <textarea
            ref={input}
            className="input"
            aria-describedby="edit-note"
            disabled={disabled}
            rows={2}
            value={question ? answer : text}
            placeholder={question ? 'Your answer' : 'e.g. Add more museums'}
            onChange={(e) => {
              if (question) reply(e.target.value)
              else {
                write(e.target.value)
                setResult(undefined)
              }
            }}
          />
        </label>
        <small className="hint" id="edit-note">
          English or Turkish. Please leave out personal information.
        </small>
        {question ? (
          <div className="suggestions">
            {question.options.map((option) => (
              <button
                type="button"
                className="chip-button"
                key={option}
                disabled={disabled}
                onClick={() => void run(option)}
              >
                {option}
              </button>
            ))}
          </div>
        ) : (
          <div className="suggestions">
            {['Add more museums', 'Reduce walking'].map((sample) => (
              <button
                className="chip-button"
                type="button"
                disabled={disabled}
                key={sample}
                onClick={() => {
                  write(sample)
                  setResult(undefined)
                  input.current?.focus()
                }}
              >
                {sample}
              </button>
            ))}
          </div>
        )}
        {problem && (
          <div role="alert" className="form-error">
            {problem.message}{' '}
            {problem.reload && (
              <button type="button" className="inline-link" onClick={onReload}>
                Reload
              </button>
            )}
          </div>
        )}
        {pending ? (
          <p role="status">Updating your trip…</p>
        ) : (
          result?.kind === 'applied' && (
            <p role="status" className="notice">
              {result.summary}
            </p>
          )
        )}
        <div className="route-actions">
          <button
            type="submit"
            className="chip-button chip-primary"
            disabled={disabled || !(question ? answer : text).trim()}
          >
            Apply change
          </button>
          {question && (
            <button type="button" disabled={pending} className="chip-button" onClick={clear}>
              Cancel
            </button>
          )}
        </div>
      </form>
    </details>
  )
}
