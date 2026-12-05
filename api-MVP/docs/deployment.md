# Despliegue (no ejecutado)

No se creó infraestructura AWS. Terraform requiere `vpc_id`, subnet, dominio y revisión humana. La EC2 objetivo es Ubuntu 24.04 x86_64 `t3a.large`, root EBS gp3 cifrado de 30 GiB, IMDSv2, SSM e IAM `sagemaker:InvokeEndpoint` limitado al ARN que proporcione el integrante SageMaker. Puertos 5432/7687 nunca se abren; SSH queda cerrado si no se proporciona allowlist CIDR. Terraform rechaza `0.0.0.0/0` en ingress de API.

1. Preparar backend state de Terraform cifrado/bloqueado y revisar `terraform fmt`, `init`, `validate`, `plan`; no ejecutar `apply` sin autorización.
2. Configurar DNS del origen y security group solo para CloudFront origin-facing CIDRs o red/VPN aprobada. HTTPS requiere certificado válido para el hostname. Nginx prod monta `infra/nginx/certs/fullchain.pem` y `privkey.pem`; distribuirlos por canal seguro fuera de Git. Certbot/ACM y renovación quedan a cargo de la operación elegida.
3. Instalar Docker con bootstrap/cloud-init. Copiar release en `/opt/oportunia`, crear `.env` con permisos 600 desde almacén seguro, dominio/CORS de producción, `COOKIE_SECURE=true`, secretos fuertes y endpoint/región SageMaker; no subir `.env`.
4. Revisar Compose resource caps y espacio persistente; `infra/ec2/deploy.sh` ejecuta build/up. Probar `/health/ready`, `/docs`, migración, backup/restore y flujo de auth antes de anunciar servicio.
5. Programar `backup.sh` y configurar adicionalmente copia externa cifrada, retención, alarmas de disco/memoria y prueba periódica de restore. El script local por sí solo no es DR.

Para CloudFront, el desarrollador frontend crea origin HTTPS hacia API, behavior `/api/*`, cache disabled, y forward de `Authorization`, `Origin`, cookies y `Set-Cookie`. No cachear respuestas autenticadas. Acordar allowlist/CORS y dominio del origen. SageMaker usa IAM role de instancia; no generar ni copiar Access Keys.
