import { useState, type FormEvent, type ReactNode } from 'react'
import { api, type Organization, type Session } from './api'
import { Audit, Invitations, Members, Settings } from './administration'
import { useMutation, useQuery } from './hooks'
import { Projects } from './projects'
import { Brand, Empty, Icon, Loading, Modal, Notice, QueryError, RoleBadge, initials, type IconName } from './ui'

type View = 'projects' | 'members' | 'invitations' | 'settings' | 'audit'
const navigation: { view: View; title: string; icon: IconName; manager?: boolean }[] = [
  { view: 'projects', title: 'Projects', icon: 'projects' },
  { view: 'members', title: 'Members', icon: 'members' },
  { view: 'invitations', title: 'Invitations', icon: 'mail', manager: true },
  { view: 'settings', title: 'Settings', icon: 'settings' },
  { view: 'audit', title: 'Audit trail', icon: 'audit', manager: true },
]

export function Workspace({ session, onSession, onSignOut, message, onMessageDismiss }: {
  session: Session; onSession: (session: Session) => void; onSignOut: () => void; message: string; onMessageDismiss: () => void;
}) {
  const memberships = useQuery<Organization[]>('/organizations')
  const change = useMutation()
  const logout = useMutation()
  const [view, setView] = useState<View>('projects')
  const [creating, setCreating] = useState(false)
  const [names, setNames] = useState<Record<string, string>>({})
  const [selected, setSelected] = useState<Organization>()
  const activeId = session.active_organization_id
  const available = memberships.data ?? (memberships.loading && selected ? [selected] : [])
  const access = available.find((organization) => organization.id === activeId)
  const active = access && { ...access, name: names[access.id] ?? access.name }
  const manager = active?.role === 'owner' || active?.role === 'admin'
  const isBusy = change.busy || logout.busy
  const items = navigation.filter((item) => !item.manager || manager)
  const current = items.some((item) => item.view === view) ? view : 'projects'

  function openOrganization(id: string) {
    if (!id || isBusy) return
    void change.run((signal) => api<Organization>('/session/organization', {
      method: 'POST', csrf: session.csrf_token, signal, body: { organization_id: id },
    }), (next) => {
      setSelected(next)
      setView('projects')
      onSession({ ...session, active_organization_id: next.id })
      onMessageDismiss()
      memberships.reload()
    })
  }

  function signOut() {
    void logout.run((signal) => api('/auth/logout', { method: 'POST', csrf: session.csrf_token, signal }), onSignOut)
  }

  function renderScreen(): ReactNode {
    if (change.busy) return <Loading>Switching organization…</Loading>
    if (memberships.error) return <QueryError error={memberships.error} retry={memberships.reload} />
    if (!active && memberships.loading) return <Loading>Loading organizations…</Loading>
    if (!active) return <Empty icon="projects" title={available.length ? 'Select an organization' : 'Create your first organization'}>
      <p>{available.length ? 'Choose an organization to open its projects, members, and settings.' : 'An organization gives your team a place to manage projects and tasks.'}</p>
      {!available.length && <button className="button primary" onClick={() => setCreating(true)}><Icon name="plus" />Create organization</button>}
    </Empty>
    const props = { organization: active, csrf: session.csrf_token }
    return <section key={`${active.id}:${current}`}>
      {current === 'projects' && <Projects {...props} />}
      {current === 'members' && <Members {...props} />}
      {current === 'invitations' && <Invitations {...props} />}
      {current === 'settings' && <Settings {...props} onRename={(name) => setNames((values) => ({ ...values, [active.id]: name }))} />}
      {current === 'audit' && <Audit organization={active} accountId={session.user.id} />}
    </section>
  }

  return <div className="workspace">
    <a href="#main-content" className="skip-link">Skip to content</a>
    <aside className="sidebar">
      <Brand />
      <div className="workspace-picker">
        <label htmlFor="active-organization" className="sidebar-label">Organization</label>
        <div className="picker-row"><span className="org-avatar" aria-hidden="true">{active ? initials(active.name) : <Icon name="projects" />}</span>
          <select id="active-organization" value={available.some((item) => item.id === activeId) ? activeId ?? '' : ''}
            disabled={isBusy || !available.length} onChange={(event) => openOrganization(event.target.value)}>
            <option value="" disabled>{memberships.loading ? 'Loading…' : 'Select organization'}</option>
            {available.map((item) => <option key={item.id} value={item.id}>{names[item.id] ?? item.name}</option>)}
          </select>
        </div>
        <button className="sidebar-add" disabled={isBusy} onClick={() => setCreating(true)}><Icon name="plus" />New organization</button>
      </div>
      {active && <nav className="workspace-nav" aria-label="Workspace navigation">
        <p className="sidebar-label">Workspace</p>
        {items.map((item) => <button key={item.view} disabled={change.busy} aria-current={item.view === current ? 'page' : undefined}
          className={item.view === current ? 'nav-item active' : 'nav-item'} onClick={() => setView(item.view)}><Icon name={item.icon} />{item.title}</button>)}
      </nav>}
      <div className="sidebar-footer">
        {active && <div className="sidebar-role"><span>Your access</span><RoleBadge role={active.role} /></div>}
        <button className="nav-item sign-out" disabled={isBusy} onClick={signOut}><Icon name="logout" />{logout.busy ? 'Signing out…' : 'Sign out'}</button>
      </div>
    </aside>
    <div className="workspace-body">
      <header className="topbar"><span className="breadcrumb">Workspace{active && <> <span aria-hidden="true">/</span> <strong>{items.find((item) => item.view === current)?.title}</strong></>}</span>
        <div className="account-chip"><span className="avatar" aria-hidden="true">{initials(session.user.email)}</span><span>{session.user.email}</span></div>
      </header>
      <main id="main-content" className="main-content" tabIndex={-1}>
        <Notice>{change.error || logout.error}</Notice>
        {message && <div className="message-line"><Notice tone="success">{message}</Notice><button className="icon-button" aria-label="Dismiss message" onClick={onMessageDismiss}><Icon name="close" /></button></div>}
        {renderScreen()}
      </main>
    </div>
    {creating && <CreateOrganization csrf={session.csrf_token} onClose={() => setCreating(false)} onCreated={(organization) => {
      setCreating(false)
      memberships.reload()
      openOrganization(organization.id)
    }} />}
  </div>
}

function CreateOrganization({ csrf, onClose, onCreated }: {
  csrf: string; onClose: () => void; onCreated: (organization: Organization) => void;
}) {
  const action = useMutation()
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const name = new FormData(event.currentTarget).get('name')
    void action.run((signal) => api<Organization>('/organizations', { method: 'POST', csrf, signal, body: { name } }), onCreated)
  }
  return <Modal title="New organization" busy={action.busy} onClose={onClose}>
    <Notice>{action.error}</Notice>
    <form className="form" onSubmit={submit}>
      <label>Organization name<input name="name" required maxLength={120} /></label>
      <div className="actions modal-actions"><button className="button secondary" type="button" disabled={action.busy} onClick={onClose}>Cancel</button><button className="button primary" disabled={action.busy}>{action.busy ? 'Creating…' : 'Create organization'}</button></div>
    </form>
  </Modal>
}
