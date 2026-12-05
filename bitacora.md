# Bitácora DeepThinkers

## Presentación predictiva y operativa BLB · 2026-12-05
Solicitud autorizada: separar ambos horizontes en el dashboard, añadir gradiente continuo al grafo y exponer procedencia agregada en la API sin cambiar los motores. Validar y publicar en `main`; el usuario se ocupa de Amplify. Inicio en `37dc736`. No hay imágenes anotadas aprobadas ni sede piloto confirmada; no publicar capturas ni simular detecciones.
Resultado: presentaciones azul/esmeralda, gradiente continuo, y lecturas agregadas con procedencia y fecha. API redesplegada en la EC2 existente (SSM `9c57d93d-afa7-4985-bde1-6ceddc362852`), sin migración ni cambios en el simulador; smoke HTTPS autenticado consultó las 14 sedes, con lecturas de las tres fuentes en 10 y piloto sin habilitar. 67 pruebas backend, 9 del gradiente y build frontend aprobados. No se ejecutó un despliegue manual de Amplify.

## Dashboard BLB sin datos ficticios en el frontend · 2026-12-05
Ampliación solicitada: delegar el semáforo de sedes y las alertas accionables del grafo, utilizando únicamente señales actuales y de escenario de la API. Base `651b3e4` en `main`.
Semáforo entregado: verde balanceado según estado disponible, rojo atención actual, ámbar brecha histórica proyectada y gris sin datos operativos. La lista indica causa y acción y enlaza al detalle. Build y 13 casos de señales validados; sin cambios de backend.
Solicitud autorizada: ampliar operaciones del frontend exclusivamente contra la API desplegada, retirar el catálogo y cálculos demo locales, validar y publicar en `main`. Inicio en `c55021b`; se conserva `api-MVP/NUL` fuera de Git.
Resultado: tablero por sede con barras de aforo/atención y series por periodo, buscador, ranking SageMaker, estado de sincronización, recomendaciones y simulación comercial desde API. Se retiró `demo.ts`; la procedencia simulada del backend sigue etiquetada. Build y smoke de navegador con respuestas controladas pasaron (navegación, sobreaforo, series y simulación); ocho rutas verificadas en OpenAPI público y preflight comercial 200. No fue necesario cambiar el backend.

## Integración final SageMaker Processing y EC2 BLB · 2026-12-05
- Ingesta delegada: integrador HTTPX, servicio/rutas de resultados, Alembic 0003, configuración y tests. Confirmados JSON/CSV oficiales y totales; la correspondencia de sedes se resolverá exclusivamente con el catálogo verificado, sin semillas supuestas. No se tocará el runtime ni se desplegará desde esta tarea.
- Ingesta local terminada: validación JSON/CSV, reintentos, TTL y último snapshot válido, deduplicación y lecturas sin HTTP. `0003_sagemaker_results` pasó upgrade/downgrade en PostgreSQL 17 efímero; ingesta real verificada (68.248/13.524, octubre 2025, asignación simulada, 10 sedes). Nueve tests propios y Ruff pasan. El DB efímero se detuvo y eliminó. No hubo despliegue ni push desde esta tarea.
Solicitud autorizada: integrar los agregados públicos de Amplify con `api-MVP/`, verificar catálogo antes de asignar, probar y desplegar en la EC2 existente sin tocar volúmenes ni secretos. `main` alineado en `ae144ea` al iniciar; ambos archivos públicos respondieron 200. La proyección es de octubre de 2025 y la asignación por sede es simulada.

- Release AWS SSM `6c3ae85d-86a3-46b6-8abe-03e5c9c22cd9`: completado. Se respaldó PostgreSQL, se fijó la imagen anterior, se aplicó Alembic `0003_sagemaker_results`, se reconstruyó y recreó sólo la API, y se recargó Nginx. Quedó un solo simulador, con sus volúmenes intactos. El primer intento falló antes de migrar por permisos de Docker `PermissionError` en `config.py`; la segunda ejecución corrigió permisos y pasó.
- PostgreSQL y Neo4j coincidían en seis sedes oficiales; se añadieron sólo Ate, Comas, Los Olivos y San Miguel como identidades simuladas del catálogo frontend, sin reasignar ni eliminar las cuatro agencias históricas distintas. Se comprobaron diez mapeos persistentes, catorce nodos, diez nodos con pronóstico y una instantánea deduplicada. Los cuatro nodos nuevos no recibieron telemetría o conexiones fabricadas.
- Smoke real HTTPS/CORS: login, refresh administrativo, status, diez consultas por UUID, dashboard, analytics, grafo y optimización correctos. Cartera 68.248, oportunidad 13.524, tasa 19,816%; SimPy/OR-Tools corrieron con seis sedes operativamente elegibles y dos arcos Neo4j; no hubo traslados ejecutados. Readiness externo 200 y predicción sin token 401.
- Pruebas locales: 61 aprobadas (incluidas las 45 anteriores), Ruff y build Vite correctos. `infra/dashboard` consume campos opcionales nuevos; no se hizo push de esta integración ni se modificó el hosting Amplify. Contratos y ejemplos observados en `api-MVP/docs/api-contracts.md`.

## Integración frontend BLB en `main` · 2026-12-05
Se publicó `ae144ea` en `main`, solo con los cuatro archivos de dashboard. Login JWT en memoria, sedes, estados, grafo y resumen; build y navegación en navegador con API simulada correctos, y rechazo real de credenciales inválidas comprobado. Preflights de login y consultas válidos para Amplify. Se incorporó `30906ed` sin editar su workflow; la primera ejecución de ese workflow falló al asumir el rol de AWS. Las notas locales, el backend y los archivos sin seguimiento no se publicaron.
Solicitud explícita del usuario: traer actualizaciones de `origin/main`, conectar el frontend existente a `https://54.91.251.46/api/v1` con base URL hardcodeada para la demo, validar integración y autoriza push a `main` al quedar alineado. También solicita usuario API de prueba. Se preservan los cambios locales ya existentes (`.gitignore`, esta bitácora, `api-MVP/`, scripts YOLO); no incluir secretos ni datos individuales. Git inicial `b51f070`, `main` limpio salvo modificaciones/no rastreados existentes; fetch detectó `origin/main` en `f7a91eb` (+8 commits), con `infra/dashboard` Vite y `AGENTS.md`; revisar por completo instrucciones/nuevos cambios y actualizar fast-forward sin sobrescribir trabajo local. No editar deployment de Amplify ni crear frontend nuevo.

## Exposición pública temporal BLB para hackathon · 2026-12-05
Implementada por autorización explícita sin crear EC2: IPv4 existente `54.91.251.46`; Security Group `sg-02d4f18b8eae8326e` ingress TCP 80/443 `0.0.0.0/0` (IDs `sgr-02334b35557b77422`, `sgr-03c035103830ad104`). TLS público Let’s Encrypt IP-SAN emitido para `54.91.251.46`, perfil shortlived; vence 2026-12-12 (~160 h). Certbot 5.10.0 instalado en EC2 y systemd timer habilitado; deploy hook reload Nginx. Primer dry-run falló porque el override de Compose montaba `/var/www/certbot` desde una ruta distinta; se corrigió `compose.prod.yaml` a `./infra/acme:/var/www/certbot`, preflight 200 y segundo `certbot renew --dry-run --run-deploy-hooks --no-random-sleep-on-renew` terminó exitoso. El deploy-hook emitió notice de reload (exit 0).
- Nginx production atiende HTTPS y redirige HTTP; FastAPI, Swagger y OpenAPI públicos. CORS `*`, `allow_credentials=false`; cookie refresh/logout rechazan wildcard; login/token bearer permanece disponible. No se inventa origin: si el frontend requiere cookies, pedir origin exacto y sustituir allowlist antes de habilitar credenciales.
- Verificación externa desde estación: TLS/health 200, docs/OpenAPI 200, HTTP→HTTPS 301, auth protegida sin token 401, preflight arbitrario `Access-Control-Allow-Origin: *` y sin `Access-Control-Allow-Credentials`. Smoke vía endpoint público HTTPS creó credencial aleatoria efímera dentro de proceso, confirmó login 200, dashboard 200, grafo 10 nodos/5 edges, queue simulation 200 y optimization 200; token/password no se imprimieron y usuario/refresh/audit temporales se borraron.
- Compose producción muestra API, Nginx, Postgres, Neo4j y exactamente un simulador; solo Nginx publica 80/443. Docker network `blb_private` reporta internal=true. Ninguna regla SSH ni DB pública. Cambios locales sin commit/push; `.gitignore`/bitácora y materiales previos preservados. Ruff, compileall, Compose dev/prod y diff-check pasan; suite Docker reportó 45 passed.
- Riesgos operativos: certificado IP requiere renovación cada ~6 días y estabilidad de IPv4; certbot timer, deploy hook y dry-run están verificados. `0.0.0.0/0` exposición temporal; cerrar reglas al terminar hackathon. Si se detiene/reinicia EC2 y cambia IPv4, actualizar certificado/config/docs o asignar EIP. Dominio/origin frontend no provisto. El plugin de SSM local sigue siendo necesario solo para administración, no consumo.
- Se detectó que una salida de diagnóstico Compose había incluido valores de entorno sensibles; se rotaron en EC2 PostgreSQL, Neo4j, `SECRET_KEY` (invalida JWT emitidos antes) y `SENSOR_API_KEY`, sin imprimir valores. Servicios recreados; health HTTPS volvió a 200 y smoke público autenticado post-rotación pasó. No se rotó el secreto admin porque no fue expuesto.

## Solicitud de habilitación pública temporal BLB · 2026-12-05
El usuario autorizó explícitamente exponer la EC2 BLB existente a Internet para hackathon: puertos TCP 80/443 públicos, Nginx → FastAPI, Swagger/OpenAPI, DBs solo Docker-private, CORS wildcard sin credenciales, mantener auth, HTTPS válido y pruebas externas. No crear EC2, no SSH, no leer secretos, no publicar/push. Git revisado: cambios locales preexistentes conservados; EC2 ya tiene IPv4 `54.91.251.46`, SG sin ingress; origen frontend exacto no proporcionado. Intentar certificado LE de IP (corto, renovación obligatoria); solo flujo Bearer sin cookies cross-origin hasta conocer origins frontend explícitos, sin abrir CORS credentialed wildcard. Alcance de edición previsto: `api-MVP/app/main.py`, auth/config/CORS si necesario, Compose/Nginx, instrucciones operativas, y esta bitácora. Smoke externo de acceso público solicitado. Registrar resultados/limitaciones y retirar aperturas/artefactos temporales únicamente si fallan, salvo riesgo grave.

