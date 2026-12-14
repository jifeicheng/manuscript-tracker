import { i18n, t } from './i18n'
import type { SyncStatus } from './types'

export const TOKEN_KEY = 'tracker.token'
const configuredBase = (import.meta.env.VITE_API_BASE_URL ?? '').replace(/\/+$/, '')
const API = configuredBase.endsWith('/api') ? configuredBase : configuredBase + '/api'
let unauthorized = () => {}

export function onUnauthorized(handler: () => void) {
  unauthorized = handler
}

export class ApiError extends Error {
  constructor(message: string, readonly status: number, readonly sync?: SyncStatus) {
    super(message)
  }
}

export function errorText(error: unknown) {
  return error instanceof Error ? error.message : t('common.failed')
}

export async function api<T>(path: string, options: { method?: string; body?: object; public?: boolean } = {}): Promise<T> {
  const headers = new Headers({ Accept: 'application/json', 'Accept-Language': i18n.global.locale.value })
  const token = localStorage.getItem(TOKEN_KEY)
  if (token && !options.public) headers.set('Authorization', 'Bearer ' + token)
  if (options.body) headers.set('Content-Type', 'application/json')
  let response: Response
  try {
    response = await fetch(API + path, {
      method: options.method,
      headers,
      body: options.body ? JSON.stringify(options.body) : undefined,
    })
  } catch {
    throw new ApiError(t('common.offline'), 0)
  }
  const data = await response.json().catch(() => null)
  if (!response.ok) {
    if (response.status === 401 && !options.public && token === localStorage.getItem(TOKEN_KEY)) unauthorized()
    throw new ApiError(data?.error || t('common.http', { code: response.status }), response.status, data?.sync)
  }
  if (data === null) throw new ApiError(t('common.invalid'), response.status)
  return data as T
}

