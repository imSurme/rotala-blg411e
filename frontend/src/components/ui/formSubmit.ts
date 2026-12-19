import type { FormEvent } from 'react'

/** FR-21. Enter activates the native submitter. Direct form submissions without
 * a submitter use the same action, once, including form.requestSubmit(). */
export function submitAction(event: FormEvent<HTMLFormElement>) {
  event.preventDefault()
  if (!(event.nativeEvent as SubmitEvent).submitter)
    event.currentTarget.querySelector<HTMLButtonElement>('button[type="submit"]')?.click()
}
