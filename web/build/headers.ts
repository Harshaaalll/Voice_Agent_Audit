// The safety headers of the live site. Vercel reads them from vercel.json; `vite preview` sends the same ones.

/** Header names and values. Throws when the file does anything other than set headers on every address. */
export function pageHeaders(vercelJson: string): Record<string, string> {
  const { $schema: _, headers, ...rest } = JSON.parse(vercelJson) as { $schema?: string; headers?: { source: string; headers: { key: string; value: string }[] }[] }
  const [rule, ...more] = headers ?? []
  if (!rule || more.length || rule.source !== '/(.*)' || Object.keys(rest).length) throw new Error('vercel.json must only set headers, once, for "/(.*)".')
  return Object.fromEntries(rule.headers.map((h) => [h.key, h.value]))
}
