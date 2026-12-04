import { StrictMode, useEffect, useState } from 'react'
import { createRoot } from 'react-dom/client'
import { ApiError, api, type Session } from './api'
import { errorMessage } from './hooks'
import { AcceptInvitation, IdentityLayout, SignIn } from './identity'
import { Loading, QueryError } from './ui'
import { Workspace } from './workspace'
import './style.css'

function invitationFromLocation() {
  if (window.location.pathname !== '/accept-invitation') return null
  return new URLSearchParams(window.location.hash.slice(1)).get('token') || null
}

function App() {
  const [session, setSession] = useState<Session | null>()
  const [error, setError] = useState('')
  const [expired, setExpired] = useState(false)
  const [revision, setRevision] = useState(0)
  const [invitation, setInvitation] = useState(invitationFromLocation)
  const [message, setMessage] = useState('')

  useEffect(() => {
    const controller = new AbortController()
    api<Session>('/auth/session', { signal: controller.signal, anonymous: true }).then(
      (value) => { if (!controller.signal.aborted) setSession(value) },
      (exception: unknown) => {
        if (controller.signal.aborted) return
        if (exception instanceof ApiError && exception.status === 401) setSession(null)
        else setError(errorMessage(exception))
      },
    )
    return () => controller.abort()
  }, [revision])

  useEffect(() => {
    function endSession() {
      setSession(null)
      setMessage('')
      setExpired(true)
    }
    window.addEventListener('workspace:session-expired', endSession)
    return () => window.removeEventListener('workspace:session-expired', endSession)
  }, [])

  function dismissInvitation() {
    window.history.replaceState(null, '', '/')
    setInvitation(null)
  }

  function signOut() {
    setSession(null)
    setMessage('')
    setExpired(false)
  }

  if (session === undefined) return <IdentityLayout>{error ? <QueryError error={error} retry={() => {
    setError('')
    setRevision((value) => value + 1)
  }} /> : <Loading>Opening workspace…</Loading>}</IdentityLayout>

  if (!session) return <SignIn invitation={!!invitation} expired={expired} onSignIn={(value) => {
    setExpired(false)
    setSession(value)
  }} />

  if (invitation) return <AcceptInvitation session={session} token={invitation} onSignOut={signOut} onDismiss={dismissInvitation}
    onAccept={(organization) => {
      dismissInvitation()
      setMessage(`You joined ${organization.name}. Select it to open the workspace.`)
    }} />

  return <Workspace key={session.user.id} session={session} onSession={setSession} onSignOut={signOut} message={message}
    onMessageDismiss={() => setMessage('')} />
}

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>)
