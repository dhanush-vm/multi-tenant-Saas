import { useEffect, useId, useRef, type ReactNode } from 'react'
import type { Role } from './api'

export type IconName = 'brand' | 'projects' | 'members' | 'settings' | 'audit' | 'mail' | 'logout' | 'plus' | 'check' | 'close'

export function Icon({ name }: { name: IconName }) {
  return <span className={`icon icon-${name}`} aria-hidden="true" />
}

export function Brand() {
  return <div className="brand"><span className="brand-mark"><Icon name="brand" /></span><span>Cloud Workspace</span></div>
}

export function initials(value: string) {
  return value.trim().split(/\s+/).slice(0, 2).map((word) => word[0]?.toUpperCase()).join('') || 'CW'
}

export function RoleBadge({ role }: { role: Role }) {
  return <span className={`badge badge-${role}`}>{role[0].toUpperCase() + role.slice(1)}</span>
}

export function formatDate(value: string) {
  return new Intl.DateTimeFormat(undefined, { dateStyle: 'medium', timeStyle: 'short' }).format(new Date(value))
}

export function Notice({ children, tone = 'error' }: { children?: ReactNode; tone?: 'error' | 'success' }) {
  return children ? <p className={`notice notice-${tone}`} role={tone === 'error' ? 'alert' : 'status'}>{children}</p> : null
}

export function Loading({ children = 'Loading…' }: { children?: ReactNode }) {
  return <div className="panel loading" role="status"><span className="spinner" />{children}</div>
}

export function Empty({ icon, title, children }: { icon: IconName; title: string; children?: ReactNode }) {
  return <div className="panel empty"><div className="empty-icon"><Icon name={icon} /></div><h2>{title}</h2>{children}</div>
}

export function QueryError({ error, retry }: { error: string; retry: () => void }) {
  return <div className="panel retry"><Notice>{error}</Notice><button className="button secondary" onClick={retry}>Try again</button></div>
}

export function Pager({ offset, total, limit, setOffset }: {
  offset: number; total: number; limit: number; setOffset: (offset: number) => void;
}) {
  if (offset === 0 && total <= limit) return null
  return <div className="pager">
    <span>{total ? `${Math.min(offset + 1, total)}–${Math.min(offset + limit, total)} of ${total}` : '0 results'}</span>
    <div className="actions">
      <button className="button secondary compact" disabled={offset === 0} onClick={() => setOffset(Math.max(0, offset - limit))}>Previous</button>
      <button className="button secondary compact" disabled={offset + limit >= total} onClick={() => setOffset(offset + limit)}>Next</button>
    </div>
  </div>
}

export function Modal({ title, busy = false, onClose, children }: {
  title: string; busy?: boolean; onClose: () => void; children: ReactNode;
}) {
  const ref = useRef<HTMLDialogElement>(null)
  const label = useId()
  useEffect(() => {
    const dialog = ref.current
    dialog?.showModal()
    return () => { dialog?.close() }
  }, [])
  return <dialog ref={ref} className="modal" aria-labelledby={label} onCancel={(event) => {
    event.preventDefault()
    if (!busy) onClose()
  }}>
    <div className="modal-heading"><h2 id={label}>{title}</h2><button className="icon-button" aria-label="Close dialog" disabled={busy} onClick={onClose}><Icon name="close" /></button></div>
    {children}
  </dialog>
}