## Cierre de despliegue privado BLB Phase 2.1 · 2026-12-05
Continuación de la integración local ya registrada arriba; se conservaron cambios previos y no se modificó frontend ni experimentos. Despliegue privado final vía SSM a EC2 `i-02896ac4c8741831d` (`us-east-1`), sin SSH, sin ingreso del Security Group, sin dominio/origin público. El artefacto temporal se transfirió por bucket S3 privado cifrado y el bucket/policy temporal fueron eliminados tras staging.
- `deploy.sh` completó con estado SSM `Success`; suite Docker **45 passed**. Smoke autenticado: health PostgreSQL/Neo4j OK, login admin demo, 10 agencias simuladas, dashboard, grafo 10 nodos/5 aristas, series occupancy y Wavetec, analytics, simulación, optimización, telemetría y avance del historial; resultados completos en la invocación SSM `8f9aeb63-4b8a-41d1-8f09-1606abed2156`. Oportunidad crediticia, ahorro realizado y model-performance permanecen unavailable. Datos del dashboard del smoke (10 agencias MOCK; ocupación física 165, estimación Kalman 169,73 personas, 171 tickets) son una muestra sintética y no baseline.
- Remediaciones incorporadas y desplegadas: query latest por sucursal y procedencia mixta en analytics; objetivo OR-Tools limita beneficio a demanda/capacidad servida; correo demo válido `admin@blb-demo.com`; cookie segura aislada de fixture de tests; montaje Nginx de `proxy-params.conf`; espera del smoke a series pobladas. Revisión operativa: ruta/retención de backup local corregidas, cloud-init usa Jammy y paths BLB, redeploy lee `SENSOR_API_KEY` de `.env` existente.
- Verificación posterior: cinco contenedores en ejecución y un único `blb-simulator`; API/PostgreSQL/Neo4j healthy, Nginx activo con `nginx -t` exitoso. Recursos observados con `docker stats`: API 145 MiB, simulador 85 MiB, Neo4j 823 MiB, PostgreSQL 42 MiB, Nginx 3 MiB. SG sin ingress (0 reglas); instancia sigue running. Acceso de navegador/frontend remoto bloqueado deliberadamente hasta recibir origin/dominio aprobados y configurar CORS/TLS; acceso disponible solo vía túnel SSM documentado. Session Manager plugin local aún requerido.
- Validación local final antes del despliegue: Ruff, compileall, shell syntax, Compose dev/prod y `git diff --check` pasan. No commit, push ni publicación. Fotos/pesos YOLO no descargados; endpoint SageMaker inexistente; no reportar inferencia ni ahorro reales. Backup aún local a EBS cifrado, sin off-instance ni restauración comprobada.

## Revisión Phase 2.1 · perfiles de llegada, recomendaciones y horario · 2026-12-05
Continuación en simulador y superficies graph solicitadas: perfiles estables por sucursal/configurables por env/CLI, escenario con sucursales idle/congested, inicialización histórica para warm-up y recomendaciones basadas exclusivamente en `BranchStatus.staff_present` actual; grafo muestra aristas MOCK propuestas sin alterar soporte/plantilla. Agregado horario de negocio configurable por CLI/env con zona UTC explícita por defecto; sin llegadas fuera de hora, cola preexistente puede terminar. Sin despliegue, Compose, docs o AWS.
- Supuesto de planificación de valor configurable por argumento de servicio o `SIM_VALUE_PER_SERVED_UNIT`, demo PEN 2.50 por unidad atendida incremental; explícitamente sintético, no ahorro/ganancia observados. OR-Tools usa el mismo escenario, capacidad, plantilla y costos para baseline/optimización; resultado proposed requiere aprobación humana. Servicio expone perfil por sucursal vía JSON `SIM_BRANCH_ARRIVAL_PROFILES`; default determinista por orden de código: índices pares idle (0.18), impares congested (0.98), orientado a las aristas del seed demo. CLI admite `--arrival-profile`; histórico inicial default 30. Horario CLI/env default 09:00–17:00 UTC, zona IANA opcional; fuera de horario probabilidad de llegada cero, con tickets existentes progresando.
- Estado laboral de cada recomendación usa `BranchStatus.staff_present` corriente; límites min_staff, capacidad y arcos siguen aplicados, sin ejecutar movimientos. Graph proyecta movimientos MOCK propuestos como edges con recursos, costos, impacto y aprobación humana; no muta soporte/plantilla.
- Ruff, compileall y tests manuales no dependientes de OR-Tools pasan. Dos pruebas nuevas de optimización no pudieron ejecutarse manualmente por OR-Tools ausente; pytest está bloqueado al importar `neo4j` en conftest (Python 3.12), y Python 3.14 no tiene pytest/numpy. Sin validación E2E ni recursos externos.

## Revisión Phase 2.1 · modelo de medición Kalman q/a/b · 2026-12-05
Alcance de este seguimiento: `api-MVP/app/modules/simulation/{engine.py,service.py}`, `app/modules/occupancy/kalman.py` si hace falta y tests de simulación. Corregir medición física interpretable x=[q,a,b], cámara N=q+a+b, Wavetec q/a solo en sitio, excluir virtuales offsite, errores Wavetec independientes configurables, R adaptativa por calidad y missing channels parciales. Documentar limitación en código/docstring, no editar documentación general. Sin AWS, secretos, infraestructura ni commit.

## Revisión Phase 2.1 · integración Wavetec/analítica · 2026-12-05
Continuación acotada por solicitud del usuario: ownership solo de `api-MVP/app/modules/simulation/{engine.py,service.py}`, `app/modules/analytics/router.py`, `app/modules/graph/router.py`, tests de simulación. Integrar eventos MOCK Wavetec derivados del mismo estado latente; series de colas y filtros de tendencia; coherencia de escenarios/mediciones, health de sensor con warmup seis, no clipping por capacidad, recomendaciones sin duplicados y retención acotada. No tocar deploy/docs/AWS/frontend/credenciales/experimentos, sin commit ni recursos reales.
- Cierre técnico: cada tick persiste YOLO y Wavetec sintéticos del mismo snapshot; filas de cola llevan contadores/deltas de tickets, virtuales separados, staff, wait/service, utilización/productividad. El surge ahora cambia la tasa latente de llegadas, no suma observaciones desconectadas de la verdad; ocupación Kalman ya no se recorta por capacidad. Estados del sensor OFFLINE/WARMING_UP/HEALTHY/DEGRADED respetan seis mediciones válidas. Analytics soporta branch_id/from/to/granularity y consulta Wavetec persistido; graph recurre al grafo SQL de soporte si Neo4j no está configurado y marca occupancy MOCK. Recomendación propuesta se actualiza en vez de duplicarse; retención de datos simulados de 24h, pruning periódico.
- Ruff, compileall, `git diff --check` y ejecución manual de los seis tests de simulación pasan. `pytest` sigue bloqueado: Python 3.14 sin pytest; Python 3.12 falla al cargar `neo4j` desde conftest. Sin E2E DB, AWS, descargas, despliegue ni commit.

## OportunIA Phase 2.1 · simulador operativo continuo · 2026-12-05
Alcance delegado: solo `api-MVP/`; paquete/CLI de simulación continua y su integración mínima con persistencia, analítica, ocupación/recomendaciones. No tocar frontend, experimentos, credenciales, AWS/deploy ni README/contratos. MOCK explícito, datos etiquetados como sintéticos; SageMaker no disponible no se sustituye por una oportunidad real inventada. Proceso único con lock, persistencia cada intervalo configurable, seed y escenarios reproducibles. Añadir pruebas; no publicar ni commit.
- Implementado en `api-MVP/app/modules/simulation/` y `scripts/run_operational_simulation.py`: eventos YOLO MOCK + estimaciones Kalman persistidas por sucursal, ciclo ticket wait/serve/complete/abandon con compañeros y personal, observación física q+a+b con ruido, calidad/oclusión/latencia/desconexión, predict-only si no hay medida, warm-up existente de 6 medidas válidas, escenarios steady/surge/sensor_outage y ticks sintéticos históricos opcionales. PostgreSQL advisory lock impide segunda instancia. Analítica occupancy entrega la serie almacenada con proveniencia sintética. Recomendación OR-Tools ejecutada con `BranchSupport` existente, únicamente cuando hay aristas, marcada sintética y requiere aprobación humana. Ninguna migración: se reutilizan tablas existentes. Opportunity/SageMaker continúan unavailable.
- Verificación: Ruff y compileall de archivos propios pasan; smoke directo del motor pasa; `git diff --check` limpio (solo warnings CRLF previos). Pytest bloqueado: Python 3.14 no tiene pytest; Python 3.12 falla al importar `neo4j` desde `tests/conftest.py`. No se ejecutó servicio contra Postgres ni se lanzaron recursos externos. Limitación: CLI exige Postgres para lock; no se validó E2E por servicios no disponibles.

## OportunIA Phase 2.1 · 2026-12-05
Inicio tras releer instrucciones/bitácora y `git status`; se conservan todos los cambios no publicados. Usuario autorizó explícitamente crear EC2/desplegar con AWS CLI. Validación AWS ejecutada: AWS CLI 2.36.14; STS responde cuenta 811776156524, IAM user `steve.ricapa@gmail.com`, región configurada `us-east-1`; no se imprimieron credenciales. Aún no se confirmó que esa sea la cuenta autorizada por el propietario ni el origen/dominio/IP administrativa necesarios para CORS/HTTPS/SSH. Docker local sigue detenido. Antes de crear recursos: inventariar recursos OportunIA existentes, región SageMaker y permisos/quotas en modo lectura; no duplicar infraestructura. Se inicia integración de simulador persistente en alcance aislado mientras se valida cloud.
- Aclaración del usuario: cuenta confirmada; nombre correcto de producto BLB; no hay dominio; administrar solo mediante SSM, sin SSH. No se encontraron instancias de proyecto ni endpoints SageMaker activos en regiones consultadas. Cloud9 AMI SSM parameter no existe; AMI Canonical Ubuntu 22.04 x86_64 `ami-055190852d0d98467`, owner 099720109477, disponible. Creada EC2 `i-02896ac4c8741831d` (t3a.large, us-east-1b), gp3 30 GB cifrado, IMDSv2 obligatorio, SG dedicado sin ingreso y egress tcp/80,443. Perfil IAM dedicado para SSM y escritura acotada de secreto temporal de contraseña inicial. IP pública solo permite egress; no hay puertos entrantes ni URL HTTPS pública.

## Integración OportunIA Phase 2 · 2026-12-05
Integrados y revisados entregables A–D en `api-MVP/`, manteniendo cambios sin commit/push, sin tocar frontend/experimentos y sin provisionar AWS. Se añadieron los 30 URLs solicitados a `data/bankvision/sources.csv` con derechos desconocidos y descarga bloqueada; tres alternativas Wikimedia quedaron solo como candidatos licenciados, pendientes de privacidad. No se descargaron fotos ni pesos. Registrado el router demo autenticado; sus assets siguen vacíos. Telemetría YOLO ahora acepta metadatos edge opcionales, idempotencia por event_id, rechaza timestamps >5 min futuros, clasifica eventos >10 min como atrasados y evita que eventos antiguos reemplacen estado actual. Se extendió migración `0002`; filtro Kalman mantiene warm-up de seis mediciones y métricas científicas permanecen unavailable mientras no haya pipeline integrado.
- Validación integrada: Ruff y `compileall` pasan; CSV contiene exactamente IDs 01–30. `pytest` no carga por ausencia de `neo4j` en Python 3.12; Python 3.14 tampoco tiene pytest. Docker daemon sigue detenido: Compose de configuración no es prueba E2E. YOLO real, inferencia/benchmark, telemetría visual y assets demo no disponibles; no afirmar resultados empíricos. Pendiente instalar entorno dev reproducible y ejecutar tests/end-to-end con Docker.

