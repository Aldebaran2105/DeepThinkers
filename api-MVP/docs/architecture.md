# Arquitectura MVP

```text
React/CloudFront (otro integrante) -- HTTPS /api/* --> Nginx --> FastAPI modular
                                                            |--> PostgreSQL (fuente de verdad)
                                                            |--> Neo4j (proyección de relaciones)
                                                            |--> SageMaker Runtime (IAM role, pendiente endpoint)
```

- PostgreSQL almacena cuentas, agencias, estado operativo, eventos y auditoría. UUIDs PostgreSQL se reutilizan en Neo4j. `sync_graph` es idempotente mediante `MERGE`; la autoridad siempre es Postgres. Postgres/Neo4j están solo en la red privada Docker; API usa además la red de salida para SageMaker y Nginx.
- La composición actual es un monolito modular. No hay microservicios, Redis, broker, worker ni WebSocket.
- `TelemetryEvent` conserva payloads numéricos JSON y provenance. Nunca recibe frames. Los canales YOLO/Wavetec requieren `X-Sensor-Key` distinto del JWT de usuarios.
- La medida YOLO de ocupación física no se combina por promedio con tickets Wavetec. `/occupancy/{id}` reporta que el estimador está pendiente, exponiendo por separado valores crudos en status/eventos.
- Simulaciones y fixtures declaran `source=simulated`. El dashboard no calcula ahorros monetarios.
- Access token JWT dura 15 min; refresh opaco de 256 bits se conserva solo como SHA-256, rota por uso y puede revocarse. Cookie `HttpOnly`, `Secure` en producción; `/refresh` y `/logout` exigen Origin permitido. No hay registro público.
- Rate limit de login en Nginx: 5 solicitudes/minuto por dirección con burst pequeño. Complementar en CloudFront/WAF si exposición crece. Nginx access log excluye query/body; aplicación registra logs JSON sin payloads/token.

## Memoria objetivo EC2

Compose limita API 768 MiB, PostgreSQL 1 GiB, Neo4j 2 GiB, Nginx 128 MiB (total límites 3.9 GiB), dejando margen en 8 GiB para Ubuntu/cache. No ejecutar YOLO ni entrenamiento en EC2. Ajustar heap/page cache tras medir carga real.
