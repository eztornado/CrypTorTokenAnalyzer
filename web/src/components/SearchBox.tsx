import { useEffect, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'

import { useSearch } from '../api/hooks'
import { scoreCell } from '../lib/format'

const DEBOUNCE_MS = 250

/** Búsqueda global con debounce; navega a la ficha del proyecto elegido. */
export function SearchBox() {
  const [query, setQuery] = useState('')
  const [debounced, setDebounced] = useState('')
  const [open, setOpen] = useState(false)
  const boxRef = useRef<HTMLDivElement>(null)
  const navigate = useNavigate()

  useEffect(() => {
    const timer = setTimeout(() => setDebounced(query.trim()), DEBOUNCE_MS)
    return () => clearTimeout(timer)
  }, [query])

  useEffect(() => {
    const onClickOutside = (event: MouseEvent) => {
      if (boxRef.current && !boxRef.current.contains(event.target as Node)) setOpen(false)
    }
    document.addEventListener('mousedown', onClickOutside)
    return () => document.removeEventListener('mousedown', onClickOutside)
  }, [])

  const { data: results, isFetching } = useSearch(debounced)

  return (
    <div className="searchbox" ref={boxRef}>
      <input
        type="search"
        placeholder="Buscar símbolo, contrato o proyecto…"
        value={query}
        onChange={(e) => {
          setQuery(e.target.value)
          setOpen(true)
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={(e) => {
          if (e.key === 'Escape') setOpen(false)
          if (e.key === 'Enter' && results && results.length > 0) {
            navigate(`/proyecto/${results[0].project_slug}`)
            setOpen(false)
          }
        }}
        aria-label="Buscar proyectos"
      />
      {open && debounced !== '' && (
        <div className="search-results">
          {results === undefined && isFetching && <a>buscando…</a>}
          {results !== undefined && results.length === 0 && <a className="muted">sin resultados</a>}
          {results?.map((r) => (
            <a
              key={`${r.type}-${r.project_slug}-${r.token_id ?? ''}`}
              href={`/proyecto/${r.project_slug}`}
              onClick={(e) => {
                e.preventDefault()
                navigate(`/proyecto/${r.project_slug}`)
                setOpen(false)
              }}
            >
              {r.symbol ? (
                <>
                  <strong>{r.symbol}</strong> <span className="muted">· {r.chain} · {scoreCell(r.risk_adjusted)}</span>
                </>
              ) : (
                <span>{r.project_name}</span>
              )}
            </a>
          ))}
        </div>
      )}
    </div>
  )
}
