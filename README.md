# DeepThinkers · Operación comercial del banco

El panel permite al gerente consultar demanda estimada de crédito, comparar el aforo de sus sedes y calcular una propuesta de reparto de personal. El entrenamiento y la puntuación individual se ejecutan en SageMaker. El panel recibe únicamente un resumen aprobado para la organización autenticada. La estimación describe propensión a tomar un crédito, sin emitir decisiones crediticias.

## Arquitectura y stack

| Flujo | Servicios y responsabilidad |
| --- | --- |
| Panel | HTML, CSS y JavaScript en un bucket privado de S3. CloudFront sirve HTTPS mediante Origin Access Control. |
| Identidad | Cognito con usuarios administrados, MFA TOTP y OAuth con PKCE. API Gateway valida el JWT. Lambda usa el atributo inmutable `custom:tenant_id` como organización y asume un rol de DynamoDB limitado a su partición. Una organización puede operar varias sedes. |
| Personal | Lambda resuelve el problema de asignación con el algoritmo húngaro, cupos por sede y costos explícitos. DynamoDB guarda la última ocupación y el historial de propuestas con recuperación a un punto en el tiempo. |
| Ticketería | La simulación publica una observación en EventBridge. Step Functions ejecuta Lambda para aplicar observaciones en orden, con reintentos y cola de fallos. Secrets Manager guarda el modo operativo. |
| ML | S3 privado y versionado para insumos y artefactos. ECR privado para la imagen. SageMaker Training, Automatic Model Tuning y Batch Transform para inferencia por lotes. Selección por MAE de conteos con cortes temporales. |
| Distribución | Model Monitor para cuentas habilitadas. SageMaker Processing compara toda la cohorte contra la referencia histórica como alternativa para cuentas nuevas. |
| Historial de variables | Feature Store offline en S3 e Iceberg, catálogo Glue y Athena para consultas point in time. |
| Despliegue | Una EC2 existente ejecuta AWS CLI, Python y Serverless Framework. Toda la infraestructura declarativa está en `Serverless.yml`. |

## Desplegar desde la EC2

1. En la consola de **IAM**, usa un rol de despliegue aprobado para EC2. En **EC2 → Instances**, selecciona la instancia y entra en **Actions → Security → Modify IAM role** para asociarlo. El rol necesita operar CloudFormation y crear los recursos de la plantilla, incluido `iam:PassRole` solo para los roles delegados. Para conectarte por **Systems Manager → Session Manager**, la instancia también necesita un perfil habilitado para SSM y conectividad saliente hacia sus endpoints. El sitio y el API usan los endpoints administrados, de modo que la EC2 puede operar sin puertos de entrada.
2. En la sesión de la EC2, pasa el código del workspace aprobado a un directorio de trabajo vacío. Puedes transferir un archivo ZIP de **código** mediante un bucket privado. Excluye `.git`, `.env`, datos, modelos y resultados del archivo de código. En Amazon Linux 2023 instala las herramientas y comprueba la identidad. Sustituye la región y el número de cuenta del ejemplo.

   ```bash
   sudo dnf install -y git unzip nodejs22 nodejs22-npm python3.12 python3.12-pip docker
   command -v aws
   command -v npx
   sudo systemctl enable --now docker
   sudo usermod -aG docker "$(id -un)"
   ```

   Vuelve a abrir la sesión para cargar el grupo Docker. Para una EC2 dedicada al despliegue, utiliza la versión de AWS CLI v2 provista por la imagen o instálala con el procedimiento oficial. [Instalar AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)

   Si el equipo transfirió un ZIP de código al bucket de intercambio, descárgalo y extrae en un directorio nuevo. El rol de la EC2 necesita `s3:GetObject` para ese objeto.

   ```bash
   read -rp "Ruta privada del ZIP de código en S3: " DT_CODE_URI
   DT_WORKDIR=$(mktemp -d)
   aws s3 cp "$DT_CODE_URI" "$DT_WORKDIR/code.zip" --only-show-errors
   unzip -q "$DT_WORKDIR/code.zip" -d "$DT_WORKDIR"
   cd "$DT_WORKDIR"
   test -f Serverless.yml
   ```

   ```bash
   export AWS_REGION=us-east-1
   export DT_ACCOUNT=123456789012
   export DT_STAGE=dev
   aws sts get-caller-identity
   python3.12 infra/aws/deploy.py check --region "$AWS_REGION" --account "$DT_ACCOUNT"
   ```

