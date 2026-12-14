/** SC-02, natural language UI. The client boundary is supplied by WBS-6.2. */
import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { expect, it, vi } from 'vitest'
import { TextEditor } from '@/routes/TextEditor'
import { STORED } from './storedRoute'

it('keeps the original question and reply together and shows the summary (FR-44–49)', async () => {
  const user = userEvent.setup()
  const submit = vi
    .fn()
    .mockResolvedValueOnce({
      kind: 'question',
      question: 'Which day?',
      options: ['Day 1', 'Day 2'],
    })
    .mockResolvedValueOnce({ kind: 'applied', route: STORED, summary: 'Day 2 updated.' })
  const onApply = vi.fn()
  render(<TextEditor route={STORED} submit={submit} onApply={onApply} onReload={vi.fn()} />)
  await user.click(screen.getByLabelText('Describe a change'))
  expect(screen.getByText(/personal information/i)).toBeVisible()
  await user.type(screen.getByLabelText('Describe a change'), 'Daha fazla müze')
  await user.click(screen.getByRole('button', { name: 'Apply change' }))
  await user.click(await screen.findByRole('button', { name: 'Day 2' }))
  expect(submit).toHaveBeenLastCalledWith(STORED, {
    text: 'Daha fazla müze',
    question: 'Which day?',
    answer: 'Day 2',
  })
  expect(onApply).toHaveBeenCalledWith(STORED)
  expect(await screen.findByText('Day 2 updated.')).toBeVisible()
  expect(document.querySelector('.ai-edges')).toBeNull()
})
it('keeps the route unchanged on a conflict (FR-63)', async () => {
  const user = userEvent.setup(),
    apply = vi.fn()
  render(
    <TextEditor
      route={STORED}
      submit={async () => ({ kind: 'refused', message: 'Changed elsewhere', reload: true })}
      onApply={apply}
      onReload={vi.fn()}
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
  render(<TextEditor route={STORED} submit={submit} onApply={vi.fn()} onReload={vi.fn()} />)
  await user.click(screen.getByLabelText('Describe a change'))
  await user.click(screen.getByRole('button', { name: 'Add more museums' }))
  const button = screen.getByRole('button', { name: 'Apply change' })
  await user.dblClick(button)
  expect(submit).toHaveBeenCalledTimes(1)
  expect(button).toBeDisabled()
  expect(screen.getByRole('status')).toHaveTextContent('Updating your trip')
  expect(document.querySelector('.ai-edges')).toHaveAttribute('aria-hidden', 'true')
  fail()
  expect(await screen.findByRole('alert')).toHaveTextContent('Try again')
  expect(screen.getByLabelText('Describe a change')).toHaveValue('Add more museums')
  expect(button).toBeEnabled()
  expect(document.querySelector('.ai-edges')).toBeNull()
})

it('expands on focus, preserves unsent text on Escape and submits with Enter (FR-44, NFR-20)', async () => {
  const user = userEvent.setup()
  const submit = vi.fn().mockResolvedValue({ kind: 'applied', route: STORED, summary: 'Budget updated.' })
  render(<TextEditor route={STORED} submit={submit} onApply={vi.fn()} onReload={vi.fn()} />)
  const bar = screen.getByRole('form', { name: 'Rotala AI' })
  const field = screen.getByRole('textbox', { name: 'Describe a change' })
  expect(bar).toContainElement(field)
  expect(document.querySelector('.ai-edges')).toBeNull()
  expect(screen.queryByText('Reduce walking')).toBeNull()
  await user.click(field)
  const suggestions = screen.getByRole('group', { name: 'Quick edits' })
  expect(field.closest('.ai-rim')).toContainElement(suggestions)
  expect(suggestions).toContainElement(screen.getByText('Reduce walking'))
  expect(document.querySelector('.ai-edges')).toBeInTheDocument()
  await user.keyboard('Bütçeyi 3000 TL yap{Escape}')
  expect(document.querySelector('.ai-edges')).toBeNull()
  expect(screen.queryByText('Reduce walking')).toBeNull()
  expect(field).toHaveValue('Bütçeyi 3000 TL yap')
  await user.click(field)
  await user.keyboard('{Enter}')
  expect(submit).toHaveBeenCalledWith(STORED, { text: 'Bütçeyi 3000 TL yap' })
  expect(await screen.findByRole('status')).toHaveTextContent('Budget updated.')
  await user.click(screen.getByRole('button', { name: 'Dismiss' }))
  expect(screen.queryByText('Budget updated.')).toBeNull()
})

it('leaves the route usable and drops the edge light on blur and unmount (NFR-19, NFR-20)', async () => {
  const user = userEvent.setup()
  const { unmount } = render(
    <>
      <TextEditor route={STORED} onApply={vi.fn()} onReload={vi.fn()} />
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