## Worker D · analytics/demo · 2026-12-05
Alcance registrado tras revisar Git: analytics router, paquete demo, contratos analytics/demo/API y pruebas propias dentro de `api-MVP/`. Se conserva el trabajo previo sin rastrear. No tocar modelos, telemetría, módulos científicos, `main.py`, frontend, experimentos ni AWS; no publicar/push.
- Contratos de resumen compatibles con claves existentes, métricas analíticas indisponibles explícitas y activos demo aprobados vacíos. La analítica ya está registrada en `main.py`; demo requiere integración explícita posterior. Ruff pasó en archivos propios; pytest bloqueado porque falta la dependencia `neo4j` del entorno local.

## Worker C · predicción y optimización · 2026-12-05
Git revisado: `main` con cambios preexistentes en `bitacora.md` y `api-MVP/` no rastreado; conservarlos. Alcance exclusivo: `api-MVP/app/modules/optimization`, `predictions`, integración SageMaker, pruebas propias y `scripts/backtest_economics.py`. Implementar contrato de créditos mensuales (sin datos de competencia), ausencia explícita si endpoint no existe, reasignación OR-Tools con aprobación humana y backtest económico simulado sin doble conteo. Sin cambios en modelos centrales, despliegue AWS ni publicación.
- Implementado y probado: 6 pruebas Worker C pasan; Ruff limpio. Backtest sintético compara optimizador, no-transferencia y greedy con los mismos costos, demuestra un caso inviable y registra supuestos simulados. Sin endpoint configurado la predicción devuelve `unavailable`; no hay inferencia inventada.

## Worker A · BankVision / edge · 2026-12-05
Inicio tras leer AGENTS.md y bitácora y revisar Git. Alcance: `api-MVP/edge/`, `api-MVP/data/bankvision/`, `scripts/download_bankvision.py`, `scripts/benchmark_yolo.py` y pruebas propias. Estado inicial: `bitacora.md` modificado y `api-MVP/` sin seguimiento; preservar ambos. No se recibió en el contexto la lista de 30 URLs solicitada para el manifiesto; no inventar candidatos ni descargar imágenes, y mantener derechos como pendientes. Sin cambios en API compartida, despliegue, modelos ni experimentos.

## Worker B · ocupación, colas y Wavetec · 2026-12-05
Implementación limitada a `api-MVP/app/modules/occupancy`, `queues`, `integrations/wavetec.py`, scripts operativos y pruebas propias. Contratos/rutas existentes revisados; no tocar modelos centrales, telemetría, analítica, frontend, experimentos ni AWS. Simulaciones explícitamente estocásticas/reproducibles, sin presentarlas como validación empírica.
- Implementados filtro Kalman lineal con actualización Joseph, solución lineal, observaciones parciales/missing, clipping físico, warmup y guardia de frescura; M/M/c Erlang C y SimPy transient con semilla y estados de estabilidad; scripts de seed/simulación/benchmark y pruebas. Ruff y compileall pasan. Pytest no pudo cargar: Python 3.12 carece de `neo4j` y Python 3.14 no tiene pytest; no se reportan tests ejecutados con éxito.

## OportunIA Phase 2 · 2026-12-05
Inicio tras revisar estado y stack. Docker Desktop vuelve a estar detenido; se informó al usuario de inmediato. Continuar en paralelo por ownership separado: edge/dataset, simulación+Kalman+colas, SageMaker+optimización, y analytics/demo/contratos. No alterar frontend ni experimentos ni provisionar AWS.

## OportunIA Backend MVP · 2026-12-05
Inicio de base independiente en `api-MVP/`, sin tocar frontend, modelos SageMaker ni experimentos. Primero contrato ejecutable: FastAPI, Postgres/Neo4j con migración, auth y agencias/grafo/demo; no crear recursos AWS ni simular algoritmos científicos no implementados.
- Base implementada: configuración/dependencias fijadas, Compose API/Postgres/Neo4j/Nginx, Alembic, modelos operativos, auth Argon2id/JWT/refresh rotativo, roles/usuarios, telemetría con clave separada, mock Wavetec, seed Lima y sync idempotente al grafo, contracts/docs e IaC EC2 sin apply. Los módulos científicos pendientes devuelven 501 explícito.
- Verificación local: 9 pruebas pasan (SQLite de test para flujo login/rotación/replay, autorización usuario y telemetría); Ruff y `docker compose config` de desarrollo/producción pasan; SQL offline de Alembic generado. Docker Desktop engine no está activo, por lo que build/servicios Postgres-Neo4j y aceptación end-to-end no se pudieron ejecutar. Terraform CLI no instalado; IaC sin `validate/plan/apply`. No se crearon recursos AWS.

## Backend en un solo EC2 · 2026-12-05
10:40 Lima. Solicitud del usuario de levantar todo el backend TADQ en un único EC2 mediante un solo `docker-compose.yml` (sin SageMaker distribuido ni Vercel). Se añaden `Dockerfile`, `requirements-serve.txt`, `app/` (FastAPI + pipeline `v7_full` + SQLite + UI mínima) y `docker-compose.yml`; datos y salidas en volúmenes locales (`datos/`, `deploy_data/`) con rutas únicas por `run_id`. No se reentrena ningún artefacto existente ni se altera ningún CSV de entrega; sin push, publicación ni envío a Kaggle.

## Push proyecto · 2026-12-05
10:16 Lima. Solicitud explícita del usuario de publicar el proyecto en `main`. Se versionan solo archivos de código/configuración/documentación/pruebas; `.gitignore` mantiene fuera `datos/`, `artifacts/`, `submissions/`, `experiments/` y credenciales.

## Last Push · 2026-12-04
18:53 Lima. Auditoría rápida sin reentrenar: buscar predicciones y modelos persistidos; usar solo cachés históricas verificadas, macro original y pesos ya aprendidos. Conservar los diez CSV. Sin leaderboard ni sustituciones encubiertas.
- 18:54 Lima. No se localizó CatBoost individual ni FE/E individual de septiembre. Se ejecutaron comparaciones sin ajuste en los cinco cortes/128 semillas; E con redondeo independiente mejora normal/embargo pero pierde rolling. Las fusiones disponibles pierden frente a E. Diez CSV revalidados; sin candidato nuevo ni envío. Informe `reports/last_push.md`.
- Exportación autorizada de E con redondeo independiente: detenida según instrucción. Las réplicas oficiales solo persistieron CSV enteros y manifiestos, y la caché E solo contiene cortes históricos. No se localizaron sumas fraccionarias originales de septiembre. Sin reconstrucción, reentrenamiento, consulta ni CSV nuevo.

## Final 19 Minutes · 2026-12-04
18:41 Lima. Tres procesos locales nuevos: EBM con las cuatro familias de E; FE de tres semillas fijas; CatBoost con interceptos fuente regularizados. Reutilizar macro y controles congelados, sin ablaciones ni plataforma. Proteger siete CSV; no exportar sin validación histórica y dos réplicas.
- A y C completaron los cinco cortes con las 128 particiones congeladas y pierden frente a E en cada corte. No exportar. Siete entregas revalidadas; 118 pruebas aprobadas.
- 18:45 Lima. B completa y pierde los cinco cortes frente a E pese a superar al 50/50 previo. No hay candidato nuevo ni nueva inferencia de septiembre. `artifacts/FINAL19_UPLOAD/` vacía. Informe `reports/final19.md`.
- 18:46 Lima. Autorización expresa para exportar los tres brazos puros como experimentales, sin cambiar su evaluación histórica ni el principal. Macro original y recetas intactas; dos réplicas por brazo; prioridad y apertura inmediata para Bagging. Sin consultas o envíos a Kaggle.
- 18:49 Lima. Exportaciones experimentales terminadas: Bagging, EBM y CatBoost, cada uno con dos réplicas idénticas, 20 lotes válidos y 13 524 clientes estimados. Las tres huellas son distintas entre sí y de las siete previas, que siguen intactas. Se abrió primero Bagging y luego se reabrió la misma carpeta temporal con los tres CSV. Huellas y ruta en `reports/final19.md`. Sin envíos.

## Final Feature Fusion · 2026-12-04
18:35 Lima. Tres líneas locales: recuperar E alineado una vez y fusionar sin ajustar pesos; RFF con vistas financieras fuente y cap intacto; ablaciones de E por familia. No ajustar sobre destino ni consultar plataforma. Proteger siete CSV anteriores.
- A: las dos fusiones mejoran marginalmente al 50/50, pero empeoran los tres promedios frente a E puro; no exportar. B: agregar la vista RFF nueva pierde 1,87109 MAE14 en embargo pese a ganar marginalmente rolling y normal; no reemplazar la macro. Bases p. 4: 10 envíos diarios por equipo, máximo tres selecciones; cupo consumido no verificable localmente.
- C: quitar cualquiera de las cuatro familias de E empeora los tres promedios de MAE14 entero. Se mantiene E completo como experimental y EBM + RFF acotada como principal; sin nueva inferencia ni CSV. Siete entregas preservadas, 118 pruebas aprobadas. Informe `reports/final_feature_fusion.md`.

## Feature Heuristics · 2026-12-04
18:19 Lima. Reutilizar controles OOT y macro congelada; comparar representaciones financieras con FE sin búsqueda de hiperparámetros y ejecutar factorial de pesos/redondeo por separado. Las referencias de transformación se ajustarán solo con fuentes históricas elegibles; no se habilita ajuste con cohortes destino sin autorización. Sin Kaggle ni modificación de las seis entregas.
- A–E evaluados: E puro gana 4/5 cortes y los tres bloques frente al 50/50 y FE puro. Ventaja retrospectiva pequeña, sin mes confirmatorio. Preparar una sola exportación experimental condicionada a réplica histórica y a identidad entre dos réplicas oficiales. Factorial sin sinergia; no exportar. 118 pruebas aprobadas.
- 18:25 Lima. Réplica histórica exacta y dos exportaciones idénticas de `DeepThinkers_LightGBM_FE_Feature_RFF.csv`: 20 lotes, 13 524 clientes, SHA-256 `fadfd396a9306d52719357957cfe54124f277d9cac7caca9cefb98198373c4c7`. Carpeta temporal de carga abierta con solo el experimental. Seis CSV anteriores intactos; sin envío ni cambio del principal. Informe `reports/feature_heuristics.md`.

## Heuristic V2 · 2026-12-04
18:13 Lima. Procesos locales sobre caché OOT y réplica RFF sin reentrenar EBM. A: simplex regularizado con pérdida entera, residual centrado y grupos; C: redondeo independiente y mediana empírica OOT centrada (no repetir Poisson-binomial exacta); B: QuantCal sobre el mapa RFF histórico. Separar calibración y evaluación; 128 particiones congeladas y sin septiembre para selección. Seis entregas intactas; 19:00 es el cierre provisional comunicado.
- A/B/C completaron cinco cortes. A centrado mejora −0,00298 MAE14 rolling solo por agosto; la variación por partición incluye cero en ese corte. B calibra RFF real y no gana ningún bloque. C intercambia ganancias y pérdidas según corte. Sin integración nueva ni CSV; 115 pruebas y seis entregas de 20 lotes verificadas. Informe `reports/heuristic_v2.md`.