3. Despliega el entorno y publica los archivos del panel. Espera a que CloudFront propague la distribución. Si el stack terminó correctamente y se interrumpió la carga del sitio, repite solo `publish`.

   ```bash
   python3.12 infra/aws/deploy.py deploy --region "$AWS_REGION" --stage "$DT_STAGE" --account "$DT_ACCOUNT" --ml-tenant banco-demo
   python3.12 infra/aws/deploy.py outputs --region "$AWS_REGION" --stage "$DT_STAGE"
   ```

4. Crea el primer gerente con los permisos de administrador de Cognito. En **Cognito → User pools → deepthinkers-dev → Users → Create user**, ingresa el usuario y correo corporativo, selecciona envío de invitación y fija el atributo `custom:tenant_id` al crearlo. Usa un identificador de organización como `banco-demo`. Si la consola carece del campo para atributos personalizados, usa el CLI. La contraseña temporal se entrega por Cognito. Accede a `DashboardUrl` y configura el segundo factor con una app de autenticación.

   ```bash
   export DT_POOL=us-east-1_REEMPLAZAR
   export DT_TENANT=banco-demo
   export DT_EMAIL=gerencia@example.com
   aws cognito-idp admin-create-user --user-pool-id "$DT_POOL" \
     --username "$DT_EMAIL" --desired-delivery-mediums EMAIL --user-attributes \
     "Name=email,Value=$DT_EMAIL" "Name=custom:tenant_id,Value=$DT_TENANT" \
     --query 'User.UserStatus' --output text
   ```

   En el panel crea dos sedes, simula una lectura de aforo y calcula una asignación. Para comprobar aislamiento, crea un segundo usuario con otro tenant e inicia sesión en una ventana privada. Las sedes, propuestas y resumen del primer tenant deben quedar fuera de su vista.

## Modelo, cartera y monitoreo

Al recibir el ZIP, calcula el SHA-256 y consérvalo en `s3://<DataBucket>/intake/<tenant>/<sha256>/original.zip`. Mantén el acceso de esta ruta limitado al operador que revisa el artefacto. Inspecciona contenido y dependencias antes de extraer o cargar serializaciones. Usa `ml/<tenant>/development/` para el histórico homologado, `ml/<tenant>/cohorts/` para la cartera sin identificadores y `ml/<tenant>/artifacts/` para los modelos generados por SageMaker. Conserva una referencia a las versiones y al digest de la imagen de cada corrida.

Sigue el [procedimiento de ML](infra/ml/README.md) para construir y subir la imagen, preparar la referencia histórica, lanzar entrenamiento o tuning, registrar el modelo candidato y puntuar la cartera. La interfaz de SageMaker usa un artefacto `model.tar.gz` con el modelo y su esquema, según el contrato de la imagen. El ZIP existente queda en recepción hasta confirmar su formato, dependencias y cómo reproduce los resultados congelados. Los identificadores, lotes, fechas y orden quedan fuera de las variables del modelo. El histórico temporal y los cortes de bloque se usan para construir el conjunto de desarrollo y medir el MAE de los conteos.

