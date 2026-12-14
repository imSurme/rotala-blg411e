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
  await user.click(screen.getByRole('button', { name: 'Add more museums' }))
  const button = screen.getByRole('button', { name: 'Apply change' })
  await user.dblClick(button)
  expect(submit).toHaveBeenCalledTimes(1)
  expect(button).toBeDisabled()
  expect(screen.getByRole('status')).toHaveTextContent('Updating your trip')
  fail()
  expect(await screen.findByRole('alert')).toHaveTextContent('Try again')
  expect(screen.getByLabelText('Describe a change')).toHaveValue('Add more museums')
  expect(button).toBeEnabled()
})