## Heuristic Post-Processing · 2026-12-04
18:06 Lima. Prórroga de una hora reportada por el equipo; 19:00 provisional hasta corroborar. Priorizar caché OOT local, alineación por índice histórico sin usarlo como predictor. Solo reproducir recetas faltantes; separar controles sintéticos, evidencia temporal y decisión de exportación. Sin leaderboard ni envíos; proteger los seis CSV previos.
- 18:10 Lima. Caché completa: cinco cortes y tres modelos reproducen el panel archivado. Multiaccuracy solo se activó en agosto rolling; EBM ganó 0,00056 MAE14 rolling y los otros dos perdieron. Embargo sin cambios por abstención; no promover.
- B: QuantCal L1/L2 sobre bolsas PCC/PACC (no RFF exacto), dos réplicas idénticas. Ambas versiones acotadas pierden los cinco cortes; la mejora ante label shift sintético no se traslada. No exportar ni integrar con A.
- D: TTA de antigüedad no mejora rolling ni normal; ganancias marginales en embargo se revierten a macro oracular en las pruebas de sensibilidad. Amortización negativa ya recortada en EBM. No promover.
- 18:12: FS-UP-ACC con macro fija pierde los tres cortes activos, ΔMAE14 +0,1641/+0,1967/+0,2026 rolling/embargo/normal; aplazar integración y no exportar. Caché OOT local conservada.

## Ensamble adaptativo sin reentrenar · 2026-12-04
17:58 Lima. Bloqueado: los paneles de LightGBM y del 50/50 guardan solo métricas y totales por partición, no predicciones OOT alineadas por fila o conteos sin redondear por lote. Tampoco se localizó una predicción de septiembre de LightGBM convencional. No se puede optimizar MAE entero de la mezcla ni verificar superioridad con esos insumos. No se ajustaron pesos, reentrenaron modelos ni exportaron archivos.

## Entrega experimental LightGBM FE puro · 2026-12-04
17:51 Lima. Exportación explícitamente solicitada: LightGBM perfilado con configuración histórica y macro EBM+RFF congelada ya calculada en las réplicas FE50. Dos ajustes independientes solo de LightGBM; no ajustar EBM ni consultar leaderboard. Conservar los cinco CSV anteriores.
- 17:53 Lima. Dos réplicas idénticas, 20 lotes válidos y 13 524 clientes estimados. SHA-256 `2d9217fd8fc6d8a960c2a9ba0b259260a9101779356a3b5701fc2400f171f989`. Carpeta temporal abierta con solo el nuevo CSV. Entregas anteriores intactas; sin envío.

## Entrega experimental 50/50 · 2026-12-04
17:43 Lima. Autorización expresa del equipo para exportar la receta histórica sin cambios: EBM y LightGBM perfilado a macro EBM+RFF, promedio 50/50. Congelar antes de abrir septiembre, dos ajustes independientes, validar y copiar solo el CSV. Sin envíos automáticos.
- 17:47 Lima. Dos reproducciones idénticas: 13 524 clientes, 20 lotes, SHA-256 `66f0f78291d6a3b10ebb018b7fdef38ba66aab4035b4ec8836c8e3622c690b85`. Carpeta temporal abierta con solo el CSV. Cuatro anteriores intactos; sin envío.

## Last Optimization · 2026-12-04
17:35 Lima. Un único promedio 50/50 de probabilidades EBM y LightGBM perfilado con macro principal. Reusar OOT archivado cuando sea posible; las métricas agregadas no reconstruyen un promedio por fila. Si es necesario, repetir solo los dos ajustes congelados por ventana, cotejar ambos con el archivo y no seleccionar pesos. Corte de pruebas 17:42; entrega desde 17:45.
- 17:38 Lima: reproducción mínima de ambos componentes en tres ventanas; coincidieron con el archivo entero en los cinco cortes y 128 particiones. El 50/50 mantuvo total y obtuvo 122,5151/179,8890/16,6967 MAE14 rolling/embargo/normal frente a 122,5525/179,8856/16,7497. Mejora en 4/5 cortes, no material y sin ganancia promedio embargo; correlación de residuos 0,9948–0,9970, varianza residual menor que la de ambos componentes en 3/5. No promover ni acceder a septiembre. Manifiesto y cuatro CSV de 20 lotes verificados. Resultados `experiments/last_optimization/run/`.

## Nonlinear Fixed Effects · 2026-12-04
17:29 Lima: LightGBM instalado (4.6.0); no se encontró objetivo perfilado equivalente. Fijar 220 rondas, hiperparámetros comunes, logística ordinaria/efectos mensuales perfilados/ranking logístico intrames, EBM archivado y cinco cortes con macro fija. Sin ajustes al ver los resultados; fin de experimentos 17:35.
- 17:32 Lima: cinco cortes × 128 particiones emparejadas, conteos enteros a macro fija. MAE14 rolling/embargo/normal: EBM 122,5525/179,8856/16,7497; LightGBM binario 122,5294/179,8945/16,7241; perfilado 122,4998/179,8993/16,6780; ranking 122,5268/179,9174/16,6970. La mayor ganancia del perfilado fue en agosto rolling (−0,1518), sin sostenerse en embargo. Interceptos reproducen las tasas fuente; pasan diferencias finitas e invariancia intrames. No promover: sin CSV nuevo, septiembre ni envíos; 115 pruebas y cuatro CSV congelados intactos. Resultados `experiments/nonlinear_fe/final/`.

## Final Breakthrough · 2026-12-04
17:16 Lima. Cuatro subagentes en paralelo para asignación agregada, expertos condicionados, auditoría de defectos y método independiente. Reutilizar artefactos, sin modelar ID/lote/fecha/orden; lote solo para sumar y contrastar. Resultados 17:30; preservar entrega manual 17:45 y cuatro congelados.
- 17:18: B/C/D interrumpidos por cuota; recuperación local. Reutilizar un replay común de tres ventanas EBM; B = pesos por uso de tarjeta con Brier a macro fija y shrinkage, D = beta monótona regularizada con logits OOT y reconciliación. Solo soportes históricos elegibles del mismo protocolo; sin cambios en julio por selección retrospectiva.
- 17:21: A/B/D completan los cinco cortes y las 128 particiones comunes a macro fija; ΔMAE14 rolling +0,0056/+0,0108/+0,0087, embargo idéntico por respaldo. Auditoría local sin defecto material reproducido. Sin integración, CSV nuevo, septiembre ni envío. 115 pruebas; conservar portafolio.

## Final Ensemble Optimization · 2026-12-04
16:56 Lima. Cinco líneas en paralelo, reutilizar archivos históricos y evitar réplicas innecesarias. Reservar 17:25–17:45 para validación, reproducción y selección; no usar septiembre antes de congelar una decisión. Cuatro CSV protegidos.
- D: DRO reduce su objetivo teórico y empeora el MAE14 realizado frente al mismo reparto uniforme del total principal (123,28/180,29 vs 123,18/180,25). Réplica exacta de tablas. No promover.
- C: mezcla fija de composición EBM/v7 a macro común, ΔMAE14 entero +0,0110 / +0,0022. El diagnóstico oracular sin redondear tampoco muestra mejora material. No promover.
- B: jerarquía acotada 123,35 rolling / 179,89 embargo frente a 122,55 / 179,89 del principal; tres empates, dos pérdidas. Cap iguala ambos ensambles en 4/5. No promover.
- E: atenuación por desacuerdo de rangos a macro fija, ΔMAE14 +0,00483 rolling / −0,00390 embargo. Ganancias no materiales, log-loss peor en 5/5. No promover.
- 17:11: A completa cinco cortes, 128 particiones por corte. Mezcla Poisson-binomial 123,27 / 181,86 / 16,60 MAE14; mejora normal de solo 0,01 frente al mismo promedio ponderado. Cierre de la ronda sin nuevo candidato ni envíos. Mantener el principal y v6; segmentado opcional en lugar de v7.

## Quantification Specialized Learners · 2026-12-04
16:49 Lima. Cribado paralelo Quantification Trees/Forests, pérdidas estructuradas, ocupación de hojas y auditoría. Último inicio de entrenamiento 17:10, evaluación hasta 17:25 y entrega manual desde 17:35; no tocar congelados ni septiembre antes de congelar una promoción histórica válida.
- D: se recuperó el panel entero emparejado; ocupación de hojas ya evaluada con LightGBM y calibración disjunta. La comparación relevante para C es el aporte del suavizado/selección, no redescubrir el mecanismo. A y B no tienen duplicado exacto localizado.
- 16:52: B completa cinco cortes; mejor brazo directo NKLD 154,13 / 202,81 MAE14 frente a 122,55 / 179,89 principal. Q a macro fija gana al control hinge pero no a EBM. Sin promoción.
- 16:53: A completa cinco cortes. Bosque híbrido 122,71 / 180,02 MAE14 a macro fija, indistinguible en la práctica del RF equivalente y peor que el principal. ACC gana el promedio embargo solo por julio. No promover.
- 16:53: C completa cinco cortes. RF acotado por hojas 123,06 / 180,01 / 17,45 MAE14; satura e iguala la macro del principal en 4/5 y pierde la composición en 5/5. Cierre de esta ronda sin integración ni CSV nuevo; 115 pruebas aprobadas.

## Last 90 Minutes · 2026-12-04
Inicio 16:40 Lima (79 min al cierre). Cinco líneas paralelas de historial: mezcla unilateral, PU, anclas, objetivo micro y challenger científico. ~4 GiB libres; una hebra por línea, carga de columnas acotada; conservar los cuatro CSV, sin Kaggle ni septiembre para elegir. Mantener el corte de nuevos entrenamientos a las 17:00 y proteger entrega manual desde las 17:40 a más tardar.
- 16:43: E completó cinco cortes; la invariancia afín funciona en sintético pero elimina señal de prevalencia. Cap saturado en los cinco cortes, 124,62 / 188,65 / 20,02. No promover.
- 16:44: D completa cinco cortes. Brier centrado pierde en MAE14 entero frente al principal en los cinco; +0,107 rolling / +0,083 embargo a macro fija. No promover.
- 16:44: B completa cinco cortes. PU acotado 123,85 rolling / 177,03 embargo en MAE14 entero; pierde contra ELSA con cap en ambos y la restricción relajada excluye agosto real. No promover.
- 16:45: E2 descarta el selector de fuentes por falta de pseudo-destinos admisibles; diagnóstico trivariado sin alertas en 12 comparaciones únicas, con potencia limitada por empates. Sin cambios predictivos.
- 16:45: A completa cinco cortes. Límites simples ampliados de 47–49 pp; el techo estricto contradice ambos lados en 5/5. SuMPE acotado 123,92 / 180,13 MAE14, por detrás del principal. Sin promoción.
- 16:45: C completa cinco cortes; ninguna ancla modifica la mediana y el intervalo bilateral condicional promedia 33,19 pp. Comparar integración A+B+C de forma diagnóstica antes de concluir si añade información.
- 16:48: A+C no restringe al principal en ningún corte; añadir B al 1 % excluye al principal y a la verdad en ambos agostos. Al 2 % tampoco restringe al principal. Sin promoción; 115 pruebas aprobadas.

## Ultimate Final Sprint · 2026-12-04
16:25 Lima. Cuatro SHA originales verificados. Screening paralelo A (regresión de bolsas), B (dependencias), C (residuos OOT) con cinco folds y sin septiembre. No relajar caps para generar tasas. Proteger reproducción y entrega manual.
- 16:31: C termina sin ganancia micro. A macro idéntica, MAE entero rolling +0,0100 (20 lotes) y +0,0071 (14). Tres folds sin corrección elegible. No promover.
- 16:33: B completa cinco folds. La cópula directa gana en julio, no en los cortes normales; dentro del cap pierde rolling/embargo y la integración de la dependencia empeora los cinco cortes. No promover.
- 16:34: A completa cinco folds y tres semillas. Mejor rolling MAE14 123,14 frente a 122,55 principal; cap saturado en 78/90 ajustes. Cierre sin promoción ni integración: los cuatro CSV conservan las huellas y la carpeta nueva sigue vacía. No se abrió septiembre ni se hizo ningún envío. Selección manual antes de las 18:00 Lima.

