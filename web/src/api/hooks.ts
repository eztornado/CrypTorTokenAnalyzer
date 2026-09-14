/** Hooks de TanStack Query: uno por endpoint, con auto-refresco. */

import { useQuery } from '@tanstack/react-query'

import { getJson, type QueryParams } from './client'
import type {
  AlertItem,
  History,
  JobRun,
  Jobs,
  Meta,
  NewsItem,
  Page,
  Prediction,
  ProjectDetail,
  ProjectRow,
  Score,
  SearchResult,
  SeriesPoint,
  SecurityAssessment,
  SnapshotSeries,
  TokenDetail,
} from './types'

const REFRESH_FAST = 30_000 // ranking/meta: el terminal "se siente vivo"
const REFRESH_SLOW = 60_000 // jobs

export function useMeta() {
  return useQuery({
    queryKey: ['meta'],
    queryFn: () => getJson<Meta>('/meta'),
    refetchInterval: REFRESH_FAST,
  })
}

export interface RankingFilters extends QueryParams {
  status?: string
  chain?: string
  q?: string
  sort?: string
  order?: 'asc' | 'desc'
  include_history?: boolean
  limit?: number
  offset?: number
}

export function useRanking(filters: RankingFilters) {
  return useQuery({
    queryKey: ['ranking', filters],
    queryFn: () => getJson<Page<ProjectRow>>('/ranking', filters),
    refetchInterval: REFRESH_FAST,
    placeholderData: (prev) => prev,
  })
}

export function useProject(slug: string | undefined) {
  return useQuery({
    queryKey: ['project', slug],
    queryFn: () => getJson<ProjectDetail>(`/projects/${slug}`),
    enabled: !!slug,
  })
}

export function useProjectNews(slug: string | undefined) {
  return useQuery({
    queryKey: ['project-news', slug],
    queryFn: () => getJson<NewsItem[]>(`/projects/${slug}/news`),
    enabled: !!slug,
  })
}

export function useProjectAlerts(slug: string | undefined) {
  return useQuery({
    queryKey: ['project-alerts', slug],
    queryFn: () => getJson<AlertItem[]>(`/projects/${slug}/alerts`),
    enabled: !!slug,
  })
}

export function useProjectSnapshots(slug: string | undefined) {
  return useQuery({
    queryKey: ['project-snapshots', slug],
    queryFn: () => getJson<SnapshotSeries>(`/projects/${slug}/snapshots`),
    enabled: !!slug,
  })
}

export function useTokenDetail(tokenId: number | undefined) {
  return useQuery({
    queryKey: ['token', tokenId],
    queryFn: () => getJson<TokenDetail>(`/tokens/${tokenId}`),
    enabled: tokenId !== undefined,
  })
}

export function useTokenScores(tokenId: number | undefined) {
  return useQuery({
    queryKey: ['token-scores', tokenId],
    queryFn: () => getJson<Score[]>(`/tokens/${tokenId}/scores`),
    enabled: tokenId !== undefined,
  })
}

export function useTokenMarket(tokenId: number | undefined) {
  return useQuery({
    queryKey: ['token-market', tokenId],
    queryFn: () => getJson<SeriesPoint[]>(`/tokens/${tokenId}/market`),
    enabled: tokenId !== undefined,
  })
}

export function useTokenSecurity(tokenId: number | undefined) {
  return useQuery({
    queryKey: ['token-security', tokenId],
    queryFn: () => getJson<SecurityAssessment[]>(`/tokens/${tokenId}/security`),
    enabled: tokenId !== undefined,
  })
}

export function useTokenPredictions(tokenId: number | undefined) {
  return useQuery({
    queryKey: ['token-predictions', tokenId],
    queryFn: () => getJson<Prediction[]>(`/tokens/${tokenId}/predictions`),
    enabled: tokenId !== undefined,
  })
}

export function useSearch(q: string) {
  return useQuery({
    queryKey: ['search', q],
    queryFn: () => getJson<SearchResult[]>('/search', { q }),
    enabled: q.trim().length >= 1,
    placeholderData: (prev) => prev,
  })
}

export interface AlertFilters extends QueryParams {
  level?: string
  kind?: string
  project_id?: number
  limit?: number
  offset?: number
}

export function useAlerts(filters: AlertFilters = {}) {
  return useQuery({
    queryKey: ['alerts', filters],
    queryFn: () => getJson<Page<AlertItem>>('/alerts', filters),
    refetchInterval: REFRESH_FAST,
    placeholderData: (prev) => prev,
  })
}

export function useJobs(name?: string) {
  return useQuery({
    queryKey: ['jobs', name],
    queryFn: () => getJson<Jobs>('/jobs', { name }),
    refetchInterval: REFRESH_SLOW,
  })
}

/** Serie de risk_adjusted lista para la sparkline (del ranking ya paginado). */
export function sparklinePoints(history: History | null): { t: string; v: number }[] {
  if (!history) return []
  return history.scores
    .filter((p) => p.risk_adjusted !== null)
    .map((p) => ({ t: p.t, v: p.risk_adjusted as number }))
}

export type { JobRun }