El monitor compara las variables de la cohorte completa de 68 000 clientes con las de la referencia histórica. Comprueba el número exacto con el manifiesto de la cartera. Para cuentas habilitadas, el procedimiento configura el monitor nativo después de crear la línea base. Las cuentas nuevas pueden generar el informe de deriva bajo demanda con SageMaker Processing después de cada cartera. [Disponibilidad de SageMaker Model Monitor](https://docs.aws.amazon.com/sagemaker/latest/dg/model-monitor-availability-change.html)

Si la cuenta admite Model Monitor, deja el monitor diario bajo control del stack después de crear el baseline y ejecutar Batch Transform con captura. Pasa los mismos cuatro parámetros en los despliegues posteriores de ese entorno. La alternativa del procedimiento de ML administra el monitor directamente por API. Escoge una sola vía para la misma captura.

```bash
python3.12 infra/aws/deploy.py deploy --region "$AWS_REGION" --stage "$DT_STAGE" --account "$DT_ACCOUNT" --ml-tenant "$DT_TENANT" \
  --monitor-analyzer "$ANALYZER" --monitor-tenant "$DT_TENANT" \
  --monitor-baseline demand-v1 --monitor-model demand-v1
```

El resultado individual permanece en S3. El rol de SageMaker del stack se limita al prefijo de `--ml-tenant`. Configura un entorno ML separado para otra organización. Para mostrar un conteo esperado en el panel, revisa las métricas y la deriva, crea fuera del repositorio un JSON aprobado con `cohort_size`, `expected_count`, `as_of` en UTC y `model_version`, y publica con un rol que tenga `dynamodb:PutItem` limitado a la clave de ese tenant. El nombre de tabla sale en `OperationsTable`.

```bash
python3.12 -m pip install --user 'boto3>=1.39,<2'
export DT_OPERATIONS_TABLE=REEMPLAZAR
export DT_APPROVED_SUMMARY=/ruta/privada/resumen.json
python3.12 infra/aws/publish_portfolio.py --table "$DT_OPERATIONS_TABLE" --tenant "$DT_TENANT" \
  --region "$AWS_REGION" "$DT_APPROVED_SUMMARY"
```

## Consultas históricas

La plantilla crea un grupo de ejemplo con `balance`, `utilization` y `obligations`. Antes de cargar datos bancarios, revisa el diccionario del ZIP, aprueba las variables y versiona el grupo si cambia el esquema. Usa un pseudónimo de cliente estable dentro del tenant. El CSV de ingestión requiere el encabezado `entity,eventtime,availableat,balance,utilization,obligations`. `eventtime` representa el momento del hecho y `availableat` el momento en que el banco pudo usar la información.

```bash
python3.12 infra/features/feature_store.py --region "$AWS_REGION" --stage "$DT_STAGE" --tenant "$DT_TENANT" \
  ingest /ruta/privada/features.csv
python3.12 infra/features/feature_store.py --region "$AWS_REGION" --stage "$DT_STAGE" --tenant "$DT_TENANT" \
  query --as-of 2026-12-03T15:00:00Z --mode serving
```

Busca el ID devuelto en **Athena → Recent queries**. El modo `serving` también exige que el registro haya llegado a Feature Store antes del corte. Para una reconstrucción histórica cargada posteriormente, `--mode backfill` usa la disponibilidad documentada en origen. El resultado queda en S3 con vencimiento para archivos de consulta. Une las observaciones a sus respectivos cortes y etiquetas históricas aprobadas en el proceso de preparación de ML. Los gerentes acceden al panel y el acceso a Athena y S3 se reserva al rol de datos. Para tenants de bancos independientes, usa stacks o cuentas dedicadas para aislar también los roles de analítica y entrenamiento. [Consultas históricas con Feature Store](https://docs.aws.amazon.com/sagemaker/latest/dg/feature-store-create-a-dataset.html)

## Pasar de simulación a la ticketería real

1. Obtén del proveedor el contrato de consulta o webhook, autenticación, permisos y ejemplos de cambios de aforo. Prueba el adaptador en el entorno de desarrollo.
2. Crea en **Secrets Manager → Store a new secret** un secreto separado para las credenciales del proveedor y limita su lectura al rol del adaptador. Usa el valor de `TicketingEventBusName` como destino y autoriza solo `events:PutEvents` en ese bus, limitado al origen y tipo de detalle especificados.
3. Emite `deepthinkers.ticketing.external` con tipo `OccupancyObserved` y un detalle que incluya `tenant_id`, `branch_id`, `occupancy`, `observed_at` y `event_id`. Haz que el mapeo de sedes a organizaciones se resuelva desde una configuración administrada, usando un ID estable por observación.
4. Edita el secreto `TicketingConfigSecretArn` y guarda `{"mode":"external"}` cuando el conector esté listo. Valida una sede con aforo real. Revisa las ejecuciones fallidas en Step Functions y `TicketingFailureQueueUrl` para los fallos de entrega que agoten reintentos.

## Disponibilidad y costos

- S3 estándar y DynamoDB son regionales y redundantes entre zonas. El stack conserva los buckets con datos y la tabla operativa al eliminar el despliegue. Para un requisito de recuperación entre regiones define primero RPO y RTO y luego configura replicación, copia de secretos y pruebas de restauración. Define una política de vencimiento para los datos bancarios y su historial de versiones.
- El cómputo de ML se ejecuta por trabajo y termina al acabar. Feature Store usa solo el almacén offline. DynamoDB opera bajo demanda y Athena limita el escaneo por consulta. Revisa cuotas de instancias de SageMaker, presupuestos y alertas en la cuenta de destino antes de correr la cohorte completa. Tras publicar, la EC2 solo es necesaria para nuevos despliegues u operaciones.
- La asignación aplica costos de traslado y cupos operativos facilitados por el gerente. La propuesta requiere confirmación operativa antes de mover personal. El aforo depende de la última observación y el panel muestra cuándo llegó.

El [despliegue anterior de investigación en EC2](DEPLOY_EC2.md) y los resultados históricos quedan disponibles en sus rutas originales.