## Supervisor V2 · 2026-12-04
Inicio 03:04 Lima. Añadir autoría dinámica y benchmark local por capacidades limitadas. Docker no está activo; no ejecutar Python arbitrario generado en el host. Presupuesto 60 min y seis perspectivas independientes; proteger congelados y prohibir Kaggle/envíos.
- Supervisor V2 iniciado 03:07:50 Lima. Primera sesión escribió y registró un contraste ortogonal de asimetría entre fuentes, SHA de AST `290041098fec44f55183d61a1140dd474c0d3569bc3e491bbefd7708b716496f`, antes de calcular el benchmark. 113 pruebas aprobadas; cuatro CSV con sus SHA originales.
- 03:11:40 Lima: primera ronda ejecutada en los cinco folds: ΔMAE +0,415636 rolling / 0 embargo / +0,623453 normal. No promover. V2 abrió automáticamente la segunda sesión (cuantificación) con los resultados de la primera. Suite ampliada: 115 aprobadas, incluidas alteración posregistro, cinco folds sintéticos, contrato de literatura y aislamiento del intérprete.
- 03:26 Lima: cierre por 18/18 invocaciones, tras 18 min 10 s de los 60 min presupuestados. Nueve programas registrados y evaluados; cuatro propuestas rechazadas por validación. Los eventos confirman que las sesiones 2 y 3 recibieron resultados previos. Los nueve programas empeoraron rolling y normal; ninguno mejoró embargo. Seis obtuvieron las mismas métricas observadas a pesar de tener programas distintos. El alcance de la revisión final quedó limitado al contexto reciente; el balance de los nueve se verificó en el checkpoint completo. EBM + RFF acotada se conserva y los cuatro SHA se revalidaron. Sin procesos activos ni reinicio automático.

## Supervisor de investigación · 2026-12-04
Reemplazar vigilancia por sesiones CLI independientes con resultados y cálculos locales. No habilitar autoaprobación ni exponer filas al proveedor; límites y parada de Lima explícitos.
- Vigilante anterior detenido. Supervisor v2.1.4 iniciado 02:43 Lima con `openai/gpt-6.2-sol`, agente `build`; primera sesión real eligió A06. A06–A07 prerregistradas, ejecución local, revisión independiente al agotar los trabajos. 103 pruebas, incluidas exclusión mutua, cancelación, contrato de respuesta y traspaso entre rondas. Cuatro SHA y 49 huellas congeladas comprobados.
- 02:47 Lima: verificado el encadenamiento de dos sesiones independientes y ejecución de ambos trabajos. A06 aceptó 4/5 cortes, ΔMAE rolling −0,0018, embargo sin cambio y ΔMAE14 histórico +0,0039. A07 obtiene cota condicional hipotética de 76,74–79,02 para tres decisiones con oráculo, no una estimación privada. Sin promoción. Tercera sesión iniciada automáticamente para revisión científica.
- 02:47:11 Lima: tercera sesión completada y supervisor salió. La propuesta de dispersión por fuente se solapa con `reliable_cap` y `elsa_robust_cap`; no es otro experimento defendible sin distinguir mecanismo o falsación. No quedó ningún vigilante ni experimento activo.

## Autonomous Final Loop · 2026-12-04
Inicio 02:14 Lima. Auditar cap con artefactos históricos y después probar mecanismos distintos con hipótesis registradas. Parada de entrenamiento 17:00 Lima; cuatro CSV y entorno estable protegidos. Sin Kaggle, septiembre para selección ni envíos.
- A01–A05: saturación positiva en todos los pares de encoders; placebo empata shock/embargo pero no normal; proyección por tarjeta pierde >50 % de separación; redondeo óptimo no cambia la decisión competitiva; cota sintética documenta no identificación. Conservar principal y los cuatro CSV (SHA y 20 lotes verificados); 99 pruebas. Modo auditoría/espera hasta 17:00. Registro `reports/autonomous_final_loop/`.

## High-Risk Predictive Challenger · 2026-12-04
Inicio 02:00 Lima; máximo 60 min y margen hasta el cierre 18:00. Sin autorización explícita de checkpoints, no TabICL/TabPFN. Contraste temporal supervisado contra BCE bajo diseño pareado, tres semillas y cinco folds; conservar cuatro CSV, sin Kaggle ni inferencia oficial para elegir.
- Cierre: caps BCE y contrastivo producen igual macro en las 15 parejas fold×semilla. El contraste reduce deriva normalizada modestamente, pero no mejora la composición ni estabiliza la tasa directa. No se exporta candidato. Resultados y manifiesto en `experiments/high_risk_challenger/`, informe en `reports/high_risk_challenger/report.md`.

## Last Breakthrough · 2026-12-04
Inicio 01:48 Lima; cierre 18:00 inferido por sede, corte interno 17:00. Puente instrumental discreto/lineal y offset calendario en historia; ningún reentrenamiento del principal ni lectura de septiembre para selección. Mantener cuatro CSV congelados.
- Cierre: cinco folds; puente de dominio se abstiene siempre, instrumento RCC añade rango sin ganancia. Offset ayuda a cloglog en julio pero pierde en normales y agosto embargo. Contabilidad sin población/ventanas compatibles, no convertir en señal. 96 pruebas y 49 huellas de lock verificadas, cuatro entregas validadas sin nueva inferencia. No CSV ni envío nuevo. Informes y resultados `last_breakthrough/`.

## Final Predictive Attack · 2026-12-04
Inicio 01:28 Lima; quedan ~16 h 32 min hasta las 18:00 (zona inferida). P0: congelar y reproducir `seg_cap` antes de inferencia experimental autorizada; no tocar envíos. P1+: comparar ternas, intensidad de composición y cuantificadores solo en historia. No consultar Kaggle.
- P0 completado: `DeepThinkers_RFF_Segmented.csv`, 13 728 clientes, SHA-256 `fedcedd8e0ae0889ffbcffff7d4e57d403f0742e4887805992fd67a858381cb4`. Dos ajustes independientes, comparación byte a byte, 20 lotes e invariancia a inversión de filas. Único archivo en `artifacts/FINAL_PREDICTIVE_ATTACK_UPLOAD/`, abierto en el Explorador. Experimental, sin envío ni selección automática.
- Cierre: 35 brazos en cinco folds, 892 filas con estrés y 2 464 evaluaciones de 56 ternas. Si se incorpora el segmentado, sustituir v7, no v6: preserva cobertura de composición y casi toda la de baja demanda. ELSA, momentos robustos y variantes GMNet no justifican otra salida oficial. 94 pruebas aprobadas; lock, originales y réplicas verificados. Sin envíos.

## Predictive Breakthrough · 2026-12-03
Inicio 21:41 Lima, ~20 h 19 min hasta cierre (18:00 Lima inferida, 4 dic.). Solo histórico en `experiments/predictive_breakthrough/`. Evaluar el aporte marginal al portafolio con los tres controles congelados; no consultar ranking ni inferir sobre septiembre sin promoción. Bases pp. 2–4 no confirman autorización de checkpoints externos.
- Evidencia rolling completa: reemplazar v6 por RFF segmentado mejora el mínimo retrospectivo de 14 lotes en julio y estrés positivo, pero pierde +10,24 en baja demanda y +129,16 ante cambio de composición. El GMNet compacto mezcla alcanzó 88,30 rolling / 339,57 embargo; el beneficio se concentra en julio rolling. No promover. 92 pruebas y 41 huellas congeladas verificadas. Sin inferencia oficial nueva ni envíos.
- Cierre del panel: consolidados ambos cortes con embargo y los tres rolling (`experiments/predictive_breakthrough/summary/`). RFF segmentado con cap 173,27 embargo frente a 179,63 del principal; confirmación completa 177,62 y media amplitud 178,54. Cross-fitting mejora embargo en los tres cuantificadores directos respecto a sus controles in-fit, pero empeora rolling. No modifica la decisión de portafolio.

## Maximum Predictive Performance · 2026-12-04
Inicio 21:22 Lima del 3 dic. (02:22 UTC del 4); cierre 18:00 Lima inferida según calendario local. Solo investigación predictiva en historia permitida, rutas `maximum_predictive/`; sin septiembre, Kaggle, MVP ni alteraciones de candidatos. Tratar preentrenados como no habilitados hasta verificar permiso específico.
- Addendum: panel micro integrado en `experiments/maximum_predictive/consolidated-v2/` (170 filas, 34 brazos × cinco folds). Ensamble fijo/OOT equivalente: 17,711 oracular frente a 17,743 EBM, sin cambio operativo material a macro v7. Se mantuvo el consolidado inicial; 89 pruebas pasaron y 41 huellas congeladas verificadas.
- Paneles principales: RFF segmentado con cap 121,28 rolling / 173,27 embargo, pero 18,64 normal y hasta +7,29 en estrés; el micro ridge apenas cambia MAE. Revolution temperado 120,55, sin mejora normal/embargo; no promover la mezcla fija. GMNet diagonal APP y TabM local completaron cinco folds sin justificar sustitución. 89 pruebas aprobadas. Huellas congeladas verificadas; sin nuevo CSV oficial.

## Grand Final · Ventaja competitiva 2.0
Inicio: panel factorial modelo × política, capacidad flexible y abstención; contraste conjunto probabilístico y auditorías en los cinco folds existentes. Rutas nuevas `grand_final/v2`; sin MVP anticipado, datos oficiales de prueba, Kaggle ni modificación de entregas. Los resultados son retrospectivos o simulados, no prospectivos.
- Cierre 2.0: 45 métricas por fold y 14 400 comparaciones de costo. ML conjunto falla con deriva; temperado no justifica promoción. La comparación factorial muestra el peso de la política; flexible y sustitución automática tras alertas no ganan el ensayo principal. 86 pruebas aprobadas y CSV congelados verificados. Informes en `reports/grand_final/v2/`; segunda laptop y prueba física sin red pendientes.

## Grand Final · 2026-12-03
Inicio 20:12 local tras lectura de bases y guías. Investigación retrospectiva independiente y simulación financiera agregada; reservar construcción e integración del MVP y materiales de entrega presencial al bloque oficial ante ausencia de permiso inequívoco. No tocar modelos ni CSV congelados; scores públicos comunicados por el equipo se registran solo como evidencia externa.
- Cierre: 35 métricas por fold (7 brazos × 5), 150 decisiones enteras por semilla, 42 controles sintéticos y 810 filas de valor simulado. Ni Evolution por familia ni Revolution-Lite justifican promoción. El perfil de agosto admite 18 % y 28 % con contaminación libre del 15 %, sin afirmar cobertura. Diez casos operativos ejecutados y 83 pruebas aprobadas. Auditoría verificó las dependencias congeladas, los dos CSV y ambos checkpoints principales. Índice `reports/grand_final/README.md`; manifiesto `artifacts/grand_final/reproducibility_manifest.json`. Sin MVP previo, nuevos envíos, push ni publicación.

