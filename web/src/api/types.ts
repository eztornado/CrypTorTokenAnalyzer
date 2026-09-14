/** Espejos TypeScript de los schemas pydantic (src/cta/web/schemas.py). */

export type Estado = 'DISCOVERED' | 'WATCHLIST' | 'ANALYZED' | 'HIGH_CONVICTION' | 'REJECTED' | 'BLOCKED'
export type Nivel = 'info' | 'good' | 'warn' | 'critical'
export type JobStatus = 'ok' | 'partial' | 'error'

export interface SubScores {
  fundamental: number | null
  market: number | null
  onchain: number | null
  narrative: number | null
  tokenomics: number | null
  security: number | null
  developers: number | null
}

export interface Score {
  token_id: number
  computed_at: string
  version: string
  alpha: number | null
  risk_adjusted: number | null
  confidence: number | null
  vetoed: boolean
  subscores: SubScores
  weights_effective: Record<string, number> | null
  features: Record<string, unknown> | null
}

export interface ScorePoint {
  t: string
  alpha: number | null
  risk_adjusted: number | null
}

export interface SeriesPoint {
  t: string
  price_usd: number | null
  liquidity_usd: number | null
  volume_24h_usd: number | null
  market_cap_usd: number | null
}

export interface History {
  scores: ScorePoint[]
  price: SeriesPoint[]
}

export interface MarketTile {
  mcap_usd: number | null
  liquidity_usd: number | null
  volume_24h_usd: number | null
  price_usd: number | null
  price_change_24h_pct: number | null
}

export interface ProjectRow {
  id: number
  slug: string
  name: string
  status: Estado
  categories: string[] | null
  website: string | null
  github_url: string | null
  twitter: string | null
  first_source: string | null
  first_seen_at: string
  updated_at: string
  token_id: number
  symbol: string
  chain: string
  score: Score | null
  market: MarketTile | null
  history: History | null
}

export interface Totals {
  projects: number
  tokens: number
  market_snapshots: number
  score_records: number
  alerts: number
}

export interface Meta {
  version: string
  database: string
  counts: Record<string, number>
  totals: Totals
  chains: string[]
  last_score_at: string | null
  last_job_at: string | null
}

export interface TokenWithScore {
  id: number
  symbol: string
  name: string | null
  chain: string
  address: string
  image_url: string | null
  coingecko_id: string | null
  cg_match_confidence: string | null
  score: Score | null
}

export interface Counters {
  news: number
  alerts: number
  market_snapshots: number
  fundamental_snapshots: number
  github_snapshots: number
}

export interface ProjectDetail {
  id: number
  slug: string
  name: string
  status: Estado
  categories: string[] | null
  website: string | null
  github_url: string | null
  twitter: string | null
  first_source: string | null
  first_seen_at: string
  updated_at: string
  description: string | null
  defillama_slug: string | null
  defillama_confidence: string | null
  coingecko_id: string | null
  tokens: TokenWithScore[]
  market: MarketTile | null
  counters: Counters
}

export interface SecurityFinding {
  code: string | null
  severity: string | null
  message: string | null
}

export interface SecurityAssessment {
  assessed_at: string
  source: string
  score: number
  veto: boolean
  findings: SecurityFinding[]
}

export interface NewsItem {
  published_at: string | null
  source: string | null
  title: string
  url: string
  sentiment: number | null
  language: string | null
}

export interface AlertItem {
  created_at: string
  level: Nivel
  kind: string
  message: string
  data: Record<string, unknown> | null
  project_id: number | null
  project_slug: string | null
  symbol: string | null
}

export interface JobRun {
  job_name: string
  started_at: string
  finished_at: string | null
  duration_s: number | null
  status: JobStatus
  stats: Record<string, unknown> | null
  error: string | null
}

export interface Jobs {
  runs: JobRun[]
  names: string[]
  last: Record<string, JobRun>
}

export interface Outcome {
  resolved_at: string
  token_return_pct: number | null
  benchmark_return_pct: number | null
  outperformed: boolean | null
}

export interface Prediction {
  predicted_at: string
  feature_cutoff_at: string
  horizon_days: number
  model: string
  model_version: string
  p_outperform: number | null
  expected_return: number | null
  outcome: Outcome | null
}

export interface TokenDetail {
  id: number
  symbol: string
  name: string | null
  chain: string
  address: string
  image_url: string | null
  coingecko_id: string | null
  cg_match_confidence: string | null
  project_id: number
  project_slug: string
  project_name: string
  project_status: Estado
  score: Score | null
  market: MarketTile | null
  security: SecurityAssessment | null
  prediction: Prediction | null
}

export interface SearchResult {
  type: 'project' | 'token'
  project_slug: string
  project_name: string
  token_id: number | null
  symbol: string | null
  chain: string | null
  risk_adjusted: number | null
}

export interface SnapshotSeries {
  fundamental: { t: string; tvl_usd: number | null; mcap_usd: number | null; fees_24h_usd: number | null; tvl_change_7d_pct: number | null }[]
  github: { t: string; stars: number | null; commits_30d: number | null; contributors: number | null }[]
}

export interface Page<T> {
  items: T[]
  total: number
  limit: number
  offset: number
}
