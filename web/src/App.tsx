import { Route, Routes } from 'react-router-dom'

import { Layout } from './components/Layout'
import { AlertsPage } from './pages/AlertsPage'
import { JobsPage } from './pages/JobsPage'
import { NotFoundPage } from './pages/NotFoundPage'
import { ProjectDetailPage } from './pages/ProjectDetailPage'
import { RankingPage } from './pages/RankingPage'

export function App() {
  return (
    <Routes>
      <Route element={<Layout />}>
        <Route index element={<RankingPage />} />
        <Route path="/proyecto/:slug" element={<ProjectDetailPage />} />
        <Route path="/alertas" element={<AlertsPage />} />
        <Route path="/jobs" element={<JobsPage />} />
        <Route path="*" element={<NotFoundPage />} />
      </Route>
    </Routes>
  )
}
