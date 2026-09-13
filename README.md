# CryptorTokenAnalyzer

**Crypto Intelligence Terminal** — sistema *daemon* en Python que descubre proyectos crypto nuevos, los evalúa con datos verificables (mercado, fundamentales DeFi, desarrollo, noticias), aplica un análisis de seguridad multi-capa con *hard vetoes*, genera un scoring explicable y prepara el terreno para previsiones probabilísticas evaluables sin *look-ahead bias*.

> No es un bot de trading. v0.1 descubre, investiga y alerta. No ejecuta inversiones.

## Arquitectura

```
 DexScreener   CoinGecko   DefiLlama   GoPlus   GitHub   GDELT   CryptoPanic
      │            │           │         │        │        │         │
      └────────────┴─────┬─────┴─────────┴────────┴────────┴─────────┘
                         ▼
                  COLLECTORS  (rate-limit · retry · raw storage auditado)
                         ▼
        PostgreSQL / SQLite  (snapshots inmutables, append-only)
                         ▼
       ENTITY RESOLVER  (token ↔ proyecto ↔ DefiLlama ↔ CoinGecko)
                         ▼
       FEATURE ENGINE  (crecimiento y aceleración a 7d/30d, point-in-time)
                         ▼
   ┌─────────────┬──────────────┬─────────────┐
   ▼             ▼              ▼             ▼
 FUNDAMENTAL   MARKET        SECURITY      NARRATIVE   … → ALPHA SCORE
                                            (pesos por disponibilidad)
                         ▼
        RISK-ADJUSTED SCORE  (seguridad × liquidez × confianza)
                         ▼
     HARD VETOES  →  lifecycle: DISCOVERED → WATCHLIST → HIGH_CONVICTION / BLOCKED
                         ▼
      FORECASTING  (labels a 30d · walk-forward · sin contaminación temporal)
                         ▼
        TERMINAL CLI  (`cta scan` · `cta top` · `cta inspect` · daemon)
```

## Instalación

```bash
cd CryptorTokenAnalyzer
python3 -m venv .venv
.venv/bin/pip install -e ".[dev]"
cp .env.example .env          # opcional: claves API y ajustes
.venv/bin/cta init-db
.venv/bin/cta health          # verifica conectividad con cada fuente
.venv/bin/cta scan            # primer pipeline completo
.venv/bin/cta top
```

Sin ninguna clave API el sistema funciona en free tiers (CoinGecko anónimo queda a ~10 req/min; con clave demo sube a 30).

### Modo demonio

```bash
.venv/bin/cta daemon
```

Ejecuta todos los jobs en su intervalo (descubrimiento 5 min, mercado 15 min, seguridad 6 h, scoring 30 min…), con historial de ejecuciones en `job_runs` y parada limpia con Ctrl+C.

### Comandos

| Comando | Qué hace |
|---|---|
| `cta init-db` | Crea el esquema |
| `cta health` | Comprueba cada fuente de datos |
| `cta scan` | Pipeline completo una vez (descubrimiento → scoring) |
| `cta run-job NAME` | Ejecuta un job concreto (`cta jobs --list`) |
| `cta daemon` | Demonio del scheduler |
| `cta top [--limit N] [--status HIGH_CONVICTION]` | Ranking por score ajustado |
| `cta inspect SYMBOL` | Ficha completa del proyecto |
| `cta security SYMBOL` | Informe de seguridad (findings + vetoes) |
| `cta news SYMBOL` | Noticias almacenadas del proyecto |
| `cta alerts [--level critical]` | Alertas recientes |
| `cta forecast SYMBOL` | Probabilidad experimental a 30d |
| `cta backtest` | Estado del dataset etiquetado + walk-forward |
| `cta jobs` | Historial de ejecuciones |

## Despliegue en producción (Docker · Coolify)

El repositorio trae todo lo necesario para correr dockerizado:

| Pieza | Qué aporta |
|---|---|
| `Dockerfile` | Multi-stage (python:3.12-slim), usuario no-root, extra `postgres` incluido, `HEALTHCHECK` sobre el endpoint de salud y entrypoint que aplica el esquema antes de arrancar. |
| `docker/entrypoint.sh` | Reintenta `cta init-db` hasta que Postgres responde (idempotente) y luego `exec` al proceso. |
| `docker-compose.yml` | Stack de producción: `app` (daemon) + `postgres:16`, healthchecks, volúmenes nombrados y **sin puertos publicados al host** (el proxy de Coolify es quien expone). |
| `GET /health`, `GET /ready` | Liveness y readiness (comprueba la base de datos) en `CTA_HEALTH_PORT` — lo consumen los healthchecks de Docker y Coolify. |

### Desplegar en Coolify

