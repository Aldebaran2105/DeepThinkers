# BLB API — despliegue privado por SSM

## Estado y límites de acceso

- Cuenta confirmada: `811776156524`; región `us-east-1`, AZ `us-east-1b`.
- EC2: `i-02896ac4c8741831d`, `t3a.large`, Ubuntu Server 22.04 Canonical `ami-055190852d0d98467`, root EBS gp3 cifrado de 30 GiB.
- IMDSv2 obligatorio; perfil dedicado `BLBApiInstanceProfile`; sin key pair/SSH.
- Security Group `sg-02d4f18b8eae8326e`: ingress público TCP 80/443 (`0.0.0.0/0`) habilitado temporalmente para hackathon; egress TCP 80/443. Sin SSH.
- IPv4 pública actual: `54.91.251.46`. API/Nginx son públicos por HTTPS; PostgreSQL y Neo4j permanecen en red interna de Docker sin puertos publicados.
- Certificado TLS público Let’s Encrypt con SAN IP. Los certificados IP usan perfil short-lived y vencen en ~160 horas; Certbot snap instala el timer de renovación. Nginx usa `/etc/letsencrypt/live/54.91.251.46/`; deploy hook recarga Nginx al renovar. `certbot renew --dry-run` pasó el 2026-12-05. La IP debe permanecer igual para el certificado y renovación HTTP-01.
- CORS está configurado como `*` sin credenciales cross-origin. Auth sigue habilitada y endpoints protegidos requieren bearer JWT. Refresh/logout por cookie rechazan wildcard; configurar los origins exactos antes de usar sesión cookie desde navegador.

### Sede piloto visual

`BLB_PILOT_BRANCH_CODE` acepta un único código exacto del catálogo de `GET /api/v1/branches`. En blanco deja el panel visual deshabilitado. Las lecturas operativas agregadas están disponibles en todas las sedes con telemetría; el piloto no altera el simulador ni publica imágenes. No incluir capturas de clientes en el repositorio o en el hosting sin aprobación.

## Acceso público temporal

- API base: `https://54.91.251.46/api/v1`
- Swagger UI: `https://54.91.251.46/docs`
- OpenAPI: `https://54.91.251.46/openapi.json`
- Ready check: `https://54.91.251.46/health/ready`
- HTTP redirige a HTTPS.
- Verificación externa 2026-12-05: TLS válido, Swagger/OpenAPI 200, health 200, dashboard sin token 401, CORS wildcard sin `Access-Control-Allow-Credentials`; smoke por API pública comprobó login, dashboard, grafo, simulación de colas y optimización. Las bases no publican puertos.

## Acceso privado alternativo de desarrollo

Instalar el Session Manager plugin oficial de AWS en el cliente. Con AWS CLI autenticado en la cuenta indicada:

```sh
aws ssm start-session --region us-east-1 \
  --target i-02896ac4c8741831d \
  --document-name AWS-StartPortForwardingSession \
  --parameters '{"portNumber":["8080"],"localPortNumber":["18080"]}'
```

Mientras esa sesión permanezca abierta:

- API base: `http://localhost:18080/api/v1`
- OpenAPI: `http://localhost:18080/openapi.json`
- Swagger UI: `http://localhost:18080/docs`
- Ready check: `http://localhost:18080/health/ready`

El túnel sigue disponible como alternativa. No compartir un token bearer en logs.

## Administrador de demo

- Usuario: `admin@blb-demo.com`.
- La contraseña se genera en la EC2 al desplegar y se guarda en AWS Secrets Manager con nombre `blb/deployment/initial-admin-password`. Recuperarla únicamente mediante un canal AWS autorizado. No está en el repositorio ni en logs.
- La contraseña de Postgres, Neo4j, `SECRET_KEY` y `SENSOR_API_KEY` se crean en `/opt/blb/api-MVP/.env` en la instancia, con permisos de archivo restrictivos.

## Operación y costes

Compose administra API, Nginx, PostgreSQL, Neo4j y un único simulador continuo; los datos de DB se guardan en volúmenes. El simulador genera solo datos sintéticos `MOCK` y conserva 24 horas de series.

Verificación del 2026-12-05: despliegue SSM completado; `docker compose ps` mostró API, Nginx, PostgreSQL, Neo4j y exactamente un simulador (API/PostgreSQL/Neo4j healthy). `nginx -t` pasó. El smoke autenticado pasó **45 pruebas**, health, login, dashboard, grafo, series occupancy/queues, endpoints unavailable, recomendación/optimización sintética y telemetría; confirmó que el historial avanzó. En una muestra, el dashboard reportó 10 agencias MOCK, ocupación física 165, Kalman 169.73 personas y 171 tickets. La captura y los conteos son sintéticos y variables. No equivale a validación de YOLO real ni ahorro observado.

La copia de seguridad PostgreSQL local se puede crear en `/opt/blb/backups` con `sudo /opt/blb/api-MVP/infra/ec2/backup.sh` (retención local de 14 días; EBS está cifrado). Aún no hay copia externa ni restauración probada; no tratar el disco local como respaldo ante pérdida de instancia.

Estimación indicativa a 730 h/mes: alrededor de **US$61–70/mes** antes de impuestos y transferencia (EC2 On-Demand, 30 GiB gp3, IPv4 pública de egress y un secreto de Secrets Manager). No incluye tráfico saliente. Verificar precios vigentes en AWS Cost Explorer; detener la instancia cuando no se use reduce el cómputo, pero conserva el EBS y el secreto.

Detener/reanudar:

```sh
aws ec2 stop-instances --region us-east-1 --instance-ids i-02896ac4c8741831d
aws ec2 start-instances --region us-east-1 --instance-ids i-02896ac4c8741831d
```

Para eliminar completamente, primero respaldar lo necesario; después terminar `i-02896ac4c8741831d`, esperar a `terminated`, borrar `sg-02d4f18b8eae8326e`, retirar el rol de su instance profile y eliminar `BLBApiInstanceProfile`/`BLBApiEc2Role`, y eliminar `blb/deployment/initial-admin-password` según la política de retención aprobada. El volumen root tiene `DeleteOnTermination=true`.

No se desplegaron balanceador, NAT Gateway, RDS ni endpoints de SageMaker. El bucket S3 de staging es temporal y debe eliminarse al completar la transferencia.
