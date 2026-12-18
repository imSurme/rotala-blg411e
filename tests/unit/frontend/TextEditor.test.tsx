/** SC-02, the text editor's behavior. Its contract and texts are in textEdits.test.tsx. */
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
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
  expect(screen.getByRole('status')).toHaveTextContent('Updating your trip')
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
  expect(screen.queryByText('Walk at most 10 minutes')).toBeNull()
  await user.click(field)
  const suggestions = screen.getByRole('group', { name: 'Quick edits' })
  expect(field.closest('.ai-rim')).toContainElement(suggestions)
  expect(suggestions).toContainElement(screen.getByText('Walk at most 10 minutes'))
  expect(document.querySelector('.ai-edges')).toBeInTheDocument()
  await user.keyboard('Bütçeyi 3000 TL yap{Escape}')
  expect(document.querySelector('.ai-edges')).toBeNull()
  expect(screen.queryByText('Walk at most 10 minutes')).toBeNull()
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
  for (const name of ['Walk at most 10 minutes', 'No museums', 'Make the budget 8000 TL'])
    expect(screen.getByRole('button', { name })).toBeDisabled()
})
