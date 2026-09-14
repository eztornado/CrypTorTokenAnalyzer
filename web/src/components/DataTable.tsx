import type { ReactNode } from 'react'

export interface Column<T> {
  key: string
  header: string
  align?: 'left' | 'right'
  render: (row: T, index: number) => ReactNode
  /** Si se pasa, la cabecera es ordenable y delega en el servidor (?sort=). */
  sortValue?: string
}

interface DataTableProps<T> {
  columns: Column<T>[]
  rows: T[]
  rowKey: (row: T) => string | number
  onRowClick?: (row: T) => void
  activeSort?: string
  activeOrder?: 'asc' | 'desc'
  onSort?: (sortValue: string) => void
  empty?: ReactNode
}

/** Tabla genérica con cabecera ordenable (delegada) y clic de fila. */
export function DataTable<T>({
  columns,
  rows,
  rowKey,
  onRowClick,
  activeSort,
  activeOrder,
  onSort,
  empty,
}: DataTableProps<T>) {
  if (rows.length === 0 && empty !== undefined) {
    return <>{empty}</>
  }
  return (
    <table className="data-table">
      <thead>
        <tr>
          {columns.map((col) => (
            <th
              key={col.key}
              className={col.align === 'right' ? 'right' : undefined}
              onClick={col.sortValue && onSort ? () => onSort(col.sortValue as string) : undefined}
            >
              {col.header}
              {col.sortValue && activeSort === col.sortValue ? (activeOrder === 'asc' ? ' ↑' : ' ↓') : ''}
            </th>
          ))}
        </tr>
      </thead>
      <tbody>
        {rows.map((row, index) => (
          <tr
            key={rowKey(row)}
            className={onRowClick ? 'rowlink' : undefined}
            onClick={onRowClick ? () => onRowClick(row) : undefined}
          >
            {columns.map((col) => (
              <td key={col.key} className={col.align === 'right' ? 'right' : undefined}>
                {col.render(row, index)}
              </td>
            ))}
          </tr>
        ))}
      </tbody>
    </table>
  )
}
