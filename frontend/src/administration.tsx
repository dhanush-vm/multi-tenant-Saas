import { useState, type FormEvent } from 'react'
import { api, organizationPath, type AuditEvent, type Invitation, type Member, type Organization, type OrganizationSettings, type Page, type SentInvitation } from './api'
import { useMutation, useQuery } from './hooks'
import { Empty, Icon, Loading, Modal, Notice, Pager, QueryError, RoleBadge, formatDate, initials } from './ui'

type AdminProps = { organization: Organization; csrf: string }

export function Members({ organization, csrf }: AdminProps) {
  const path = `${organizationPath(organization.id)}/members`
  const query = useQuery<Member[]>(path)
  const action = useMutation()
  const [removing, setRemoving] = useState<Member>()
  const owner = organization.role === 'owner'

  function changeRole(member: Member, role: string) {
    void action.run((signal) => api<Member>(`${path}/${encodeURIComponent(member.user_id)}`, {
      method: 'PATCH', body: { role }, csrf, signal,
    }), () => query.reload())
  }

  return <>
    <header className="page-heading"><div><h1>Members</h1><p>See who has access to {organization.name}.</p></div></header>
    <Notice>{!removing && action.error}</Notice>
    {query.loading && <Loading>Loading members…</Loading>}
    {query.error && <QueryError error={query.error} retry={query.reload} />}
    {query.data && <div className="panel table-wrap"><table>
      <thead><tr><th scope="col">Member</th><th scope="col">Role</th><th scope="col">Joined</th>{owner && <th scope="col">Actions</th>}</tr></thead>
      <tbody>{query.data.map((member) => <tr key={member.user_id}>
        <th scope="row"><div className="person"><span className="avatar small" aria-hidden="true">{initials(member.email)}</span>{member.email}</div></th>
        <td>{owner && member.role !== 'owner' ? <select aria-label={`Role for ${member.email}`} className="role-select" value={member.role}
          disabled={action.busy} onChange={(event) => changeRole(member, event.target.value)}><option value="member">Member</option><option value="admin">Admin</option></select> : <RoleBadge role={member.role} />}</td>
        <td>{formatDate(member.created_at)}</td>{owner && <td>{member.role !== 'owner' && <button className="text-button danger-text" disabled={action.busy} onClick={() => setRemoving(member)} aria-label={`Remove ${member.email}`}>Remove</button>}</td>}
      </tr>)}</tbody>
    </table></div>}
    {removing && <Modal title="Remove member" busy={action.busy} onClose={() => setRemoving(undefined)}>
      <p>Remove <strong>{removing.email}</strong> from {organization.name}? Their active sessions will lose access to this organization.</p>
      <Notice>{action.error}</Notice>
      <div className="actions modal-actions"><button className="button secondary" disabled={action.busy} onClick={() => setRemoving(undefined)}>Cancel</button><button className="button danger" disabled={action.busy} onClick={() => void action.run(
        (signal) => api(`${path}/${encodeURIComponent(removing.user_id)}`, { method: 'DELETE', csrf, signal }),
        () => { setRemoving(undefined); query.reload() },
      )}>{action.busy ? 'Removing…' : 'Remove member'}</button></div>
    </Modal>}
  </>
}

export function Settings({ organization, csrf, onRename }: AdminProps & { onRename: (name: string) => void }) {
  const path = `${organizationPath(organization.id)}/settings`
  const query = useQuery<OrganizationSettings>(path)
  const action = useMutation()
  const [saved, setSaved] = useState(false)

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const name = new FormData(event.currentTarget).get('name')
    setSaved(false)
    void action.run((signal) => api<OrganizationSettings>(path, { method: 'PATCH', csrf, signal, body: { name } }), (settings) => {
      onRename(settings.name)
      setSaved(true)
      query.reload()
    })
  }

  return <>
    <header className="page-heading"><div><h1>Settings</h1><p>Manage this organization’s details.</p></div></header>
    {query.loading && <Loading>Loading settings…</Loading>}
    {query.error && <QueryError error={query.error} retry={query.reload} />}
    {query.data && <section className="panel settings-panel">
      <h2>Organization details</h2>
      <Notice>{action.error}</Notice><Notice tone="success">{saved && 'Organization name saved.'}</Notice>
      {organization.role === 'owner' ? <form className="form" onSubmit={submit}>
        <label>Organization name<input name="name" key={query.data.name} required maxLength={120} defaultValue={query.data.name} onChange={() => setSaved(false)} /></label>
        <div><button className="button primary" disabled={action.busy}>{action.busy ? 'Saving…' : 'Save changes'}</button></div>
      </form> : <dl><dt>Organization name</dt><dd>{query.data.name}</dd></dl>}
    </section>}
  </>
}

