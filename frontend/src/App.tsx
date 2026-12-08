import type { ReactNode } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router-dom'
import { AuthProvider, useAuth } from './auth'
import Layout from './components/Layout'
import { Spinner } from './components/ui'
import AlertQueue from './pages/AlertQueue'
import AuditLog from './pages/AuditLog'
import CaseView from './pages/CaseView'
import Login from './pages/Login'
import Metrics from './pages/Metrics'

function RequireAuth({ children }: { children: ReactNode }) {
  const { user, loading } = useAuth()
  if (loading) return <div className="p-8"><Spinner label="Connecting…" /></div>
  return user ? children : <Navigate to="/login" replace />
}

export default function App() {
  return (
    <AuthProvider>
      <BrowserRouter>
        <Routes>
          <Route path="/login" element={<Login />} />
          <Route element={<RequireAuth><Layout /></RequireAuth>}>
            <Route path="/alerts" element={<AlertQueue />} />
            <Route path="/cases/:id" element={<CaseView />} />
            <Route path="/audit" element={<AuditLog />} />
            <Route path="/metrics" element={<Metrics />} />
          </Route>
          <Route path="*" element={<Navigate to="/alerts" replace />} />
        </Routes>
      </BrowserRouter>
    </AuthProvider>
  )
}