## Programa competitivo final · 2026-12-03
Inicio 19:43 local. Portfolio por mecanismos, no cuadrícula de tasas. Comparar mediana RFF acotada con correcciones relativas a anclas mensuales y fiabilidad por exclusión; en paralelo QP, JCPOT y transporte doblemente robusto. Congelar selección antes de leer cartera oficial; no consultar Kaggle ni enviar.
- Entrega local: selección congelada antes de inferencia. EBM + mediana RFF acotada 13 524; +205 frente a v7, +512 frente a v6. Dos ajustes independientes reprodujeron SHA-256 `d766793e89c9ea9816ae61c24a27723933bb2f525d8c97feb0c8a5754bd7ac82`; 20 lotes y verificación de invariancia a invertir filas. Carpeta abierta con ese CSV y v7 conservador. Sin acceso a Kaggle ni envío.
- Cierre experimental: 59 brazos incluidos comparadores, 295 métricas por fold. El QP por clase, JCPOT y DR no justificaron un tercer candidato; la mezcla fija EBM–atención mejoró el oráculo a 17,63 sin mejora operativa material frente a EBM. Consolidado y estrategias en `experiments/final_competitive_research/` y `reports/final_competitive_research/`.

## Multisource · 2026-12-03
Inicio 18:56 local. Contraste emparejado de pesos por clase, referencias mensuales robustas y deriva regularizada, sin excluir julio como regla. Reutilizar métricas previas, ajustar solo logística v7 y representaciones pequeñas, preservar folds/semillas. Salidas nuevas `experiments/multisource/`; no Kaggle ni cartera oficial para selección.
- Profundización exploratoria: la mediana de tasas RFF por fuente mejoró 27,62 MAE rolling frente al pool directo, principalmente por agosto. Congelar antes del nuevo estrés tres brazos: mediana directa, mediana con el mismo cap simétrico de 0,30 pp y peso 25 % del screening, y esa corrección con el EBM ya configurado. Mantener v7 y EBM a macro v7 como controles; no retocar el peso por resultado.
- Cierre: igualar los pesos RFF subió agosto a 22,90 %; retirar solo los negativos de julio lo llevó a 19,62 % (diagnóstico, no regla). Mediana directa 112,90 rolling, frágil a mezcla; EBM + cap 122,80 rolling / 179,63 embargo, hasta +10,28 con baja demanda. 315 filas nuevas en cinco folds y 64 pruebas aprobadas. Manifiestos, tablas e informes consolidados; v7 permanece congelado, sin nuevo CSV, lectura oficial ni uso de Kaggle.

## Aceleración experimental · 2026-12-03
- Paquete local solicitado: reunir el informe técnico, la tabla maestra, la frontera de Pareto y el registro experimental en `artifacts/REVISION_ACCELERATION/` y abrir la carpeta en el Explorador. Solo copias locales.
Continuación 18:02 local: cinco folds de tabulares y multivista completos. Comparación integrada predefinida 2×2 (v7/EBM × macro v7/RFF 10 %) en cinco folds y estrés congelado rolling, antes de consolidar; sin modificar ejecuciones previas.
- Cierre: factorial completado; 125,093 rolling y 184,722 embargo integrados frente a 125,081 y 184,716 para RFF 10 % solo. Conserva deterioro máximo de 11,164 en baja demanda. 88 brazos × 5 folds, 65,74 min acumulados por rama y 54 pruebas aprobadas. Tabla maestra, métricas por fold, tiempos, Pareto e informes consolidados. Se conserva v7, sin CSV nuevo, inferencia oficial ni envío.
17:17 local, 16 hilos lógicos y RTX 2060 6 GB; ramas experimentales independientes en `experiments/acceleration/`, sin modificar entregables anteriores. Cinco folds congelados, ningún uso de septiembre ni de Kaggle durante selección; medir por separado normal, shock, embargo y oráculo. Presupuesto objetivo 45–90 min de cómputo útil, con checkpoints y registro efectivo del consumo.

- CPS continuo completó 12 configuraciones; la adaptación que recupera parte de julio sobreestima agosto. DFM de amortización reproduce 19,61 MAE en julio; al quitar cuotas pagadas cambia su tasa de 28,33 a 36,48 %. Los 9 cuantificadores especializados experimentales completaron los 5 folds sin fallback. Deep Sets completó cinco folds y obtuvo 159,22 rolling. GMM ponderado empeoró rolling frente a la misma representación conjunta euclidiana. La mezcla RFF 10 % queda como experimento: 125,08 rolling vs. 126,07, con deterioro en meses normales; panel de estrés independiente de la grilla.

## Investigación autónoma · 2026-12-03
Paquete local de revisión: reunir los seis archivos solicitados, con prefijos de prioridad, en `artifacts/REVISION_AUTONOMOUS/` y abrir la carpeta en el Explorador. Solo copias locales; sin publicación.

Git y contratos revisados. Programa local en `configs/autonomous/`, `experiments/autonomous/`, `reports/autonomous_*`; conservar originales. Presupuesto inicial: dos vistas de momentos (lineales y kernels conjuntos), una prueba de cohorte/dependencia, un scorer no lineal, una proyección residual y dos pruebas macro/decisión; cinco folds congelados, sin acceso a cartera oficial, leaderboard ni envíos. Profundizar solo con ganancia micro ≈0,5 o macro ≈0,2 pp y evidencia de transferencia; no seleccionar por agosto.

- **Screen-v1:** 109,22 s, cinco folds y 16 variantes, v7 reproducido a `1e−8`. RFF conjunto 140,53 rolling y 161,66 embargo: el resultado en julio no transfiere a agosto. Boosting residual mejora oráculo 0,078 y rolling 0,034, lejos de justificar cambio. Panel adicional de 21 escenarios mantiene la guardia.
- **Coarsening-v1 y cierre:** se preservaron las restricciones finas, dominadas por celdas raras. Con coarsening histórico al 1 %, julio rolling da región de tasas totales 8,75–27,60 % a contaminación 5 %. H76/H77 documentan el sesgo invisible de mezcla y el margen de reasignación a total fijo. 77 hipótesis registradas, 48 pruebas aprobadas, hashes v6/v7 intactos. Sin promoción, CSV nuevo, publicación, push ni envío.

## V8 — inicio · 2026-12-03
Revisión stage-gated local de CPSM, recuperación temporal e intensidad. Git revisado: fuentes y entregas anteriores se conservan. Solo folds históricos y controles sintéticos; septiembre exclusivamente para auditoría descriptiva de ventanas. No leaderboard ni envío. Presupuesto: dos particiones Z/A, un enlace nuevo, dos tendencias y una cuadratura con tres priors; dos hilos BLAS. Exigir evidencia de transporte y tolerancia a violaciones antes de cualquier integración. Salidas en `experiments/v8/`.

**Cierre V8:** cinco folds completos y nueve mundos sintéticos en `experiments/v8/screen-v1/` (96,2 s; semillas congeladas). CPS ENT/RCC acercó julio a 30,20 % contra 28,40 % real, pero sobreestimó agosto (38,73 % contra 19,36 %); ninguna de las diez combinaciones pasa el filtro TV/soporte/anchura. H3 sin pares certificados; H2 y H7 detenidas sin ajuste redundante. Cloclog con macro fija no mejora el oráculo; tendencia y Student-t no mejoran el rolling. v7 reproducido en los cinco folds a `1e-8`. Se conserva v7; informes, tabla maestra y registro de hipótesis terminados. Sin CSV v8 ni envío.

## Paquete local de revisión — 2026-12-03
Solicitud del equipo: reunir los seis informes, métricas y CSV solicitados en una carpeta local bajo `artifacts/` y abrirla en el Explorador, sin publicar ni modificar los originales de la entrega.

Preparación para carga manual: verificar `submissions/final_primary.csv` y copiarlo sin cambios como único archivo de `artifacts/KAGGLE_UPLOAD/`. Sin reentrenar ni enviar a Kaggle.

### Primer envío oficial TADQ v6 — 2026-12-03
El equipo autorizó un único intento de envío mediante Kaggle CLI, exclusivamente de `submissions/final_primary.csv`. Validar contra plantilla, mapa oficial y manifiesto; no reentrenar ni modificar predicciones. Consultar estado y score sin reenviar.

Primer intento: el CLI salió con código 1 y pidió autenticación; no mostró HTTP 401 ni confirmó un envío. El equipo facilitó una credencial legacy. Se hará una consulta previa de solo lectura y se enviará solo si no existe ya ese candidato. La credencial se cargará únicamente en el entorno temporal del proceso, sin copiarla al repositorio ni registrarla.

Resultado con credencial legacy: la consulta previa de solo lectura falló con HTTP 401, confirmado por el SDK. No se realizó una segunda llamada de envío; no hay submission confirmada ni score. CSV verificado (20 lotes oficiales, 13 012 clientes y SHA-256 del manifiesto); Explorador abierto con `artifacts/KAGGLE_UPLOAD/DeepThinkers_TADQ_v6.csv` seleccionado para carga manual. Sin cambios en el CSV ni exposición de credenciales.

## Estado general
**TADQ v6 entregado:** MAE público oficial **29,50**, segundo puesto al momento del envío manual (reportado por el equipo). Privado desconocido. Se registra solo como resultado externo: no entra en configuraciones, estimación de tasas ni selección. T012–T022 en curso; preservar v6.
Objetivo: estimar demanda por lote minimizando MAE. Fase: P0 ejecutado y P1 parcial. Estado comprobado: contrato oficial, rolling retrospectivo, embargo, diagnósticos y suite de pruebas. Selector congelado: CatBoost PCC, J=266,495 en desarrollo; no se promueve tras confirmar 113,38 en agosto contra 40,14 de la mediana. Menor MAE medio retrospectivo no oracular entre los candidatos completos: 135,71 (mediana reconciliada), prácticamente igual a 135,95 de la mediana. Bloqueos: disponibilidad efectiva de etiquetas/RCC, pocos meses. No hay modelo final aprobado.

## Actividad T001 — inicio
- 2026-12-03 13:07 −05:00, Perú · agente OpenCode · `main`, referencia `35c8c2a`.
- Git revisado: únicamente `.gitignore` no rastreado. No hay bitácora ni código previo. Conservar materiales y datos.
- Archivos previstos: `AGENTS.md`, manifiesto, config congelada, módulos `src/tadq`, pruebas y reportes. Hipótesis: el error global domina; medir por separado composición. No se ha ejecutado entrenamiento en este punto.

## Tablero

| ID | Actividad | Responsable | Estado | Dependencias | Resultado |
|---|---|---|---|---|---|
| T001 | Contrato, rolling, embargo, baselines y reconciliación | OpenCode | DONE | CSV oficiales | Resultados persistidos; ver `reports/t001.md` |
| T002 | Cuantificación y diagnóstico de régimen | OpenCode | REVIEW | T001 | E023–E028 ejecutados; candidato exploratorio, sin envío |
| T003 | Forensia de julio y disponibilidad | Equipo | DONE | Datos oficiales | Forensia terminada; latencias no comprobadas |
| T004–T011 | Benchmark, validación y entrega | OpenCode | DONE | T001–T003 | v6 y respaldo congelados; nueve folds en competitive-v2 |
| T012–T018 | Auditoría, reparación e hipótesis | OpenCode | REVIEW | T001–T011 | Cinco folds en `experiments/v7-v1`; análisis acotado |
| T019–T022 | Integración, selección, estrés y entrega | OpenCode | DONE | T012–T018 | `v7_full` pasó umbrales y fue reproducido byte a byte; no enviado |