1. **New Resource → Docker Compose**, apuntando al repositorio (usa el `docker-compose.yml` de la raíz; Coolify construye la imagen de `app` y despliega `postgres` en su red).
2. En **Environment Variables** define al menos `POSTGRES_PASSWORD` (el default `change_me_now` es solo para que compile el compose) y, opcionalmente, `CTA_COINGECKO_API_KEY`, `CTA_GITHUB_TOKEN`, `CTA_CRYPTOPANIC_API_KEY`, `CTA_CHAINS`, `CTA_INTERVAL_*`, `CTA_LOG_LEVEL`. Variables nuevas se aplican redeployando; no hace falta reconstruir nada más.
3. Deploy. El daemon arranca, aplica el esquema y ejecuta los jobs en su intervalo. Coolify marca el contenedor sano cuando `GET /ready` responde 200 (base de datos accesible).
4. Opcional: publica el puerto 8000 de `app` como dominio en Coolify para tener una página de estado (`/health`, `/ready`) — el daemon no sirve interfaz web.

Operación desde Coolify (terminal del contenedor `app`):

```bash
cta top --limit 10
cta inspect SOLANA
cta jobs          # historial de ejecuciones
```

### Docker Compose sin Coolify

```bash
export POSTGRES_PASSWORD=$(openssl rand -hex 16)
docker compose up -d --build
docker compose logs -f app
docker compose exec app cta top
```

Para ejecutar un job puntual en lugar del daemon, sobreescribe el comando del servicio:

```bash
docker compose run --rm app cta scan
```

La calibración de scoring viaja dentro de la imagen (`/app/config/scoring.yaml`); para ajustarla sin reconstruir, monta el volumen `./config:/app/config:ro` que está comentado en el compose.

## Modelo de datos (principios)

- **Snapshots inmutables**: `market_snapshots`, `fundamental_snapshots`, `github_snapshots` son append-only. El crecimiento y la aceleración se calculan desde el histórico, nunca se sobreescriben.
- **Raw API auditado**: cada respuesta se guarda (`raw_api_responses`) con hash, salvo payloads enormes.
- **Point-in-time**: cada `ScoreRecord` guarda las features usadas; cada `Prediction` guarda su `feature_cutoff_at`. Los scores históricos son reconstruibles y el entrenamiento no puede mirar el futuro.
- **Provenance**: proveedor, timestamp y confianza de identidad en cada entidad.

## Scoring

Siete sub-scores (fundamental, market, on-chain, tokenomics, narrative, developers, security), cada uno con componentes ponderados. Los componentes sin datos **se excluyen y re-normalizan**, y la cobertura se registra:

- **Alpha Score**: media ponderada por disponibilidad (pesos en `config/scoring.yaml`).
- **Data Confidence**: cobertura de fuentes (mercado 30%, seguridad 25%, fundamentales 15%, desarrollo 15%, narrativa 15%) con penalización si no hay scan de seguridad.
- **Risk-adjusted**: `alpha × factor_seguridad × factor_liquidez × factor_confianza`.
- **Hard vetoes** (honeypot, no poder vender, selfdestruct): score 0 y estado `BLOCKED`. La narrativa no resucita un contrato peligroso.

Calibración: los umbrales son puntos de partida. Cuando haya ~50+ predicciones resueltas, `cta backtest` evalúa el baseline walk-forward y se reajustan pesos contra outcomes reales.

## Forecasting

Primera versión deliberadamente modesta: probabilidad de retorno positivo a 30 días.

- Heurística logística sobre el score, **etiquetada como tal** en la salida.
- `forecasting/labels.py` construye el dataset point-in-time solo con scores madurados (>30d) y precios posteriores a la decisión.
- `train_logistic` se niega a entrenar con menos de 50 filas y usa splits temporales walk-forward (nunca random-split sobre series temporales).

## Desviaciones respecto a la especificación v1 (y por qué)

| Spec v1 | v0.1 implementado | Motivo |
|---|---|---|
| PostgreSQL + Timescale | SQLite por defecto, PostgreSQL por `CTA_DATABASE_URL` (asyncpg) | Arrancar sin infraestructura; el cambio es una URL |
| Redis + Arq | Daemon asyncio con jobs secuenciales e idempotentes | Sin dependencias extra; el registro de jobs es idéntico, migrar a Arq es cambiar el transporte |
| Alembic | `create_all` en v0.1 | El esquema se estabiliza primero; Alembic llega en v0.2 |
| Slither/static analysis | Esqueleto preparado (assessments multi-fuente) | Requiere toolchain Foundry/Slither; v0.2 |
| Bitquery (smart money) | Fuera de v0.1 | Requiere clave; la capa on-chain queda como proxy DEX |
| CoinMarketCal (catalysts) | Fuera de v0.1 | Clave requerida |

## Roadmap

- **v0.2**: Alembic, static analysis (Slither) para contratos verificados, holder concentration vía Etherscan v2, Bitquery para holders/smart money, alertas a Telegram.
- **v0.3**: backtesting con benchmark BTC en labels, LightGBM cuando haya historia, régimen de mercado, engine de anomalías ampliado.
- **v1.0**: terminal Textual interactivo, informes LLM al final del pipeline (nunca antes), evaluación prospectiva continua.

## Advertencia

Los scores y probabilidades son herramientas de investigación con calibración inicial sin validar. **No son consejo financiero.** El sistema está diseñado para que puedas *comprobar estadísticamente* si sus señales funcionaron — no para fiarte de ellas por defecto.
