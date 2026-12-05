# BLB · Branch Load Balancer

Lee el [contexto del proyecto](README_BLB.md) para conocer el reto original, la estrategia de modelado y cómo se conecta con la planificación de sedes.

El panel permite al gerente consultar demanda estimada de crédito, comparar el aforo de sus sedes y calcular una propuesta de reparto de personal. El frontend en React, TypeScript y Tailwind abre una demostración con datos sintéticos mediante el botón **Entrar**. El entrenamiento y la puntuación individual se ejecutan en SageMaker. Para consultar datos reales está disponible el panel operativo con Cognito, que recibe únicamente un resumen aprobado para la organización autenticada. La estimación describe propensión a tomar un crédito, sin emitir decisiones crediticias.

## Arquitectura y stack

| Flujo | Servicios y responsabilidad |
| --- | --- |
| Panel | Vite, React, TypeScript y Tailwind en un bucket privado de S3. CloudFront sirve HTTPS mediante Origin Access Control. |
| Identidad | Cognito con usuarios administrados, MFA TOTP y OAuth con PKCE. API Gateway valida el JWT. Lambda usa el atributo inmutable `custom:tenant_id` como organización y asume un rol de DynamoDB limitado a su partición. Una organización puede operar varias sedes. |
| Personal | Lambda resuelve el problema de asignación con el algoritmo húngaro, cupos por sede y costos explícitos. DynamoDB guarda la última ocupación y el historial de propuestas con recuperación a un punto en el tiempo. |
| ML | S3 privado y versionado para insumos y artefactos. ECR privado para la imagen. SageMaker Processing ejecuta EBM + RFF con mediana acotada sobre la cartera completa. Selección por MAE de conteos. |
| Distribución | SageMaker Processing compara la cohorte completa contra la referencia histórica y guarda un reporte agregado por corrida. |
| Historial de variables | Feature Store offline en S3 e Iceberg, catálogo Glue y Athena para consultas point in time. |
| Despliegue | Una EC2 existente ejecuta AWS CLI, Node.js, Python y Serverless Framework desde Session Manager. Toda la infraestructura declarativa está en `Serverless.yml`. |

## Desplegar desde la EC2

Sigue la [guía de despliegue por Session Manager](README_EC2.md) para abrir la terminal en el navegador, clonar el repo, publicar el sitio y preparar SageMaker.

## Probar el panel en local

Ejecuta estos comandos desde la raíz del repositorio con Node.js 22.12 o posterior.

```bash
npm --prefix infra/dashboard ci
npm --prefix infra/dashboard run dev
```

