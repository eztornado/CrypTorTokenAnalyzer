import { Link } from 'react-router-dom'

export function NotFoundPage() {
  return (
    <div className="state" style={{ marginTop: 40 }}>
      <h2 style={{ margin: '0 0 8px' }}>404 — página no encontrada</h2>
      <Link to="/">← volver al ranking</Link>
    </div>
  )
}
