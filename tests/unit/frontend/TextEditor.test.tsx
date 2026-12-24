/** SC-02, the text editor's behavior. Its contract and texts are in textEdits.test.tsx. */
import { act, render, screen } from '@testing-library/react'
import userEvent, { type UserEvent } from '@testing-library/user-event'
import { useState, type ComponentProps } from 'react'
import { afterEach, describe, expect, it, vi } from 'vitest'
import type { StoredRoute } from '@/api/savedRoutes'
import { TEXTS, chooseLanguage } from '@/i18n'
import { TextEditor, type TextEditClient } from '@/routes/TextEditor'
import { STORED } from './storedRoute'

const applied = {
  ok: true,
  data: {
    status: 'applied',
    route: STORED,
    changes: [{ type: 'set_budget', budget_try: '3000.00' }],
    notices: [],
  },
} as const satisfies Awaited<ReturnType<TextEditClient>>

it('keeps the original question and reply together and shows the summary (FR-44–49)', async () => {
  const user = userEvent.setup()
  const submit = vi
    .fn()
    .mockResolvedValueOnce({
      ok: true,
      data: {
        status: 'clarification',
        reason: 'llm',
        question: 'Which day?',
        options: ['Day 1', 'Day 2'],
      },
    })
    .mockResolvedValueOnce(applied)
  const onApply = vi.fn()
  render(<TextEditor route={STORED} submit={submit} onApply={onApply} onReload={vi.fn()} onFindPlace={vi.fn()} />)
  await user.click(screen.getByLabelText('Describe a change'))
  expect(screen.getByText(/personal information/i)).toBeVisible()
  await user.type(screen.getByLabelText('Describe a change'), 'Daha fazla müze')
  await user.click(screen.getByRole('button', { name: 'Apply change' }))
  await user.click(await screen.findByRole('button', { name: 'Day 2' }))
  expect(submit).toHaveBeenLastCalledWith(STORED, {
    text: 'Day 2',
    clarification: { original_request: 'Daha fazla müze', question: 'Which day?' },
  })
  expect(onApply).toHaveBeenCalledWith(STORED)
  expect(await screen.findByText('Budget set to ₺3,000.')).toBeVisible()
  expect(document.querySelector('.ai-edges')).toBeNull()
})
it('keeps the route unchanged on a conflict (FR-63)', async () => {
  const user = userEvent.setup(),
    apply = vi.fn()
  render(
    <TextEditor
      route={STORED}
      submit={async () => ({ ok: false, message: 'Changed elsewhere', reload: true })}
      onApply={apply}
      onReload={vi.fn()} onFindPlace={vi.fn()}
    />,
  )
  await user.type(screen.getByLabelText('Describe a change'), 'Lower my budget')
  await user.click(screen.getByRole('button', { name: 'Apply change' }))
  expect(await screen.findByText('Changed elsewhere')).toBeVisible()
  expect(screen.getByRole('button', { name: 'Reload' })).toBeVisible()
  expect(apply).not.toHaveBeenCalled()
})

it('locks duplicate requests and keeps the original text after a connection failure (FR-44, NFR-05)', async () => {
  const user = userEvent.setup()
  let fail!: () => void
  const submit = vi.fn().mockImplementation(
    () =>
      new Promise((_, reject) => {
        fail = reject
      }),
  )
  render(<TextEditor route={STORED} submit={submit} onApply={vi.fn()} onReload={vi.fn()} onFindPlace={vi.fn()} />)
  await user.click(screen.getByLabelText('Describe a change'))
  await user.click(screen.getByRole('button', { name: 'No museums' }))
  const button = screen.getByRole('button', { name: 'Apply change' })
  await user.dblClick(button)
  expect(submit).toHaveBeenCalledTimes(1)
  expect(button).toBeDisabled()
  expect(screen.getByRole('status')).toHaveTextContent('Rotala AI is thinking')
  expect(document.querySelector('.ai-edges')).toHaveAttribute('aria-hidden', 'true')
  fail()
  expect(await screen.findByRole('alert')).toHaveTextContent('Try again')
  expect(screen.getByLabelText('Describe a change')).toHaveValue('No museums')
  expect(button).toBeEnabled()
  expect(document.querySelector('.ai-edges')).toBeNull()
})

