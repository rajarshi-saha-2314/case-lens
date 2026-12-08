import { NavLink, Outlet } from 'react-router-dom'
import { useAuth } from '../auth'
import { WakeBanner } from './ui'

const link = ({ isActive }: { isActive: boolean }) =>
  `rounded px-3 py-1.5 text-sm font-medium ${isActive ? 'bg-slate-900 text-white' : 'text-slate-600 hover:bg-slate-100'}`

export default function Layout() {
  const { user, logout } = useAuth()
  return (
    <div className="min-h-screen bg-slate-50 text-slate-900">
      <WakeBanner />
      <header className="border-b border-slate-200 bg-white">
        <div className="mx-auto flex max-w-7xl items-center gap-6 px-4 py-3">
          <div className="flex items-baseline gap-2">
            <span className="text-lg font-bold tracking-tight">CaseLens</span>
            <span className="hidden text-xs text-slate-500 sm:inline">AI drafts · humans decide</span>
          </div>
          <nav className="flex gap-1">
            <NavLink to="/alerts" className={link}>Alert queue</NavLink>
            <NavLink to="/audit" className={link}>Audit log</NavLink>
            <NavLink to="/metrics" className={link}>Metrics</NavLink>
          </nav>
          <div className="ml-auto flex items-center gap-3 text-sm">
            {user && (
              <span className="text-slate-600">
                {user.full_name}{' '}
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs font-medium uppercase text-slate-700">{user.role}</span>
              </span>
            )}
            <button onClick={logout} className="rounded px-2 py-1 text-slate-600 hover:bg-slate-100">Sign out</button>
          </div>
        </div>
      </header>
      <main className="mx-auto max-w-7xl px-4 py-6">
        <Outlet />
      </main>
    </div>
  )
}
