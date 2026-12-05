# BLB API MVP

Backend modular aislado del frontend y del trabajo de modelos. FastAPI + PostgreSQL como fuente de verdad, Neo4j como proyección de relaciones, Nginx como proxy. Python 3.12.

## Inicio local

1. `cp .env.example .env` (PowerShell: `Copy-Item .env.example .env`). Cambia `SECRET_KEY`, `POSTGRES_PASSWORD`, `NEO4J_PASSWORD` y `SENSOR_API_KEY` por valores aleatorios hexadecimales; `.env` está excluido de Git. Conserva `DATABASE_URL` consistente con las credenciales Postgres.
2. `docker compose up -d --build`.
3. `docker compose exec -e DEMO_ADMIN_PASSWORD='una-frase-larga-y-unica' api python scripts/seed_demo.py`.
4. El servicio `simulator` inicia automáticamente tras el seed; genera 60 ticks históricos sintéticos y continúa cada cinco segundos. No es YOLO real ni un conector Wavetec.
5. Abre `http://localhost:8080/docs`.

`seed_demo.py` requiere contraseña por entorno y no crea credenciales conocidas. Las agencias, empleados, cámaras, cola, relaciones y telemetría de demo son ficticios; no se usan datos del concurso. El endpoint `POST /api/v1/auth/login` entrega access JWT y establece refresh token opaco HttpOnly; para el siguiente refresh/logout, el cliente envía la cookie y un `Origin` permitido.

## Estado de alcance

Implementado: migraciones, PostgreSQL, persistencia y rotación/revocación refresh, Argon2id, roles, mock Wavetec/YOLO con estado latente común, ingestión de telemetría, filtro Kalman para sensores MOCK, simulación continua SimPy/colas, recomendaciones OR-Tools simuladas con aprobación humana, seed idempotente y sincronización Neo4j, endpoints analytics y Docker Compose.

Pendiente explícito: validación con datos medidos de agencia, predicción SageMaker (no endpoint configurado), ahorro financiero real, protocolo oficial Wavetec, inferencia YOLO real y fotos autorizadas. Los mocks se etiquetan `MOCK`/simulated y no son mediciones. No se almacenan imágenes ni biometría. La EC2 desplegada solo se administra por SSM; no hay dominio/HTTPS ni ingress público, por lo que frontend remoto aún no puede consumirla.

## Compose, datos y persistencia

- Postgres y Neo4j no publican puertos. Nginx expone solo `HTTP_PORT` (por defecto 8080) para desarrollo.
- Migraciones corren al iniciar API. `alembic upgrade head` puede repetirse.
- Volúmenes persistentes locales. Backups locales en EBS no equivalen a recuperación ante pérdida de instancia; configura y prueba backup externo cifrado antes de producción.
- Límites iniciales: API 768 MiB, Postgres 1 GiB, Neo4j 2 GiB, Nginx 128 MiB. No desplegar worker ni YOLO en la t3a.large.
- En Compose se ejecuta un único simulador; PostgreSQL advisory lock bloquea duplicados y conserva 24 h de datos sintéticos.

## Pruebas

Ejecuta `docker compose --profile test run --rm test` para la suite aislada en Python 3.12; `ruff check app tests scripts` para estilo. Para pruebas integradas, los servicios PostgreSQL y Neo4j deben estar saludables.

## Producción

La EC2 `blb-api-mvp` en `us-east-1` se administra por SSM. El Security Group no permite ingreso público; el acceso temporal de validación es un túnel SSM local. No hay dominio ni HTTPS público; no habilitar ingress hasta configurar hostname/certificado, origin CORS autorizado y revisión del responsable CloudFront. Secretos runtime y contraseña admin inicial están fuera del repo. SageMaker permanece `unavailable` y no se transfirieron datos del concurso.
