import { useEffect, useRef, useState } from 'react'
import { api } from './api'

export function errorMessage(error: unknown): string {
  if (error instanceof TypeError) return 'Could not reach the workspace API. Try again.'
  return error instanceof Error ? error.message : 'Something went wrong. Try again.'
}

export function useQuery<T>(path: string) {
  const [revision, setRevision] = useState(0)
  const [result, setResult] = useState<{ path: string; revision: number; data?: T; error?: string }>()
  useEffect(() => {
    const controller = new AbortController()
    api<T>(path, { signal: controller.signal }).then(
      (data) => { if (!controller.signal.aborted) setResult({ path, revision, data }) },
      (error: unknown) => { if (!controller.signal.aborted) setResult({ path, revision, error: errorMessage(error) }) },
    )
    return () => controller.abort()
  }, [path, revision])
  const current = result?.path === path && result.revision === revision ? result : undefined
  return { data: current?.data, error: current?.error, loading: !current, reload: () => setRevision((value) => value + 1) }
}

export function useMutation() {
  const pending = useRef<AbortController | null>(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => () => pending.current?.abort(), [])

  async function run<T>(operation: (signal: AbortSignal) => Promise<T>, onSuccess: (result: T) => void) {
    if (pending.current) return
    const controller = new AbortController()
    pending.current = controller
    setBusy(true)
    setError('')
    try {
      const result = await operation(controller.signal)
      if (!controller.signal.aborted) onSuccess(result)
    } catch (exception) {
      if (!controller.signal.aborted) setError(errorMessage(exception))
    } finally {
      pending.current = null
      if (!controller.signal.aborted) setBusy(false)
    }
  }

  return { busy, error, run }
}