export function Invitations({ organization, csrf }: AdminProps) {
  const path = `${organizationPath(organization.id)}/invitations`
  const query = useQuery<Invitation[]>(path)
  const action = useMutation()
  const [inviting, setInviting] = useState(false)
  const [canceling, setCanceling] = useState<Invitation>()
  const [delivery, setDelivery] = useState<SentInvitation>()

  return <>
    <header className="page-heading"><div><h1>Invitations</h1><p>Invite people to join {organization.name} as members.</p></div>
      <button className="button primary" onClick={() => setInviting(true)}><Icon name="plus" />Invite member</button>
    </header>
    {delivery && <Notice tone={delivery.email_sent ? 'success' : 'error'}>{delivery.email_sent ? `Invitation sent to ${delivery.email}.` : `Invitation created for ${delivery.email}. Email delivery could not be confirmed. You can cancel it and try again.`}</Notice>}
    {query.loading && <Loading>Loading invitations…</Loading>}
    {query.error && <QueryError error={query.error} retry={query.reload} />}
    {query.data && (query.data.length ? <div className="panel table-wrap"><table>
      <thead><tr><th scope="col">Email</th><th scope="col">Sent</th><th scope="col">Expires</th><th scope="col">Actions</th></tr></thead>
      <tbody>{query.data.map((invite) => <tr key={invite.id}><th scope="row">{invite.email}</th><td>{formatDate(invite.created_at)}</td><td>{formatDate(invite.expires_at)}</td><td><button className="text-button danger-text" onClick={() => setCanceling(invite)} aria-label={`Cancel invitation to ${invite.email}`}>Cancel invite</button></td></tr>)}</tbody>
    </table></div> : <Empty icon="mail" title="No pending invitations" />)}
    {inviting && <InviteForm csrf={csrf} path={path} onClose={() => setInviting(false)} onSent={(invite) => {
      setDelivery(invite)
      setInviting(false)
      query.reload()
    }} />}
    {canceling && <Modal title="Cancel invitation" busy={action.busy} onClose={() => setCanceling(undefined)}>
      <p>Cancel the invitation to <strong>{canceling.email}</strong>?</p>
      <Notice>{action.error}</Notice>
      <div className="actions modal-actions"><button className="button secondary" disabled={action.busy} onClick={() => setCanceling(undefined)}>Keep invitation</button><button className="button danger" disabled={action.busy} onClick={() => void action.run(
        (signal) => api(`${path}/${encodeURIComponent(canceling.id)}`, { method: 'DELETE', csrf, signal }),
        () => { setCanceling(undefined); setDelivery(undefined); query.reload() },
      )}>{action.busy ? 'Canceling…' : 'Cancel invitation'}</button></div>
    </Modal>}
  </>
}

function InviteForm({ csrf, path, onClose, onSent }: { csrf: string; path: string; onClose: () => void; onSent: (invite: SentInvitation) => void }) {
  const action = useMutation()
  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const email = new FormData(event.currentTarget).get('email')
    void action.run((signal) => api<SentInvitation>(path, { method: 'POST', csrf, signal, body: { email } }), onSent)
  }
  return <Modal title="Invite member" busy={action.busy} onClose={onClose}>
    <Notice>{action.error}</Notice>
    <form className="form" onSubmit={submit}>
      <label>Email address<input name="email" type="email" required /></label>
      <div className="actions modal-actions"><button type="button" className="button secondary" disabled={action.busy} onClick={onClose}>Cancel</button><button className="button primary" disabled={action.busy}>{action.busy ? 'Sending…' : 'Send invitation'}</button></div>
    </form>
  </Modal>
}

function readable(value: string) {
  const words = value.replace(/[._]/g, ' ')
  return words.charAt(0).toUpperCase() + words.slice(1)
}

export function Audit({ organization, accountId }: { organization: Organization; accountId: string }) {
  const [offset, setOffset] = useState(0)
  const limit = 25
  const path = `${organizationPath(organization.id)}/audit-events?limit=${limit}&offset=${offset}`
  const query = useQuery<Page<AuditEvent>>(path)
  return <>
    <header className="page-heading"><div><h1>Audit trail</h1><p>Review access events for {organization.name}.</p></div><button className="button secondary" disabled={query.loading} onClick={query.reload}>Refresh</button></header>
    {query.loading && <Loading>Loading audit events…</Loading>}
    {query.error && <QueryError error={query.error} retry={query.reload} />}
    {query.data && <>
      {query.data.items.length ? <div className="panel table-wrap"><table>
        <thead><tr><th scope="col">Action</th><th scope="col">Outcome</th><th scope="col">Reason</th><th scope="col">Actor</th><th scope="col">Time</th></tr></thead>
        <tbody>{query.data.items.map((entry) => <tr key={entry.id}>
          <th scope="row">{readable(entry.action)}</th><td><span className={`badge outcome-${entry.outcome}`}>{readable(entry.outcome)}</span></td><td>{readable(entry.reason_code)}</td>
          <td title={entry.actor_user_id || undefined}>{entry.actor_user_id === accountId ? 'You' : entry.actor_user_id?.slice(0, 8) || 'System'}</td><td>{formatDate(entry.created_at)}</td>
        </tr>)}</tbody>
      </table></div> : <Empty icon="audit" title={offset ? 'No events on this page' : 'No audit events yet'} />}
      <Pager offset={offset} total={query.data.total} limit={limit} setOffset={setOffset} />
    </>}
  </>
}
