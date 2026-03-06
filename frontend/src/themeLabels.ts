function humanizeToken(token: string) {
  if (!token) return ''
  if (/^[A-Z]{1,2}[0-9]+$/.test(token)) return token
  if (token === 'COVID') return 'COVID'
  return token.charAt(0).toUpperCase() + token.slice(1).toLowerCase()
}

export function themeLabel(theme: string, _locale?: string) {
  if (!theme) return ''
  let parts = theme.split('_').filter(Boolean)
  // World Bank themes use WB_<id>_<label...>; drop prefix and numeric id.
  if (parts.length >= 3 && parts[0] === 'WB' && /^\d+$/.test(parts[1])) {
    parts = parts.slice(2)
  }
  if (!parts.length) return theme
  return parts.map(humanizeToken).join(' ')
}
