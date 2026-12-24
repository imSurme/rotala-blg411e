/** Focuses a section's heading after the focused row was removed from its list (NFR-20). */
export function focusSection(id: string) {
  document.getElementById(`account-${id}`)?.focus()
}