Abre la URL que imprime Vite. **Entrar** muestra una animaci?n breve de carga antes de abrir el mapa. Selecciona una sede para consultar su demanda, aforo y vacantes. Al arrastrarla, las conexiones atraen a sus vecinos y la colisi?n separa las sedes cercanas. **Editar grafo** permite agregar, renombrar y quitar sedes, as? como conectar nodos y quitar conexiones. Los cambios son sint?ticos y se reinician al salir del mapa o recargar. [React Flow](https://reactflow.dev/learn) ? [D3 Force](https://d3js.org/d3-force/simulation)

<details>
<summary>Ilustración de la portada anterior</summary>

El [recurso WebP](infra/dashboard/src/branch-hero.webp) se generó con ImageGen. Este fue el prompt.

> Use case: stylized-concept. Generate a wide 3:2 hero artwork for a premium Latin American bank operations dashboard, original brand-neutral modern financial editorial. A photorealistic sculptural model of a contemporary glass bank branch, three stacked cyan and ice-blue glass volumes on a dark navy architectural plinth, photographed from a modest orbital isometric perspective. On the right half, luminous teal light travels around the building in a thin continuous elliptical orbital line. Architectural object placed at x=69%, center vertically, ample very dark ink navy on the left for HTML typography. At the far right abstract dotted grid and cyan halo, premium sleek banking campaign finish, convincing shadows and reflections, dark navy (#07162d) background, strong electric cyan glow, subtle steel blue, avoid heavy noise. No text, lettering, charts with labels, typography, logos or watermark. Object clear in crop. Full bleed rectangular artwork.

</details>

## Panel operativo con Cognito

Para habilitar el panel que lee la API privada, agrega `--frontend authenticated` a `deploy` o `publish`. Publica la demo y el panel autenticado en stages distintos si necesitas ambos disponibles al mismo tiempo.

Crea el primer gerente con los permisos de administrador de Cognito. En **Cognito → User pools**, abre el pool del stage y entra en **Users → Create user**. Ingresa el usuario y correo corporativo, selecciona envío de invitación y fija el atributo `custom:tenant_id` al crearlo. Usa un identificador de organización como `banco-demo`. Si la consola carece del campo para atributos personalizados, usa el CLI. La contraseña temporal se entrega por Cognito. Accede a `DashboardUrl` y configura el segundo factor con una app de autenticación.

```bash
export DT_POOL=us-east-1_REEMPLAZAR
export DT_TENANT=banco-demo
export DT_EMAIL=gerencia@example.com
aws cognito-idp admin-create-user --user-pool-id "$DT_POOL" \
  --username "$DT_EMAIL" --desired-delivery-mediums EMAIL --user-attributes \
  "Name=email,Value=$DT_EMAIL" "Name=custom:tenant_id,Value=$DT_TENANT" \
  --query 'User.UserStatus' --output text
```

En el panel crea dos sedes, registra el aforo manualmente y calcula una asignación. Para comprobar aislamiento, crea un segundo usuario con otro tenant e inicia sesión en una ventana privada. Las sedes, propuestas y resumen del primer tenant deben quedar fuera de su vista.

## Modelo, cartera y monitoreo

BLB usa **EBM + RFF con mediana acotada**, seleccionado por MAE de conteos. Carga los cuatro CSV del reto y el diccionario Excel en el bucket privado que CloudFormation publica como `DataBucket`, bajo `ml/<MlTenant>/input/<dataset>/`. [Carga y corrida del modelo desde EC2](infra/ml/README.md)

SageMaker Processing ajusta el modelo con el histórico y ejecuta la inferencia sobre toda la cartera en un mismo trabajo. La corrección RFF usa la distribución de la cartera completa. Cada corrida conserva su modelo y resultados en un prefijo nuevo. El informe de deriva usa los mismos insumos y el panel autenticado recibe el resumen agregado tras revisión. Feature Store queda disponible para consultas históricas.

## Consultas históricas

La plantilla crea un grupo de ejemplo con `balance`, `utilization` y `obligations`. Antes de cargar datos bancarios, revisa el diccionario del reto, aprueba las variables y versiona el grupo si cambia el esquema. Usa un pseudónimo de cliente estable dentro del tenant. El CSV de ingestión requiere el encabezado `entity,eventtime,availableat,balance,utilization,obligations`. `eventtime` representa el momento del hecho y `availableat` el momento en que el banco pudo usar la información.

```bash
python3.12 infra/features/feature_store.py --region "$AWS_REGION" --stage "$DT_STAGE" --tenant "$DT_TENANT" \
  ingest /ruta/privada/features.csv
python3.12 infra/features/feature_store.py --region "$AWS_REGION" --stage "$DT_STAGE" --tenant "$DT_TENANT" \
  query --as-of 2026-12-03T15:00:00Z --mode serving
```

Busca el ID devuelto en **Athena → Recent queries**. El modo `serving` también exige que el registro haya llegado a Feature Store antes del corte. Para una reconstrucción histórica cargada posteriormente, `--mode backfill` usa la disponibilidad documentada en origen. El resultado queda en S3 con vencimiento para archivos de consulta. Une las observaciones a sus respectivos cortes y etiquetas históricas aprobadas en el proceso de preparación de ML. Los gerentes acceden al panel y el acceso a Athena y S3 se reserva al rol de datos. Para tenants de bancos independientes, usa stacks o cuentas dedicadas para aislar también los roles de analítica y entrenamiento. [Consultas históricas con Feature Store](https://docs.aws.amazon.com/sagemaker/latest/dg/feature-store-create-a-dataset.html)

## Disponibilidad y costos

- S3 estándar y DynamoDB son regionales y redundantes entre zonas. El stack conserva los buckets con datos y la tabla operativa al eliminar el despliegue. Para un requisito de recuperación entre regiones define primero RPO y RTO y luego configura replicación y pruebas de restauración. Define una política de vencimiento para los datos bancarios y su historial de versiones.
- El cómputo de ML se ejecuta por trabajo y termina al acabar. Feature Store usa solo el almacén offline. DynamoDB opera bajo demanda y Athena limita el escaneo por consulta. Revisa cuotas de instancias de SageMaker, presupuestos y alertas en la cuenta de destino antes de correr la cohorte completa. Tras publicar, la EC2 solo es necesaria para nuevos despliegues u operaciones.
- La asignación aplica costos de traslado y cupos operativos facilitados por el gerente. La propuesta requiere confirmación operativa antes de mover personal. El aforo depende de la última observación y el panel muestra cuándo se registró.

El [despliegue anterior de investigación en EC2](DEPLOY_EC2.md) y los resultados históricos quedan disponibles en sus rutas originales.