it('expands on focus, preserves unsent text on Escape and submits with Enter (FR-44, NFR-20)', async () => {
  const user = userEvent.setup()
  const submit = vi.fn().mockResolvedValue(applied)
  render(<TextEditor route={STORED} submit={submit} onApply={vi.fn()} onReload={vi.fn()} onFindPlace={vi.fn()} />)
  const bar = screen.getByRole('form', { name: 'Rotala AI' })
  const field = screen.getByRole('textbox', { name: 'Describe a change' })
  expect(bar).toContainElement(field)
  expect(document.querySelector('.ai-edges')).toBeNull()
  expect(screen.queryByText('Walk at most 5 minutes')).toBeNull()
  await user.click(field)
  const suggestions = screen.getByRole('group', { name: 'Quick edits' })
  expect(field.closest('.ai-rim')).toContainElement(suggestions)
  expect(suggestions).toContainElement(screen.getByText('Walk at most 5 minutes'))
  expect(document.querySelector('.ai-edges')).toBeInTheDocument()
  await user.keyboard('Bütçeyi 3000 TL yap{Escape}')
  expect(document.querySelector('.ai-edges')).toBeNull()
  expect(screen.queryByText('Walk at most 5 minutes')).toBeNull()
  expect(field).toHaveValue('Bütçeyi 3000 TL yap')
  await user.click(field)
  await user.keyboard('{Enter}')
  expect(submit).toHaveBeenCalledWith(STORED, { text: 'Bütçeyi 3000 TL yap' })
  expect(await screen.findByRole('status')).toHaveTextContent('Budget set to ₺3,000.')
  await user.click(screen.getByRole('button', { name: 'Dismiss' }))
  expect(screen.queryByText('Budget set to ₺3,000.')).toBeNull()
})

