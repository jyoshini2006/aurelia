import { useEffect } from 'react'
import { Navigate, Route, Routes, useLocation } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import Layout from './components/Layout'
import DataPage from './pages/DataPage'
import AskPage from './pages/AskPage'
import VerifyPage from './pages/VerifyPage'
import TrafficPage from './pages/TrafficPage'
import EvaluatePage from './pages/EvaluatePage'
import { api } from './lib/api'
import { useAppStore } from './state/store'

const TAB_PATHS: Record<string, string> = { data: '/data', ask: '/ask', verify: '/verify', traffic: '/traffic', evaluate: '/evaluate' }

export default function App() {
  const location = useLocation()
  const activeDatasetId = useAppStore((s) => s.activeDatasetId)
  const setActiveTab = useAppStore((s) => s.setActiveTab)
  const setActiveDatasetId = useAppStore((s) => s.setActiveDatasetId)

  const datasetsQuery = useQuery({ queryKey: ['datasets', 'all'], queryFn: () => api.listDatasets(1, 100) })

  useEffect(() => {
    const tab = location.pathname.split('/')[1] || 'data'
    if (TAB_PATHS[tab]) setActiveTab(tab as keyof typeof TAB_PATHS)
  }, [location.pathname, setActiveTab])

  useEffect(() => {
    if (datasetsQuery.isFetching) return
    const items = datasetsQuery.data?.items ?? []
    if (!items.length) return
    if (!activeDatasetId || !items.some((d) => d.dataset_id === activeDatasetId)) {
      const preferred = items.find((d) => d.status === 'ready' && !d.name.startsWith('Golden ')) ?? items.find((d) => d.status === 'ready') ?? items[0]
      setActiveDatasetId(preferred.dataset_id)
    }
  }, [datasetsQuery.data, activeDatasetId, setActiveDatasetId])

  return (
    <Routes>
      <Route element={<Layout />}>
        <Route path="/" element={<Navigate to="/data" replace />} />
        <Route path="/data" element={<DataPage />} />
        <Route path="/ask" element={<AskPage />} />
        <Route path="/verify" element={<VerifyPage />} />
        <Route path="/traffic" element={<TrafficPage />} />
        <Route path="/evaluate" element={<EvaluatePage />} />
        <Route path="*" element={<Navigate to="/data" replace />} />
      </Route>
    </Routes>
  )
}