### Ronda T012–T022 · 2026-12-03
- T012–T015: `configs/v7.json`, `scripts/run_v7.py`, `src/tadq/research/v7.py`; preservados hashes de v6 y semillas de T001. Cinco folds en `experiments/v7-v1/` (132,23 s en total); benchmark sin cartera oficial ni score público. Réplica 88,19 %: dos indicadores muy raros de amortización explican +3,06 logits medios cada uno. Guardia v7: 18,21 % bajo la misma perturbación. Ganancia micro oracular 0,11, sin sustento para más complejidad; Huber macro concentra la mejora en agosto.
- T016–T018: `experiments/v7-partition-check-v1.json`, simulación y convolución con semilla 2026. Resumen `v7-summary-v2` corrige un cruce de rolling/embargo en simulación de ranking, preservando `v7-summary-v1`. Tabla maestra idéntica byte a byte entre resúmenes; no se reentrenó por esa corrección.
- T019–T022: `v7_full` 126,07 rolling, J 212,09, 189,00 embargo, 134,67 estrés de calidad. Se promueve para prueba manual por robustez operativa, sin afirmar superioridad prospectiva. Dos ajustes en 47,75 / 48,98 s producen CSV idénticos: 13 319 clientes, 19,515292 %. Control independiente `experiments/v7-official-check-v1.json`; 42 pruebas aprobadas tras corregir el diagnóstico de esquema inválido. `reports/tadq_v7_technical_report.md` documenta alcance, hipótesis descartadas y procedimientos no ejecutados. Sin envío, commit ni push.

## Reglas de colaboración
Leer esta bitácora y revisar Git antes de editar. Registrar archivos y actividad, respetar trabajo ajeno y no sobrescribir ejecuciones. Registrar también fallos. No publicar, enviar ni hacer push sin autorización. No incluir secretos ni filas individuales. Separar experimentos en conflicto.

### Programa competitivo T004–T011 · 2026-12-03 15:04 −05:00
OpenCode, `main` `35c8c2a`. Estado inicial: fuentes locales sin rastrear de T001–T003, que se conservan. Se toma entrega local (`submissions/`, `artifacts/` ignorados), benchmark incremental (`experiments/`), configuración, pruebas e informes nuevos. T004 primero; conservar semillas congeladas, sin leaderboard, sin fuentes externas de datos y sin envío ni push. Todos los resultados temporales nuevos son exploratorios.

- **E034 / T004:** `artifacts/t004-v1/manifest.json` y `submissions/t004_*.csv`; contrato oficial confirmado desde bases y XLSX. v6 19,065812 % (13 012), mediana 18,787643 % (12 822). Ajuste 65,13 s; exportación verificada por un segundo lector. Historia mayo–agosto; semilla/config `t002.json`; no se estimó MAE en septiembre porque no hay etiquetas. Selección congelada sin evaluación externa.
- **E035–E039 / T005–T009:** configuración restringida `configs/competitive.json`, runners `scripts/competitive.py`, `scripts/summarize_competitive.py`, módulo `src/tadq/research/competitive.py`. `competitive-v1` falló por límite L-BFGS-B en el objetivo agregado (gradiente 3,20e−5). `competitive-v2` usa trust-region con Hessiano-vector analítico y permite registrar el fallo de ese brazo sin abortar los otros. Sin retocar γ, pseudo-lotes ni criterio de parada por MAE. Pruebas del exportador, gradiente e invariancias: 40 aprobadas.
- **E040 / T006:** `experiments/macro-scenarios-t006-v1.csv`. Diagnóstico de decisión binomial normalizada, no forecast validado: con shocks −2/0/+3/+10 pp, minimax aumenta el MAE normal aproximado de 18,31 a 136,50 para bajar el peor de 341,24 a 204,74. Se conserva como análisis, no como CSV adicional.
- **E041 / T005–T006:** `experiments/temporal-sensitivity-v2.csv`. Coeficientes/splits T002, datos verificados por hash, sin reentrenar. Semejanza en cuantiles de score empeora agosto a 92,23 y recencia de los últimos dos interceptos a 127,45; no adoptar. Bajo partición aleatoria de residuos fijos, aproximación a MAE centrado 16,88/19,16/17,19. `v1` se preservó al agregar el diagnóstico de varianza.
- **Control T004:** `artifacts/t004-reproduction/`, `submissions/reproduction-t004/`. Los dos CSV coinciden byte a byte en reentrenamiento desde cero (99,06 s con benchmark en paralelo); recargar joblib también reproduce v6. `experiments/official-quality-v1.json`: cero alertas marginales de faltantes al umbral operativo de +5 pp.
- **T005–T009, criterio de decisión:** diez semillas de `configs/frozen.json`, histórico oficial, sin calibración con etiqueta del corte. `experiments/competitive-selection-v2/` consolida 3 rolling + 2 embargo; `runtime.csv` registra costo e historia de cada fold. Rolling junio/julio/agosto tardaron 130,60 / 164,35 / 258,99 s. Oracle v6 media 18,00, CatBoost 17,80 (no promover); BCE+Huber 18,04. Huber macro media 126,12 explica su mejora solo en agosto; mediana de mezcla 40 % J=203,02, pero el peso no está respaldado por datos. Integración v6 J=217,31 con MAE 131,31; no se promueven los cambios exploratorios. E039 stress: 369 comparaciones corte×severidad×método incl. limpio, regret medio perturbado 86,25 (v6) vs 16,76 (uniforme). Exclusión de julio, ablación de faltantes e invariancia oficial documentadas en `reports/t009_generalization.md`.
- **E042 / T010–T011:** cierre local `submissions/final_primary.csv` y `submissions/final_robust.csv`; `artifacts/final-v1/manifest.json` fija modelo, datos, versión y métricas de selección. Ambos reproducen T004 byte a byte, 20 lotes válidos. No se justifica tercer candidato. `reports/final_technical_report.md`, `reports/jury_questions.md`, `reports/competitive_reproduction.md`; 40 pruebas aprobadas. Sin envío, sin commit ni push.
- **Cierre de E035–E039 · 2026-12-03 15:27 −05:00:** nueve folds finalizados en `experiments/competitive-v2/` (~1 015 s acumulados por fold), consolidados en `experiments/competitive-summary-v2/`. LOMO v6 31,45 / 32,72 / 343,09 / 32,95, solo diagnóstico; Huber empeora los dos primeros cortes con historia no cronológica. Los cinco MAE de v6 rolling/embargo reproducen T002 a `1e-8`. T004–T011 quedan documentadas con el alcance efectivamente ejecutado; no hay holdout independiente ni score oficial. T001–T003 intactas.

## Congelación experimental T001 — anterior a la confirmación

Configuración `configs/frozen.json`: semilla de modelo 2026, diez semillas de partición, CPU, un punto de hiperparámetros por familia, β=0.25. Selección por J sobre junio y julio, con desempate determinista por nombre, entre anclas, PCC individual/ensemble y reconciliación con la mediana histórica. Agosto confirma el candidato seleccionado; los demás se reportan como comparadores, no para retocar la selección. E005 CC, E006/E007 ablations, E008 intercepto en la última referencia anterior con el mismo scorer y E017 oráculo son diagnósticos no elegibles. E008 no se calcula sin historia suficiente y no usa etiquetas de su propio fold. No tratar LOMO como pronóstico; embargo aparte. Protocolo retrospectivo no prueba que las etiquetas consecutivas estuvieran disponibles ex ante.

## Registro de experimentos T001 — 2026-12-03, Perú (−05:00)

Responsable OpenCode · `main`, referencia `35c8c2a` más fuentes locales identificadas por SHA-256. Archivos: `configs/frozen.json`, `src/tadq/`, `scripts/`, `tests/`, entorno fijado, `.gitignore`, `AGENTS.md` y `reports/`. Sin publicación ni envíos.

| ID | Ejecución | Resultado y decisión |
|---|---|---|
| E000–E005 | `experiments/t001-dev.json`, 13:12:52, 124,9 s; confirmación `t001-confirm.json`, 13:14:30, 93,2 s | CatBoost seleccionado por margen mínimo en J; peor que mediana en agosto. CC por umbral queda descartado. |
| E006–E007 | Mismos folds y semillas | Añadir ratios y flags, retirar antigüedad o retirar demografía no mejoró consistentemente el MAE. Diagnóstico, sin cambiar selección. |
| E008 | Mismo scorer en referencias OOT | Intercepto julio→agosto empeoró 33,73→311,95. No adoptado; junio sin referencia anterior suficiente. |
| E013–E015 | `t001-mixture.json`, julio, 5/10/20 bins, tolerancias 0,01/0,03, α fijo 0/0,5/1 y guardarraíl | LP ejecutado con una referencia; sensibilidad y no identificación probadas. No equivale a validación multitemporal; no se promueve. |
| E016–E017 | λ=0/0,5/1 con ancla y oráculo diagnóstico | La composición ayuda modestamente si la tasa está bien estimada. Oráculo sólo histórico. |
| E020 | `t001-stress.json`, semilla 2026 y semillas congeladas | Diez escenarios sobre julio; ausencia de campos, categorías nuevas, lotes desiguales por partición, cambios de mezcla, etiquetas y concepto. Evidencia de sensibilidad, no calibración de futuro. |

Transferencia con embargo `t001-embargo.json`, 13:12:36, 108,9 s. Se ejecutó en paralelo después de congelar el protocolo. No alimentó al selector. La tabla y figura de rolling/embargo están en `experiments/t001-rolling-summary/`. Un intento de exportación conjunta falló por faltar el JSON LOMO al momento de lectura; reexportación rolling/embargo exitosa. Las ejecuciones anteriores no se sobrescribieron.

Verificación: 26 pruebas aprobadas (incluidas inferencia sintética, LP degenerado, conservación de tasa, categorías nuevas). Próximo paso: cerrar disponibilidad y validar una regla macro con más cortes genuinos; no optimizar agosto ni octubre. Platt/Beta/isotónica, PACC/EM/HDy/BBSE, mezcla multitemporal completa, adversarial validation, mediana predictiva/minimax y ablación completa permanecen pendientes; no se los presenta como implementados.

2026-12-03 13:16:16 −05:00 · OpenCode · T001, protocolo LOMO completado (272,4 s). `t001-lomo.json` y exportación conjunta `experiments/t001-full-summary/` verificados. No se selecciona ni se puntúa generalización cronológica con LOMO.

## T002 — inicio, 2026-12-03 13:32 −05:00

OpenCode · `main`, referencia `35c8c2a`, árbol local de T001 sin commit. Leídos bitácora y AGENTS; T001 queda intacto. Estado IN_PROGRESS. Archivos previstos: `configs/t002.json`, `src/tadq/research/regime.py`, `scripts/run_t002.py`, pruebas nuevas, `reports/t002.md` y salidas inéditas en `experiments/t002/`. No se optimizarán árboles. Toda comparación en los cuatro meses es exploratoria. Reglas antes de ejecutar: C=1, particiones T001, mediana/última/50:50, sin elegir bandas con agosto; oráculo y ajustes contemporáneos solo diagnósticos. Las tasas finales para septiembre no se calculan.

T002, incidencias: los intentos inicial y `v2` agotaron 800 iteraciones L-BFGS-B al ajustar el fold de julio; se abortaron sin resultados definitivos. `v2` además separó la calibración del pool de remuestreo en el control sintético. `v3` cambia únicamente el solver a trust-region Newton con producto Hessiano-vector analítico y verificación de gradiente medio máximo ≤1e−7. Los parámetros del experimento y las reglas de selección no se ajustaron mirando agosto. Se verificaron SHA-256 de configuración y módulos originales de T001 contra los registrados en su benchmark: sin cambios.

