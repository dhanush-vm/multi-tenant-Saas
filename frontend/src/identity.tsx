import { useState, type FormEvent, type ReactNode } from 'react'
import { api, type Organization, type Session } from './api'
import { useMutation } from './hooks'
import { Brand, Notice } from './ui'

export function IdentityLayout({ children }: { children: ReactNode }) {
  return <main className="identity">
    <section className="identity-brand">
      <Brand />
      <div className="identity-statement"><h1>Your organization’s workspace</h1><p>Manage projects, tasks, and team access.</p></div>
      <div className="identity-graphic" aria-hidden="true"><i /><i /><i /></div>
    </section>
    <section className="identity-content"><div className="identity-form">{children}</div></section>
  </main>
}

export function SignIn({ invitation, expired, onSignIn }: {
  invitation: boolean; expired: boolean; onSignIn: (session: Session) => void;
}) {
  const [register, setRegister] = useState(false)
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [created, setCreated] = useState(false)
  const action = useMutation()

  function submit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault()
    const body = { email, password }
    if (register) {
      void action.run((signal) => api('/auth/register', { method: 'POST', body, signal, anonymous: true }), () => {
        setRegister(false)
        setPassword('')
        setCreated(true)
      })
    } else {
      void action.run((signal) => api<Session>('/auth/login', { method: 'POST', body, signal, anonymous: true }), onSignIn)
    }
  }

  return <IdentityLayout>
    <h2>{register ? 'Create your account' : 'Sign in'}</h2>
    <p className="muted">{invitation ? 'Use the email address that received your invitation.' : register ? 'Set up your account to create or join an organization.' : 'Open your organization’s workspace.'}</p>
    <Notice tone="success">{created && 'Account created. Sign in to continue.'}</Notice>
    <Notice>{action.error || (expired && 'Your session ended. Sign in again to continue.')}</Notice>
    <form className="form" onSubmit={submit}>
      <label>Email address<input type="email" autoComplete="username" required value={email} onChange={(event) => setEmail(event.target.value)} /></label>
      <label>Password<input type="password" autoComplete={register ? 'new-password' : 'current-password'} required minLength={register ? 12 : 1} maxLength={128} value={password} onChange={(event) => setPassword(event.target.value)} />{register && <small>Use at least 12 characters.</small>}</label>
      <button className="button primary" disabled={action.busy}>{action.busy ? 'Please wait…' : register ? 'Create account' : 'Sign in'}</button>
    </form>
    <div className="identity-footer"><span>{register ? 'Already have an account?' : 'New to Cloud Workspace?'}</span><button className="text-button" disabled={action.busy} onClick={() => {
      setRegister(!register)
      setPassword('')
      setCreated(false)
    }}>{register ? 'Sign in' : 'Create an account'}</button></div>
  </IdentityLayout>
}

export function AcceptInvitation({ session, token, onAccept, onDismiss, onSignOut }: {
  session: Session; token: string; onAccept: (organization: Organization) => void; onDismiss: () => void; onSignOut: () => void;
}) {
  const action = useMutation()
  const logout = useMutation()
  const busy = action.busy || logout.busy
  return <IdentityLayout>
    <h2>Join an organization</h2>
    <p className="muted">You’re signed in as <strong>{session.user.email}</strong>. Accept the invitation with the account it was sent to.</p>
    <Notice>{action.error || logout.error}</Notice>
    <div className="form">
      <button className="button primary" disabled={busy} onClick={() => void action.run(
        (signal) => api<Organization>('/invitations/accept', { method: 'POST', csrf: session.csrf_token, signal, body: { token } }), onAccept,
      )}>{action.busy ? 'Accepting…' : 'Accept invitation'}</button>
      <button className="button secondary" disabled={busy} onClick={() => void logout.run(
        (signal) => api('/auth/logout', { method: 'POST', csrf: session.csrf_token, signal }), onSignOut,
      )}>Use a different account</button>
      <button className="text-button" disabled={busy} onClick={onDismiss}>Back to workspace</button>
    </div>
  </IdentityLayout>
}
