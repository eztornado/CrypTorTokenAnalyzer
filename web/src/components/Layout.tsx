import { NavLink, Outlet } from 'react-router-dom'

import { useMeta } from '../api/hooks'
import { SearchBox } from './SearchBox'

/** Casco de la aplicación: barra superior con marca, navegación y búsqueda. */
export function Layout() {
  const { data: meta } = useMeta()

  return (
    <div className="app-shell">
      <header className="topbar">
        <span className="brand">
          <span className="dot">●</span> CTA — Crypto Intelligence
        </span>
        <nav className="topnav">
          <NavLink to="/" end>
            Ranking
          </NavLink>
          <NavLink to="/alertas">Alertas</NavLink>
          <NavLink to="/jobs">Jobs</NavLink>
        </nav>
        <SearchBox />
        <span style={{ color: 'var(--ink-3)', fontSize: 12, whiteSpace: 'nowrap' }}>
          {meta ? `v${meta.version} · ${meta.totals.projects} proyectos` : ''}
        </span>
      </header>
      <main className="page">
        <Outlet />
      </main>
    </div>
  )
}