describe('the keyboard after an answer (NFR-20)', () => {
  const field = () => screen.getByRole('textbox')
  const answered = async (submit: TextEditClient) => {
    const user = userEvent.setup()
    render(
      <>
        <TextEditor route={STORED} submit={submit} onApply={vi.fn()} onReload={vi.fn()} onFindPlace={vi.fn()} />
        <button>Outside</button>
      </>,
    )
    await user.type(field(), 'Lower my budget{Enter}')
    return user
  }
  afterEach(() => vi.unstubAllGlobals())

  it('returns to the text field, without opening the panel for typing', async () => {
    await answered(vi.fn().mockResolvedValue(applied))

    expect(await screen.findByText('Budget set to ₺3,000.')).toBeVisible()
    expect(field()).toHaveFocus()
    expect(document.querySelector('.ai-edges')).toBeNull()
  })

  it('returns to the text field after a failure too', async () => {
    await answered(vi.fn().mockRejectedValue(new Error('offline')))

    expect(await screen.findByRole('alert')).toBeVisible()
    expect(field()).toHaveFocus()
  })

  it('does not open the keyboard of a phone over the answer', async () => {
    vi.stubGlobal('matchMedia', (query: string) => ({
      matches: query === '(pointer: coarse)',
      addEventListener: vi.fn(),
      removeEventListener: vi.fn(),
    }))
    await answered(vi.fn().mockResolvedValue(applied))

    expect(await screen.findByText('Budget set to ₺3,000.')).toBeVisible()
    expect(field()).not.toHaveFocus()
  })

  it('stays where the traveler went while waiting', async () => {
    let answer!: (result: typeof applied) => void
    const user = await answered(
      vi.fn(() => new Promise<typeof applied>((resolve) => (answer = resolve))),
    )
    await user.click(screen.getByRole('button', { name: 'Outside' }))
    act(() => answer(applied))

    expect(await screen.findByText('Budget set to ₺3,000.')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Outside' })).toHaveFocus()
  })

  it('closes with Escape from anywhere on the page, but not under an open window', async () => {
    const user = await answered(vi.fn().mockResolvedValue(applied))
    await screen.findByText('Budget set to ₺3,000.')
    act(() => (document.activeElement as HTMLElement).blur())
    const dialog = document.createElement('dialog')
    dialog.setAttribute('open', '')
    document.body.append(dialog)
    await user.keyboard('{Escape}')
    expect(screen.getByText('Budget set to ₺3,000.')).toBeVisible()
    dialog.remove()

    await user.keyboard('{Escape}')

    expect(screen.queryByText('Budget set to ₺3,000.')).toBeNull()
  })

  it('opens the panel again when the traveler types after an answer', async () => {
    const user = await answered(vi.fn().mockResolvedValue(applied))
    await screen.findByText('Budget set to ₺3,000.')

    await user.keyboard('More')

    expect(field()).toHaveValue('More')
    expect(screen.getByText(/personal information/i)).toBeVisible()
  })
})

it('leaves the route usable and drops the edge light on blur and unmount (NFR-19, NFR-20)', async () => {
  const user = userEvent.setup()
  const { unmount } = render(
    <>
      <TextEditor route={STORED} submit={vi.fn()} onApply={vi.fn()} onReload={vi.fn()} onFindPlace={vi.fn()} />
      <button>Outside</button>
    </>,
  )
  const field = screen.getByRole('textbox')
  await user.type(field, 'Change the budget')
  expect(document.querySelector('.ai-edges')).toBeInTheDocument()
  expect(screen.queryByRole('group', { name: 'Quick edits' })).toBeNull()
  await user.click(screen.getByText('Outside'))
  expect(document.querySelector('.ai-edges')).toBeNull()
  await user.click(field)
  expect(field).toHaveValue('Change the budget')
  unmount()
  expect(document.querySelector('.ai-edges')).toBeNull()
})

it('disables the quick edits while an answer is pending or the route is locked (NFR-05)', async () => {
  const user = userEvent.setup()
  const props = { route: STORED, submit: vi.fn(), onApply: vi.fn(), onReload: vi.fn(), onFindPlace: vi.fn() }
  const { rerender } = render(<TextEditor {...props} />)
  await user.click(screen.getByRole('textbox'))
  rerender(<TextEditor {...props} locked />)
  for (const name of ['Walk at most 5 minutes', 'No museums', 'Make the budget 12000 TL'])
    expect(screen.getByRole('button', { name })).toBeDisabled()
})

afterEach(() => act(() => chooseLanguage('en')))

const question = {
  ok: true,
  data: { status: 'clarification', reason: 'llm', question: 'Which day?', options: ['Day 1', 'Day 2'] },
} as const satisfies Awaited<ReturnType<TextEditClient>>

it('drops a question about the old route after a version conflict (FR-63, CR-16)', async () => {
  const user = userEvent.setup()
  const submit = vi
    .fn()
    .mockResolvedValueOnce(question)
    .mockResolvedValueOnce({ ok: false, message: 'Changed elsewhere', reload: true })
  render(<TextEditor route={STORED} submit={submit} onApply={vi.fn()} onReload={vi.fn()} onFindPlace={vi.fn()} />)
  await user.type(screen.getByLabelText('Describe a change'), 'Daha fazla müze')
  await user.click(screen.getByRole('button', { name: 'Apply change' }))
  await user.click(await screen.findByRole('button', { name: 'Day 2' }))
  expect(await screen.findByText('Changed elsewhere')).toBeVisible()
  expect(screen.queryByText('Which day?', { selector: '[role="status"]' })).toBeNull()
  expect(screen.queryByRole('button', { name: 'Day 1' })).toBeNull()
  expect(screen.getByRole('textbox', { name: 'Describe a change' })).toBeInTheDocument()
})

it('describes the answer field with the privacy note while a question is open (NFR-20, CR-16)', async () => {
  const user = userEvent.setup()
  render(
    <TextEditor
      route={STORED}
      submit={vi.fn().mockResolvedValue(question)}
      onApply={vi.fn()}
      onReload={vi.fn()}
      onFindPlace={vi.fn()}
    />,
  )
  await user.type(screen.getByLabelText('Describe a change'), 'Daha fazla müze')
  await user.click(screen.getByRole('button', { name: 'Apply change' }))
  const answer = await screen.findByRole('textbox', { name: 'Your answer' })
  expect(answer).toHaveAttribute('aria-describedby', 'edit-note')
  expect(document.getElementById('edit-note')).toBeInTheDocument()
})

it('keeps the conversation as a log in the chosen language (NFR-20, NFR-31, CR-16)', async () => {
  act(() => chooseLanguage('tr'))
  const user = userEvent.setup()
  const submit = vi.fn().mockResolvedValue({ ok: true, data: { status: 'unchanged', notices: [] } })
  render(<TextEditor route={STORED} submit={submit} onApply={vi.fn()} onReload={vi.fn()} onFindPlace={vi.fn()} />)
  const field = screen.getByRole('textbox', { name: TEXTS.tr.editor.describe })
  await user.type(field, 'Bir şey yap{Enter}')
  await screen.findByText(TEXTS.tr.editor.nothingChanged)
  await user.type(field, 'Bir şey daha yap{Enter}')
  await vi.waitFor(() => expect(submit).toHaveBeenCalledTimes(2))
  expect(submit.mock.calls[1][1].history).toEqual([
    { role: 'user', text: 'Bir şey yap' },
    { role: 'assistant', text: TEXTS.tr.editor.nothingChanged },
  ])
  expect(await screen.findByRole('log', { name: TEXTS.tr.editor.chatLabel })).toBeInTheDocument()
})

describe('undo of the last assistant edit (CR-16)', () => {
  const EDITED = { ...STORED, version: STORED.version + 1 }
  const RESTORED = { ...STORED, version: STORED.version + 2 }
  const edited = { ok: true, data: { ...applied.data, route: EDITED } } as const
  type Undo = NonNullable<ComponentProps<typeof TextEditor>['undo']>

  /** Keeps the route like RouteView does. */
  function Page({ undo, submit, later }: { undo: Undo; submit: TextEditClient; later?: StoredRoute }) {
    const [route, setRoute] = useState<StoredRoute>(STORED)
    return (
      <>
        <TextEditor
          route={route}
          submit={submit}
          undo={undo}
          onApply={setRoute}
          onReload={vi.fn()}
          onFindPlace={vi.fn()}
        />
        <button onClick={() => later && setRoute(later)}>Another change</button>
        <output>{route.version}</output>
      </>
    )
  }
  const ask = async (user: UserEvent, sentence = 'Budget 3000') =>
    user.type(screen.getByRole('textbox'), `${sentence}{Enter}`)
  const undoButton = () => screen.queryByRole('button', { name: 'Undo last edit' })

  it('takes the edit back with the keyboard, says so and removes the button (NFR-20)', async () => {
    const user = userEvent.setup()
    const undo = vi.fn<Undo>().mockResolvedValue({ ok: true, data: RESTORED })
    const submit = vi.fn<TextEditClient>().mockResolvedValue(edited)
    render(<Page undo={undo} submit={submit} />)
    expect(undoButton()).toBeNull()
    await ask(user)
    await screen.findByText('Budget set to ₺3,000.')

    act(() => undoButton()!.focus())
    await user.keyboard('{Enter}')

    expect(undo).toHaveBeenCalledExactlyOnceWith(EDITED)
    const done = await screen.findByText('The last edit was undone.')
    expect(done).toHaveAttribute('role', 'status')
    expect(done).toHaveFocus()
    expect(undoButton()).toBeNull()
    expect(screen.getByText(String(RESTORED.version))).toBeInTheDocument()
    // The next message tells the assistant that the change is gone.
    await ask(user, 'Thanks')
    expect(submit.mock.lastCall![1].history!.at(-1)).toEqual({
      role: 'assistant',
      text: 'The last edit was undone.',
    })
  })

  it('stays available after the panel is closed or a question is asked', async () => {
    const user = userEvent.setup()
    const submit = vi
      .fn<TextEditClient>()
      .mockResolvedValueOnce(edited)
      .mockResolvedValue({
        ok: true,
        data: { status: 'reply', reply: 'You are welcome.', suggested_places: [], options: [] },
      })
    render(<Page undo={vi.fn()} submit={submit} />)
    await ask(user)
    await user.click(await screen.findByRole('button', { name: 'Dismiss' }))
    expect(undoButton()).toBeNull()
    await user.click(screen.getByRole('textbox'))
    expect(undoButton()).toBeEnabled()
    await ask(user, 'Thanks')
    await screen.findByText('You are welcome.')
    expect(undoButton()).toBeEnabled()
  })

  it('goes away when the route changes in another way (FR-63)', async () => {
    const user = userEvent.setup()
    render(<Page undo={vi.fn()} submit={async () => edited} later={RESTORED} />)
    await ask(user)
    await screen.findByText('Budget set to ₺3,000.')
    act(() => screen.getByText('Another change').click())
    expect(undoButton()).toBeNull()
  })

  it('asks for a reload on a conflict and can be tried again after a lost connection', async () => {
    const user = userEvent.setup()
    const undo = vi
      .fn<Undo>()
      .mockRejectedValueOnce(new Error('offline'))
      .mockResolvedValueOnce({
        ok: false,
        reload: true,
        message: 'There is no assistant edit to undo',
      })
    render(<Page undo={undo} submit={async () => edited} />)
    await ask(user)
    await screen.findByText('Budget set to ₺3,000.')

    await user.click(undoButton()!)
    expect(await screen.findByRole('alert')).toBeVisible()
    await user.click(undoButton()!)

    expect(await screen.findByText('There is no assistant edit to undo')).toBeVisible()
    expect(screen.getByRole('button', { name: 'Reload' })).toBeVisible()
    expect(undoButton()).toBeNull()
    expect(screen.getByText(String(EDITED.version))).toBeInTheDocument()
  })

  it('is Turkish when the traveler chose Turkish (NFR-31)', async () => {
    act(() => chooseLanguage('tr'))
    const user = userEvent.setup()
    const undo = vi.fn<Undo>().mockResolvedValueOnce({
      ok: false,
      reload: true,
      message: 'There is no assistant edit to undo',
    })
    render(<Page undo={undo} submit={async () => edited} />)
    await ask(user)
    await user.click(await screen.findByRole('button', { name: 'Son düzenlemeyi geri al' }))
    expect(await screen.findByText('Geri alınacak bir asistan düzenlemesi yok')).toBeVisible()
    expect(TEXTS.tr.editor.undone).toBe('Son düzenleme geri alındı.')
  })
})