T002, control de comparabilidad: `v3` terminó en 170,2 s y se conserva. Sus cosenos directo vs. compartido no son interpretables como efecto de régimen: las dos optimizaciones diferían incluso al haber un solo mes, donde ambos modelos deberían coincidir. `v4` vuelve a evaluar con el mismo solver y tolerancia para los dos brazos de E024/E028; no cambia pérdidas, datos, semillas ni reglas de tasa. No se reutilizan los cosenos de `v3` como evidencia.

T002, resultado macro: compartido + mediana de interceptos MAE 16,99/343,99/32,95 (media 131,31); mediana uniforme media 135,95. La composición con tasa oráculo solo aporta 1–2 clientes/lote vs. uniforme; no se adopta el residual adicional. En deciles se ajustó mejor un factor multiplicativo que uno aditivo/logístico, pero no en todos los perfiles. En E027, con X idéntica, las tasas reales sintéticas fueron 12,50/18,67/28,14% y PACC mantuvo 20,00%. PACC, HDy, EM y LP quedan diagnósticos. E023–E028 documentados en `reports/t002.md`; 30 pruebas aprobadas. Próximo paso: revisar disponibilidad ex ante y conseguir evidencia de cortes nuevos antes de congelar una regla para envío.

2026-12-03 13:44 −05:00 · OpenCode · T002 `v4` completado (294,6 s) en `experiments/t002/e023-e028-v4/`; tablas en `experiments/t002/summary/`. Confirmada igualdad cuando solo hay un mes de ajuste y ausencia de mejora material bajo oráculo entre los dos scorers. Sin entrenar árboles, puntuar prueba, incorporar fuentes externas ni generar envíos. REVIEW para revisión conjunta; ningún modelo promovido automáticamente.

## T003 — July Shock Forensic Audit, 2026-12-03 13:51 −05:00
OpenCode · `main` `35c8c2a` · IN_PROGRESS. Leídos AGENTS, T001/T002 y diccionario completo. Se conserva el bloqueo paralelo de disponibilidad ex ante. Nuevos archivos `scripts/*t003*`, `tests/test_forensics.py`, `reports/t003_july_forensics.md`, `experiments/t003/`. Reusar agregados T002 sin recalibrar selección; medir composición, drift y firmas alternativas. Septiembre solo se usa como cartera no etiquetada para drift. No submissions.

2026-12-03 14:00 −05:00 · OpenCode · T003 forense REVIEW. E029 integridad/drift (semilla 2026, 7 pares, 3 ablaciones); E030 segmentación y mecanismos (scorer entrenado en mayo, LOSO retrospectivo); E031 contrafactual/celdas/density ratios (cross-fit 2 y caps 3/10); E032 verificación de MAE, señales y stress (semillas T001/T002); E033 contexto macro público, sin uso predictivo. Diferencia junio→julio 10,187 pp; contribución simétrica de composición 0,03–0,19 pp según método; AUC adversarial reducido 0,526; MAE julio reproducido independientemente 343,99, igual a cota. Las nuevas señales no dieron mejora estable. Correcciones H4: Powell alcanzó máximo de evaluaciones en logística de dos parámetros; se preservaron segmentos, descomposición y figuras y se reejecutó solo enlaces con gradiente analítico. H9: primera ejecución falló por rutas `\\` en claves SHA del JSON T002; normalizadas y reejecución completa en `predictive-v2`. 37 pruebas aprobadas. Informe y matriz completos; bloqueo de fuentes permanece: pedir ventanas reales, deduplicación, fecha valor/publicación RCC y cortes inéditos. Sin modificaciones a T001/T002, predicción oficial o envío.

## Infraestructura AWS para el gerente comercial · 2026-12-05
Inicio en main (d5fadf9). Git y bitácora revisados. README con cambios previos que se conservarán. La verificación inicial de STS devuelve NoCredentials. Preparar infraestructura y flujos en rutas nuevas, demostrar con datos sintéticos y mantener intactos resultados y materiales oficiales. Sin envíos a Kaggle.
- Infraestructura declarada en Serverless.yml. Panel, IAM por tenant, simulador y persistencia operativa integrados. Feature Store histórico con Athena y flujo SageMaker por trabajos. Model Monitor condicionado a elegibilidad de la cuenta y alternativa de Processing con cohorte completa. Paquete compilado y validado con cfn-lint, 28 pruebas históricas seleccionadas, 400 casos exhaustivos de asignación y 68 000 registros sintéticos para ML. Panel comprobado con servicios simulados. Se eliminaron comentarios de código Python con equivalencia de AST. Pendientes la región y el ID de la EC2 de destino, la validación de su rol y el ZIP. El perfil local autenticado correspondía a otro destino. Sin escrituras en AWS ni envíos a Kaggle.

## Panel comercial React · 2026-12-05
Inicio en main (6878edf), Git limpio y bitácora revisada. Nueva interfaz Vite, React, TypeScript y Tailwind desde referencias visuales, entrada de demostración, datos sintéticos y guía nueva desde la consola EC2 con Session Manager. SageMaker se mantiene en AWS. Sin despliegue ni push.
- Cierre local. Portada original generada con ImageGen y panel de demostración React en infra/dashboard. Entrada directa, filtros de demanda, cambio de organización, aforo simulado y asignaciones calculadas sobre datos sintéticos. Build reproducido desde el lockfile, flujo Chromium a 1440, 390 y 320 px con CSP, 512 combinaciones de asignación, publicación simulada de ambos modos y empaquetado de Serverless correctos. README_EC2.md documenta Session Manager. Sin escrituras en AWS ni push.

## Marca y contexto de BLB · 2026-12-05
Git y bitácora revisados. Actualizar marca visible y documentar reto, producto y arquitectura, conservando identificadores de infraestructura y resultados previos.

## Guía de despliegue Cloud9 Ubuntu 22.04 · 2026-12-05
Git y bitácora revisados. Documentar clonación desde GitHub, preparación en la EC2, identidad AWS, despliegue y verificación, sin escrituras en AWS ni push.

## Explorador de sedes BLB · 2026-12-05
Git y bitácora revisados. Nuevo mapa editable de demostración con React Flow, navegación por sede y métricas sintéticas. Sin despliegue.
- Build y verificacion local en Chromium de acceso, detalle, edicion de sedes y creacion y eliminacion de conexiones.

## Refinamiento del mapa BLB · 2026-12-05
Git y bitácora revisados. Un solo banco, contraste claro, enlaces radiales y movimiento directo de sedes.

## Entrada y fuerzas del mapa BLB · 2026-12-05
Git y bitácora revisados. Entrada blanca con carga, fuerzas de enlace y colisión en el grafo, nodos y conexiones más visibles.
- Verificado en Chromium a 1440 y 390 px que la entrada es blanca, la carga precede al mapa, el arrastre empuja nodos cercanos y el detalle sigue abriendo. Build correcto.

## Fondo y alcance de arrastre BLB · 2026-12-05
Git y bitácora revisados. Fijar el lienzo claro incluso con preferencia oscura y limitar el alcance del arrastre.

## BLB sin ticketería y modelo de producción · 2026-12-05
Git y bitácora revisados. Retirar recursos de tickets, integrar el modelo congelado del repo en SageMaker, validar, y publicar código en GitHub por autorización expresa. Insumos privados fuera de Git y sin envíos a Kaggle.
- Validado el paquete CloudFormation con cfn-lint, build React, aforo manual y flujo de ML con 68.248 filas sintéticas y el candidato congelado activo. Se agregó validación y despliegue condicionado a OIDC en GitHub Actions. Los cinco archivos oficiales quedan pendientes en el S3 privado.

## Guía de redeploy y carga privada · 2026-12-05
Git y bitácora revisados. Consolidar en README_EC2.md los pasos para actualizar un stack existente, subir los cinco insumos a S3, ejecutar y verificar SageMaker y publicar el agregado.

## Identidad Executive Banking · 2026-12-05
Git y bitácora revisados. Aplicar la paleta, tipografía y estados al frontend BLB.

## Transiciones del panel ejecutivo · 2026-12-05
Git y bitácora revisados. Ajustar el detalle según referencia y animar ida y vuelta al mapa.

## Retirar Cognito · 2026-12-05
Git y bitácora revisados. Preparar integración JWT externa manteniendo autorización por organización y retiro seguro de Cognito.

## Distribución local de cartera · 2026-12-05
Git y bitácora revisados. Inspeccionar ZIP privado y asignar clientes a diez sedes sin modificar insumos oficiales ni subir a AWS.
- Verificados 68.248 registros únicos, diez sedes y entre 6.824 y 6.825 clientes por sede. Asignación sintética en un CSV local excluido de Git.

## SageMaker por sede · 2026-12-05
Git y bitácora revisados. Cargar nueva corrida privada con mapa separado y agregar por sede solo después de la inferencia.
- SageMaker Processing completó la corrida por sede en la cuenta de destino autorizada. Verificados 68.248 registros, diez sedes y 13.524 desembolsos estimados; el total coincide con la suma de los veinte lotes. Insumos y resultados en S3 privado.

## Comandos de redeploy con JWT · 2026-12-05
Git y bitácora revisados. Actualizar la guía EC2 con comandos para redeploy, comprobación de JWT y retiro del pool anterior.

## Presentacion de SageMaker
Git y bitacora revisados. Publicar solo agregados de la simulacion por sede y documentar endpoints.
- Publicados y verificados sin credenciales por CloudFront el JSON y el CSV agregados. Las cinco rutas operativas conservan JWT.

## Republicar frontend publico
Git y bitacora revisados. Publicar el frontend local en CloudFront y comprobar el estado del stack y los agregados.
- El destino cambio a Amplify Hosting. Build de Vite y ZIP verificados con los agregados publicos. La publicacion en Amplify requiere renovar la sesion AWS local.
- Frontend y agregados publicados en Amplify Hosting en la cuenta autorizada. Validados el HTML, el JS, el CSS, el JSON y el CSV sin credenciales.

## Despliegue automatico en Amplify
Git y bitacora revisados. Automatizar publicacion de frontend en main mediante GitHub Actions y OIDC.

## Contrato publico de SageMaker
Git y bitacora revisados. Documentar las dos rutas publicas de agregados para consumo desde la API.

## Guia exclusiva de consumo de SageMaker
Git y bitacora revisados. Documentar el consumo directo de los agregados publicos y verificar las respuestas.

## Portada BLB
Git y bitacora revisados. Agregar una seccion Quienes somos y una red decorativa a la portada de la demo.

## Publicar portada en Amplify
Git y bitacora revisados. Publicar la portada actual y conservar los agregados de SageMaker.
- Portada publicada mediante carga directa en Amplify. Verificados el JavaScript publico con la red y la seccion de equipo, el JSON y el CSV de SageMaker.

## Integrar frontend remoto y publicar
Git y bitacora revisados. Integrar main con la portada local y publicar en Amplify.
- Integrado main ae144ea con la portada local. Resuelto el conflicto en App.tsx conservando el login remoto y la seccion de equipo. Publicacion directa en Amplify verificada con los agregados de SageMaker.

## Reproduccion en README principal
Git y bitacora revisados. Documentar el monolito de EC2, SageMaker y Amplify.
