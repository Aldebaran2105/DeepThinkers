# Contratos API para frontend

## Proyección crediticia publicada

Fuente principal: [JSON de SageMaker Processing](https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/resumen.json), contrastado con el [CSV de la misma publicación](https://main.d3h9c297ghvmyw.amplifyapp.com/demo/sagemaker/demanda-por-sede.csv). Los dos archivos respondieron HTTP 200. La publicación verificada contiene `cohort_size=68248`, `expected_count=13524`, `as_of="2025-09-30T00:00:00Z"`, `prediction_month="2025-10"`, `model_version="ebm-rff-mediana-acotada-v1"` y `assignment="simulated"`. Los datos son una proyección histórica de demostración, no una proyección vigente ni visitas físicas. No hay inferencia en línea.

El dashboard conserva sus campos operativos y agrega `credit_opportunity`; el grafo conserva el aforo y agrega `data.credit_prediction`. Los campos nuevos son compatibles con clientes anteriores. Un valor nulo indica que no hay una predicción validada para esa agencia, nunca un cero inferido. Las fracciones de desembolso y participación se expresan de 0 a 1.

| Método y ruta (relativa a `/api/v1`) | Contrato |
| --- | --- |
| `GET /predictions/demand` | Instantánea agregada, `snapshot_id`, metadatos, estado de sincronización y `branches`; `branch_id` es el UUID interno validado. |
| `GET /predictions/demand/{branch_id}` | Mismo contrato, filtrado por UUID interno; `404` si hay una instantánea pero no existe mapeo para esa sede. |
| `GET /predictions/status` | Estado `available`, `stale` o `unavailable`, último intento y éxito, próxima actualización, verificación y razón si aplica. |
| `POST /predictions/refresh` | Sólo `ADMIN`; solicita actualización y devuelve el estado más la acción `refresh`. El POST histórico `/predictions/demand` sigue aparte. |
| `GET /dashboard/summary` | `credit_opportunity_total` y `credit_opportunity` con la cartera, tasa, sede, modelo, periodo y sincronización. |
| `GET /analytics/opportunity` | Proyección agregada y distribución con tasa, participación, ranking, capacidad y brecha en visitas bajo supuestos; `null` si faltan datos operativos. |
| `GET /graph` | `nodes[].data.credit_prediction`, ocupación Kalman, tickets, asesores, utilización, brecha y estado operativo por separado. |
| `POST /optimization/resources/commercial` | `{}` usa supuestos por defecto; devuelve simulación de colas y optimización, exclusiones e información de Neo4j. No ejecuta traslados. |

Smoke autenticado en la EC2 (05 dic 2026): resumen `credit_opportunity_total: 13524`; status `status: "available"`, `verification: "json_csv"`; tasa `0.19815965303012542`; diez predicciones con UUID y diez nodos enriquecidos de catorce. Optimización `status: "simulated"`, `support_graph.source: "neo4j"`, `edge_count: 2`, `executed: false`; seis sedes tenían insumos operativos, cuatro no. La asignación de crédito es simulada; YOLO y Wavetec continúan en modo MOCK y la optimización no representa ahorros observados.

Configuración: `SAGEMAKER_RESULTS_URL`, `SAGEMAKER_CSV_URL`, `SAGEMAKER_CACHE_TTL_SECONDS=60`. Producción activa la ingesta, y los GET no consultan Amplify. Si una actualización falla, se conserva la última instantánea validada y se marca `stale`; sin instantánea se informa `unavailable`.

Base pública temporal hackathon: `https://54.91.251.46/api/v1`; Swagger `https://54.91.251.46/docs`; OpenAPI `https://54.91.251.46/openapi.json`; health `https://54.91.251.46/health/ready`. Certificado público para IP con vencimiento corto y renovación Certbot automática; ver [deployment-private.md](deployment-private.md). No requiere túnel para consumo externo. Alternativa privada por SSM: `http://localhost:18080/api/v1`; base local: `http://localhost:8080/api/v1`. Errores FastAPI conservan `detail`. UUIDs son strings. Timestamps ISO-8601 con zona. El simulador marca `source_mode: MOCK`, `synthetic: true`; no es YOLO ni Wavetec real.

## Auth

- `POST /auth/login` JSON `{ "email":"admin@blb-demo.com", "password":"<provisionada por canal seguro>" }` → `{ "access_token":"...", "token_type":"bearer", "expires_in":900 }`; establece cookie `oportunia_refresh` HttpOnly. El cliente adjunta access JWT como `Authorization: Bearer ...`.
- `POST /auth/refresh` → mismo cuerpo de token y rota la cookie. La configuración pública wildcard no habilita credenciales cross-origin ni refresh por cookie; para usar cookies se requiere desplegar una lista de origins frontend exactos y autorizados. Usar el access JWT bearer para la demo actual.
- `POST /auth/logout` (cookie + Origin permitido) → 204, revoca refresh actual.
- `GET /auth/me` → `{id,email,full_name,role}`.
- `POST /auth/change-password` `{ "current_password":"...", "new_password":"mínimo 12 caracteres" }` → 204; revoca refresh activos.
- `GET /users` ADMIN/MANAGER → lista de usuarios.
- `POST /users` solo ADMIN: `{email, full_name, password, role}`; roles ADMIN, MANAGER, ANALYST; password min 12.

## Operación

| Método | Ruta | Auth | Respuesta/contrato |
|---|---|---|---|
| GET | `/branches` | JWT | Lista `{id,code,name,address,region_id,capacity,opportunity_score,source}` |
| GET | `/branches/{id}` | JWT | Agencia o 404 |
| GET | `/branches/{id}/status` | JWT | Estado y medidas crudas físicas, Wavetec, personal; nullable si ausente |
| GET | `/branches/{id}/operations` | JWT | Últimas lecturas agregadas YOLO (`people_count`), Wavetec (`waiting_tickets`, `average_wait_seconds`) y Kalman (`estimated_people`, `warmup`, `health`), cada una con `observed_at` y `synthetic`. Sin lectura se devuelve `null`. Sólo la sede configurada con `BLB_PILOT_BRANCH_CODE` tiene `pilot: {"assets": []}`; el resto devuelve `pilot: null`. No entrega imágenes ni coordenadas de detección. |
| GET | `/branches/{id}/telemetry?limit=100` | JWT | Eventos descendentes, límite 1–500, timestamp, payload, calidad, simulated |
| GET | `/graph` | JWT | `{nodes,edges}` React Flow; edges `CAN_SUPPORT` describen posibilidad, no traslado ejecutado. Aristas `recommendation` separan propuestas sintéticas, incluyen costo/impacto, estado y aprobación humana requerida. Fallback SQL cuando Neo4j no está disponible. |
| GET | `/dashboard/summary` | JWT | Campos legacy y agregados: `physical_occupancy_people`, `pending_tickets`, `average_wait_seconds`, `available_advisors`, `sensor_health`, `active_recommendations`; cada métrica identifica procedencia. Oportunidad de crédito real no disponible. |
| POST | `/telemetry/yolo` | `X-Sensor-Key` | `{event_id?,branch_id,camera_id,timestamp,interval_seconds?,people_count,entries?,exits?,sensor_quality,processing_latency_ms?,frames_processed?,frames_discarded?,source_mode,model_version?}`; 202. `event_id` enables idempotency; same ID/different payload → 409; timestamps >5m future → 422; old events are stored but do not overwrite current status. Replay modes are simulated provenance. |
| POST | `/telemetry/wavetec` | `X-Sensor-Key` | `{branch_id,timestamp,waiting_tickets,active_services,virtual_tickets,completed_tickets,average_wait_seconds,average_service_seconds,active_desks}`; 202 |
| GET | `/occupancy/{branch_id}` | JWT | Estimación Kalman persistida, incertidumbre, warmup y estado de sensor. Estado latente `x=[q,a,b]`: q personas con ticket esperando, a personas con ticket en servicio, b acompañantes; `N=q+a+b`. YOLO MOCK observa N; Wavetec MOCK mide q y a. Tickets virtuales fuera de la agencia no se suman a personas. |
| POST | `/predictions/demand` | JWT | `{branch_id,horizon_minutes}`; 501 hasta integrar endpoint del equipo SageMaker |
| POST | `/simulations/queue` | JWT | `{arrival_rate_per_hour,service_rate_per_hour_per_advisor,active_advisors,pending_customers,horizon_minutes,seed?,service_type?,companions?,virtual_tickets?}`; simulated Erlang C + SimPy result; not a measured forecast |
| POST | `/optimization/resources` | JWT | `{scenario:{...}}`; OR-Tools simulated staffing recommendation, never executes changes; includes assumptions and human approval flag |
| GET | `/recommendations` | JWT | Lista de recomendaciones `proposed`; las redistribuciones simuladas requieren aprobación humana y no mueven personal. |
| GET | `/analytics/savings` | JWT | Ahorro realizado permanece `available:false`; el dashboard puede mostrar diferencia de proxy de costos simulados, nunca como ahorro/revenue/profit real. |
| GET | `/analytics/occupancy?branch_id=<uuid>&from=<ISO>&to=<ISO>&granularity={raw,minute,hour,day}` | JWT | Serie Kalman persistida (máx. 5000), cada punto incluye estado, incertidumbre, warmup y health. Respuesta etiqueta `MOCK_KALMAN`/`synthetic`. |
| GET | `/analytics/queues?branch_id=<uuid>&from=<ISO>&to=<ISO>&limit=500` | JWT | Historial Wavetec-like guardado; payload separa conteos de tickets y personas, métricas de espera/servicio y personal. No es integración vendor. |
| GET | `/analytics/opportunity` | JWT | unavailable hasta disponer de cálculo validado; no sumar scores por defecto |
| GET | `/analytics/privacy` | JWT | Telemetría agregada en 24 h; bytes de serialización JSON (no wire), latencia, frames y salud. Valores MOCK no representan actividad real. |
| GET | `/analytics/model-performance` | JWT | unavailable hasta configurar artefacto de evaluación desplegado |
| GET | `/demo/status`, `/demo/assets` | JWT + `DEMO_MODE` | Registrado; activos aprobados vacíos, sin snapshots |
| GET | `/audit?limit=100` | ADMIN | eventos auditados, límite 1–500 |

### Muestra verificada en BLB (smoke 2026-12-05)

El despliegue respondió `health/ready` con `{ "status":"ok", "postgres":"ok", "neo4j":"ok" }`; login de demo aceptado. La llamada autenticada a `/dashboard/summary` observó 10 sucursales simuladas, `physical_occupancy_people: 165`, `kalman_estimated_occupancy_people: 169.73`, `pending_tickets: 171` y `average_wait_seconds: 89.91`. Sus métricas identificaron `MOCK_KALMAN` o `MOCK_WAVETEC`; son una captura variable del simulador, no valores esperados ni datos reales.

El smoke también recibió series de ocupación y colas no vacías, grafo simulado con 10 nodos/5 aristas, y confirmó avance del timestamp entre lecturas. `/analytics/opportunity`, `/analytics/savings` y `/analytics/model-performance` permanecieron no disponibles como corresponde sin modelos/evidencia real. No se imprimen credenciales ni tokens.

## Errores y procedencia

401 credenciales/token inválidos; 403 rol/origen no permitido; 404 entidad ausente o demo deshabilitado; 409 email duplicado; 422 payload/timestamp inválido; 501 módulo aún no implementado; 503 dependencia no configurada. Contratos analíticos no disponibles incluyen `value:null`, no cero, con estado, unidad, tiempo, procedencia y supuestos. Telemetría no implica estimación fusionada. `people_count` y `waiting_tickets` no son la misma magnitud. Nunca tratar ahorro simulado como realizado. Véanse [analytics-contracts.md](analytics-contracts.md) y [demo-contracts.md](demo-contracts.md).

## CloudFront

Configurar behavior `/api/*` al origen HTTPS del backend, métodos necesarios (GET/HEAD/OPTIONS/POST), reenviar `Authorization`, `Origin`, `Content-Type` y cookies de auth; cache policy disabled para APIs autenticadas; origin request policy debe reenviar cookies requeridas. No quitar `Set-Cookie`. No se definió aún un dominio/origen real; coordinarlo entre equipos antes de provisionar.
