export type Role = 'owner' | 'admin' | 'member'
export type TaskStatus = 'todo' | 'in_progress' | 'done'

export interface Account { id: string; email: string }
export interface Session { user: Account; active_organization_id: string | null; csrf_token: string }
export interface Organization { id: string; name: string; role: Role }
export interface OrganizationSettings { id: string; name: string }
export interface Member { user_id: string; email: string; role: Role; created_at: string }
export interface Project { id: string; organization_id: string; name: string; description: string; created_at: string; updated_at: string }
export interface Task { id: string; organization_id: string; project_id: string; title: string; status: TaskStatus }
export interface Invitation { id: string; email: string; created_at: string; expires_at: string }
export interface SentInvitation extends Invitation { email_sent: boolean }
export interface AuditEvent { id: string; actor_user_id: string | null; action: string; outcome: 'denied' | 'allowed'; reason_code: string; request_id: string; created_at: string }
export interface Page<T> { items: T[]; total: number }

export const organizationPath = (id: string) => `/organizations/${encodeURIComponent(id)}`

export class ApiError extends Error {
  constructor(public status: number, message: string) {
    super(message)
  }
}

type RequestOptions = {
  method?: 'GET' | 'POST' | 'PATCH' | 'DELETE'
  body?: object
  csrf?: string
  signal?: AbortSignal
  anonymous?: boolean
}

export async function api<T>(path: string, options: RequestOptions = {}): Promise<T> {
  const { method = 'GET', body, csrf, signal, anonymous = false } = options
  const headers = new Headers({ Accept: 'application/json' })
  if (body !== undefined) headers.set('Content-Type', 'application/json')
  if (csrf) headers.set('X-CSRF-Token', csrf)
  const response = await fetch(`/api${path}`, {
    method, headers, credentials: 'same-origin', body: body === undefined ? undefined : JSON.stringify(body), signal,
  })
  if (response.status === 401 && !anonymous && !signal?.aborted) {
    window.dispatchEvent(new Event('workspace:session-expired'))
  }
  if (!response.ok) {
    const payload = await response.json().catch(() => null)
    const detail = payload?.detail
    const fallback = response.status === 422 ? 'Review the values you entered and try again.' : 'The request could not be completed.'
    throw new ApiError(response.status, typeof detail === 'string' ? detail : fallback)
  }
  if (response.status === 204) return undefined as T
  return response.json()
}
