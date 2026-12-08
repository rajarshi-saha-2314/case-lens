import axios, { AxiosError, type InternalAxiosRequestConfig } from 'axios'

const TOKEN_KEY = 'caselens.token'
export const getToken = () => localStorage.getItem(TOKEN_KEY)
export const setToken = (t: string | null) => (t ? localStorage.setItem(TOKEN_KEY, t) : localStorage.removeItem(TOKEN_KEY))

export const api = axios.create({ baseURL: import.meta.env.VITE_API_BASE_URL ?? '/api', timeout: 120_000 })

api.interceptors.request.use((config) => {
  const token = getToken()
  if (token) config.headers.Authorization = `Bearer ${token}`
  return config
})

// ---- Cold-start handling -------------------------------------------------------------------
// Render's free tier sleeps the backend; the first request can fail with a gateway error (or no
// response at all) for ~30-60s while it wakes. Retry those quietly and tell the UI it is waking.
type WakeListener = (waking: boolean) => void
const listeners = new Set<WakeListener>()
export const onWakeChange = (fn: WakeListener) => {
  listeners.add(fn)
  return () => { listeners.delete(fn) }
}
const setWaking = (w: boolean) => listeners.forEach((fn) => fn(w))

const MAX_WAKE_RETRIES = 15
const WAKE_DELAY_MS = 5000

api.interceptors.response.use(
  (res) => {
    setWaking(false)
    return res
  },
  async (error: AxiosError) => {
    const cfg = error.config as (InternalAxiosRequestConfig & { _wakeRetries?: number }) | undefined
    const status = error.response?.status
    // Our own API errors carry a JSON `detail`; gateway errors from a sleeping host do not.
    const fromOurApi = typeof (error.response?.data as { detail?: unknown } | undefined)?.detail !== 'undefined'
    const looksAsleep = !error.response || ([502, 503, 504].includes(status ?? 0) && !fromOurApi)
    if (cfg && looksAsleep && (cfg._wakeRetries ?? 0) < MAX_WAKE_RETRIES) {
      cfg._wakeRetries = (cfg._wakeRetries ?? 0) + 1
      setWaking(true)
      await new Promise((r) => setTimeout(r, WAKE_DELAY_MS))
      return api.request(cfg)
    }
    setWaking(false)
    if (status === 401 && getToken() && !cfg?.url?.includes('/auth/login')) {
      setToken(null)
      window.location.assign('/login')
    }
    return Promise.reject(error)
  },
)

export function errorMessage(e: unknown): string {
  const err = e as AxiosError<{ detail?: unknown }>
  const detail = err.response?.data?.detail
  if (typeof detail === 'string') return detail
  if (Array.isArray(detail)) return detail.map((d: { msg?: string }) => d.msg).join('; ')
  return err.message ?? 'Something went wrong'
}
