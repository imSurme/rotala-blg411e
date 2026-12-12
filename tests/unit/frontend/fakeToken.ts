/** An unsigned JWT-shaped access token for tests: only its `sub` (the user id) is read. */
export function fakeToken(userId: string): string {
  const payload = btoa(JSON.stringify({ sub: userId, iat: 0, exp: 0 }))
    .replace(/\+/g, '-')
    .replace(/\//g, '_')
    .replace(/=+$/, '')
  return `eyJhbGciOiJIUzI1NiJ9.${payload}.signature`
}
