/** SC-02, the text editor's behavior. Its contract and texts are in textEdits.test.tsx. */
import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { afterEach, expect, it, vi } from 'vitest'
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
