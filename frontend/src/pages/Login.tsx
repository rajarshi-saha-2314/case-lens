import { useState, type FormEvent } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { errorMessage } from '../api/client'
import { useAuth } from '../auth'
import { ErrorNote, WakeBanner } from '../components/ui'

export default function Login() {
  const { user, login } = useAuth()
  const navigate = useNavigate()
  const [email, setEmail] = useState('analyst@demo')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  if (user) return <Navigate to="/alerts" replace />

  const submit = async (e: FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setError(null)
    try {
      await login(email, password)
      navigate('/alerts')
    } catch (err) {
      setError(errorMessage(err))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="min-h-screen bg-slate-50">
      <WakeBanner />
      <div className="mx-auto mt-24 max-w-sm px-4">
        <h1 className="text-2xl font-bold tracking-tight">CaseLens</h1>
        <p className="mb-6 text-sm text-slate-600">AI-assisted AML investigations. The AI drafts; the analyst decides.</p>
        <form onSubmit={submit} className="space-y-4 rounded-lg bg-white p-6 shadow-sm ring-1 ring-slate-200">
          <label className="block text-sm">
            <span className="font-medium">Email</span>
            <input className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2" value={email}
              onChange={(e) => setEmail(e.target.value)} autoComplete="username" required />
          </label>
          <label className="block text-sm">
            <span className="font-medium">Password</span>
            <input type="password" className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2" value={password}
              onChange={(e) => setPassword(e.target.value)} autoComplete="current-password" required />
          </label>
          {error && <ErrorNote message={error} />}
          <button disabled={busy} className="w-full rounded-md bg-slate-900 px-3 py-2 text-sm font-semibold text-white hover:bg-slate-800 disabled:opacity-60">
            {busy ? 'Signing in…' : 'Sign in'}
          </button>
          <p className="text-xs text-slate-500">
            Demo users: <code>analyst@demo</code> (can decide) · <code>viewer@demo</code> (read-only)
          </p>
        </form>
      </div>
    </div>
  )
}
