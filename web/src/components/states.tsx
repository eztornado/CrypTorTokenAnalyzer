import type { ReactNode } from 'react'

export function EmptyState({ children }: { children: ReactNode }) {
  return <div className="state">{children}</div>
}

export function ErrorState({ children }: { children: ReactNode }) {
  return <div className="state error">⚠ {children}</div>
}

export function LoadingSkeleton({ rows = 5 }: { rows?: number }) {
  return (
    <div aria-hidden>
      {Array.from({ length: rows }, (_, i) => (
        <div className="skeleton-row" key={i} />
      ))}
    </div>
  )
}
