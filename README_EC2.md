# Desplegar BLB desde Cloud9 Ubuntu 22.04

Tu compañero puede hacer todo desde la terminal web de la EC2. Necesita recibir la **cuenta AWS**, la **región**, el **ID de instancia**, la **rama publicada** y, de ser posible, el **SHA del commit**. El código se descarga desde GitHub. BLB se publica en S3 y CloudFront. El modelo se ejecuta en SageMaker.

Si BLB ya está desplegado, sigue el [redeploy del stack existente](#4-terminal-ec2--redeploy-del-stack-y-del-panel). Luego sigue la [carga de datos y ejecución del modelo](#6-subir-los-archivos-y-ejecutar-sagemaker). Actualizar el sitio y correr el modelo son pasos distintos.

## 1. Consola de AWS · acceso y permisos

1. Inicia sesión en la **cuenta AWS de destino**. Confirma su ID de 12 dígitos en el menú superior. Selecciona la región donde está la instancia.
2. En **Cloud9 → Environments**, abre con **Open IDE** el entorno existente asociado a la EC2 Ubuntu 22.04. Dentro del IDE, abre **Window → New Terminal** si el panel de terminal no está visible. Si solo tienes la EC2, entra por **EC2 → Instances → selecciona la instancia → Connect → Session Manager → Connect**. La terminal se abre en el navegador. Cloud9 está disponible para clientes existentes. La AMI por sí sola no crea un entorno Cloud9. [Cloud9](https://aws.amazon.com/cloud9/getting-started/) · [Conexión por Session Manager](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/connect-with-systems-manager-session-manager.html)
3. Si Session Manager no conecta, revisa **Systems Manager → Managed nodes**. La instancia debe estar encendida y registrada, tener el agente SSM operativo y salida HTTPS a los endpoints necesarios. El operador de consola debe poder iniciar una sesión para esa instancia. El frontend se sirve por CloudFront y el despliegue por esta vía funciona sin abrir el puerto 22.
4. En **EC2 → Instances → selecciona la instancia → Actions → Security → Modify IAM role**, comprueba qué perfil tiene asociado. Si falta, pídele al administrador que asocie el perfil aprobado para el equipo. Si el entorno usa un perfil de Cloud9 para permitir que el IDE conecte, conserva sus permisos de conexión cuando se habiliten los de despliegue. Una EC2 admite un solo perfil asociado. Para SSM, el perfil normalmente incluye `AmazonSSMManagedInstanceCore`. [Configuración del perfil](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-getting-started-instance-profile.html)
5. Si se va a usar el perfil de la instancia y el IDE está inyectando otras credenciales, el propietario del entorno puede desactivar **AWS Cloud9 → Preferences → AWS Settings → Credentials → AWS managed temporary credentials**. Verifica después la identidad en la terminal. [Credenciales de Cloud9](https://docs.aws.amazon.com/cloud9/latest/user-guide/credentials.html)

| Permiso que revisa el administrador | Para qué se usa |
| --- | --- |
| CloudFormation y permisos sobre los servicios de `Serverless.yml` | Crear o actualizar el stack y su bucket de despliegue. Los servicios incluyen IAM, Lambda, API Gateway, S3, CloudFront, Cognito, DynamoDB, ECR, SageMaker, Glue y Athena. |
| `iam:PassRole` acotado a los roles y servicios del proyecto | Asociar los roles a Lambda y SageMaker. Si la cuenta usa un rol dedicado de CloudFormation, configúralo en `provider.iam.deploymentRole`. |
| Lectura de las salidas de CloudFormation, escritura en el bucket del frontend e invalidaciones de CloudFront | Publicar los archivos compilados y verificar el sitio. |
| ECR, SageMaker y prefijos privados de S3 para el tenant | Preparar y ejecutar el modelo. Se requieren permisos adicionales para ingestión de Feature Store y consultas en Athena si se hacen en esta sesión. |

## 2. Terminal EC2 · preparar Ubuntu

Ejecuta cada bloque en la misma terminal. Si la terminal abrió otra shell, ejecuta primero `bash` como comando separado. Confirma que `VERSION_ID` sea `22.04` y la arquitectura `x86_64`.

```bash
whoami
pwd
cat /etc/os-release
uname -m
df -h .
sudo apt-get update
sudo apt-get install -y ca-certificates curl git unzip python3 python3-venv
python3 --version
git --version
```

### Node.js 22 para Vite y Serverless

Usa NVM en tu usuario para tener Node 22 sin cambiar el Node de sistema que pueda usar Cloud9. El siguiente bloque instala NVM si todavía no existe. Si abres una nueva terminal, repite `. "$NVM_DIR/nvm.sh"` y `nvm use 22`. [NVM](https://github.com/nvm-sh/nvm)

```bash
export NVM_DIR="$HOME/.nvm"
if [ ! -s "$NVM_DIR/nvm.sh" ]; then
  curl -fsSL https://raw.githubusercontent.com/nvm-sh/nvm/v0.40.3/install.sh -o /tmp/blb-nvm-install.sh
  bash /tmp/blb-nvm-install.sh
fi
. "$NVM_DIR/nvm.sh"
nvm install 22
nvm use 22
node --version
npm --version
npx --version
```

### AWS CLI v2

Comprueba la versión. Si ya aparece `aws-cli/2`, pasa a la sección siguiente. Para una EC2 x86_64 con AWS CLI v2 ausente, instala con el ZIP oficial. [Instalar o actualizar AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)

```bash
aws --version
```

```bash
DT_CLI_DIR=$(mktemp -d)
curl -fL https://awscli.amazonaws.com/awscli-exe-linux-x86_64.zip -o "$DT_CLI_DIR/awscliv2.zip"
unzip -q "$DT_CLI_DIR/awscliv2.zip" -d "$DT_CLI_DIR"
sudo "$DT_CLI_DIR/aws/install"
hash -r
aws --version
```

Si el instalador detecta una instalación v2 existente que necesita actualización, ejecuta `sudo "$DT_CLI_DIR/aws/install" --update`. En ARM64 usa el instalador `awscli-exe-linux-aarch64.zip`.

## 3. Terminal EC2 · verificar cuenta y clonar

Escribe los valores que te pasó el equipo. El stage `demo` crea el stack `deepthinkers-bank-demo`. Usa otro stage acordado si ese nombre ya corresponde a otro entorno.

```bash
read -rp "Región AWS (ejemplo us-east-1): " AWS_REGION
read -rp "ID de cuenta AWS esperado (12 dígitos): " DT_ACCOUNT
export AWS_REGION DT_ACCOUNT
export AWS_DEFAULT_REGION="$AWS_REGION"
export DT_STAGE=demo
export DT_TENANT=banco-demo
export DT_STACK="deepthinkers-bank-$DT_STAGE"
export SLS_TELEMETRY_DISABLED=1
aws configure list
aws sts get-caller-identity --region "$AWS_REGION" --no-cli-pager
```

Comprueba **Account** y **Arn**. Si `aws configure list` muestra credenciales de un perfil o archivo distinto al rol esperado, detente y resuélvelo con el administrador. También puedes usar esta comprobación antes de cualquier comando manual que cree recursos.

```bash
dt_guard_account() {
  local actual
  actual=$(aws sts get-caller-identity --region "$AWS_REGION" --query Account --output text --no-cli-pager) || return 1
  if [ "$actual" != "$DT_ACCOUNT" ]; then
    printf 'Cuenta incorrecta. Actual: %s. Esperada: %s.\n' "$actual" "$DT_ACCOUNT" >&2
    return 1
  fi
}
dt_guard_account
```

Desde la EC2, clona la rama que ya fue publicada. Para un repo privado, consigue acceso de lectura en GitHub y usa la autenticación HTTPS aprobada por el equipo. Si Git solicita contraseña, GitHub acepta un token con permiso de lectura en ese prompt. Evita poner tokens en la URL, el historial o archivos del proyecto. [Autenticación de GitHub](https://docs.github.com/en/authentication/keeping-your-account-and-data-secure/managing-your-personal-access-tokens)

```bash
read -rp "Rama publicada (ejemplo main): " DT_BRANCH
export DT_REPO_URL=https://github.com/Aldebaran2105/DeepThinkers.git
DT_CHECKOUT=$(mktemp -d "$HOME/blb-src.XXXXXX")
git clone --branch "$DT_BRANCH" --single-branch "$DT_REPO_URL" "$DT_CHECKOUT"
cd "$DT_CHECKOUT"
git status --short --branch
git log -1 --oneline
git rev-parse HEAD
test -f Serverless.yml && test -f infra/dashboard/package-lock.json
```

Si te pasaron un SHA, compáralo con la salida de `git rev-parse HEAD`. Conserva la ruta que imprime `pwd` para volver a esta copia.

## 4. Terminal EC2 · redeploy del stack y del panel

### 4.1 Confirmar el destino y actualizar el código

1. En la consola de la **cuenta y región de destino**, entra en **CloudFormation → Stacks** y abre el stack actual de BLB. Anota su nombre y el valor de `MlTenant` en **Outputs**. Por ejemplo, `deepthinkers-bank-demo` corresponde a stage `demo`. Usa el stage y tenant existentes para actualizar los mismos recursos.
2. Desde el navegador abre la misma EC2 en Cloud9 o Session Manager. Si el repo ya está clonado, entra a esa carpeta, carga Node 22 y actualiza la rama publicada. Si todavía no tienes una copia en la EC2, clona con el paso 3 y continúa con el bloque de variables. Si `git status` muestra cambios locales, resuélvelos antes de hacer pull.

```bash
read -rp "Ruta del repo en la EC2: " DT_CHECKOUT
cd "$DT_CHECKOUT"
. "$HOME/.nvm/nvm.sh"
nvm use 22
git status --short --branch
git pull --ff-only
git log -1 --oneline
git rev-parse HEAD
```

En esta terminal, ingresa los valores del stack actual. Elige `demo` si quieres conservar el sitio público con datos sintéticos, o `authenticated` si este stage debe mostrar el agregado real con Cognito. El modo que elijas reemplaza el frontend servido por la URL de ese stage.

```bash
read -rp "Región del stack: " AWS_REGION
read -rp "ID de cuenta AWS esperado: " DT_ACCOUNT
read -rp "Stage del stack existente: " DT_STAGE
read -rp "Tenant del stack existente (MlTenant): " DT_TENANT
read -rp "Variante que se publicará (demo o authenticated): " DT_FRONTEND
export AWS_REGION DT_ACCOUNT DT_STAGE DT_TENANT DT_FRONTEND
export AWS_DEFAULT_REGION="$AWS_REGION"
export DT_STACK="deepthinkers-bank-$DT_STAGE"
export SLS_TELEMETRY_DISABLED=1
python3 infra/aws/deploy.py check --region "$AWS_REGION" --account "$DT_ACCOUNT"
```

```bash
aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$DT_STACK" \
  --query "Stacks[0].{Stack:StackName,Estado:StackStatus}" --output table
aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$DT_STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='MlTenant'].OutputValue | [0]" --output text
```

Antes de continuar, compara el tenant devuelto con `DT_TENANT` y confirma que el stack esté en un estado estable. Si este es el primer despliegue, usa el stage y tenant aprobados del paso 3, fija `DT_FRONTEND=demo` y omite la inspección del stack existente.

### 4.2 Opción A · redeploy completo en un comando

Este es el comando que debe ejecutar tu compañero desde la raíz del repo. El script verifica la cuenta, ejecuta `npm ci` y el build de Vite, empaqueta y despliega Serverless, sube el frontend a S3, invalida CloudFront y comprueba el HTML y el acceso privado de la API. El Python 3 del sistema de Ubuntu 22.04 sirve para este comando.

```bash
python3 infra/aws/deploy.py check --region "$AWS_REGION" --account "$DT_ACCOUNT"
```

```bash
python3 infra/aws/deploy.py deploy \
  --region "$AWS_REGION" \
  --account "$DT_ACCOUNT" \
  --stage "$DT_STAGE" \
  --ml-tenant "$DT_TENANT" \
  --frontend "$DT_FRONTEND"
```

Mantén abierta la terminal hasta ver **Panel disponible**. CloudFormation y CloudFront pueden tardar varios minutos. El primer despliegue muestra el botón **Entrar** y datos sintéticos. El modelo real se prepara por separado en el paso 6.

### 4.3 Opción B · Serverless comando por comando

Usa esta alternativa si quieres ejecutar el equivalente a `sls deploy` directamente o inspeccionar el paquete antes de desplegar. `npx` llama a la versión **3.40.0** declarada en el repo, sin instalar Serverless globalmente. Ejecuta esta opción en lugar de la A.

```bash
npm --prefix infra/dashboard ci --no-fund --no-audit
npm --prefix infra/dashboard run build
test -s infra/dashboard/dist/index.html
npx --yes serverless@3.40.0 --version
DT_PACKAGE=$(mktemp -d "$HOME/blb-sls.XXXXXX")
```

```bash
npx --yes serverless@3.40.0 package \
  --config Serverless.yml --stage "$DT_STAGE" --region "$AWS_REGION" \
  --param="mlTenant=$DT_TENANT" --package "$DT_PACKAGE"
ls -lh "$DT_PACKAGE"
```

```bash
python3 infra/aws/deploy.py check --region "$AWS_REGION" --account "$DT_ACCOUNT" && \
  npx --yes serverless@3.40.0 deploy \
  --config Serverless.yml --stage "$DT_STAGE" --region "$AWS_REGION" \
  --param="mlTenant=$DT_TENANT" --package "$DT_PACKAGE"
```

Cuando Serverless termine correctamente, publica el frontend. El script reconstruye a partir del lockfile y publica primero los assets y después el HTML.

```bash
python3 infra/aws/deploy.py publish \
  --region "$AWS_REGION" --account "$DT_ACCOUNT" --stage "$DT_STAGE" --frontend "$DT_FRONTEND"
```

## 5. Verificar desde la terminal y el navegador

```bash
python3 infra/aws/deploy.py outputs --region "$AWS_REGION" --account "$DT_ACCOUNT" --stage "$DT_STAGE"
```

```bash
DT_URL=$(aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$DT_STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='DashboardUrl'].OutputValue | [0]" --output text)
printf 'BLB: %s\n' "$DT_URL"
curl -fLsS "$DT_URL" | grep -i '<title>'
```

En el navegador abre `DashboardUrl` y pulsa **Entrar**. Selecciona un nodo para ver sus métricas y probar el aforo. Regresa al mapa y pulsa **Editar grafo** para probar la edición de sedes y conexiones. Puedes encontrar la misma URL en **CloudFormation → Stacks → tu stack → Outputs → DashboardUrl**. El bucket del sitio es privado y CloudFront accede con Origin Access Control. Usa la URL de CloudFront para la demo.

<a id="6-preparar-el-modelo-en-sagemaker"></a>

## 6. Subir los archivos y ejecutar SageMaker

### 6.1 Encontrar el bucket privado

Después del redeploy, desde la raíz del repo en la EC2, recupera las salidas del mismo stack. Usa `reto3-v1` para la primera carga. Si necesitas corregir archivos después de iniciar una corrida, elige una carpeta nueva como `reto3-v2`.

```bash
python3 infra/aws/deploy.py check --region "$AWS_REGION" --account "$DT_ACCOUNT"
stack_output() {
  aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$DT_STACK" \
    --query "Stacks[0].Outputs[?OutputKey=='$1'].OutputValue | [0]" --output text
}
DT_BUCKET=$(stack_output DataBucket)
DT_TENANT=$(stack_output MlTenant)
DT_REPOSITORY=$(stack_output ModelRepositoryUri)
DT_OPERATIONS_TABLE=$(stack_output OperationsTable)
export DT_DATASET=reto3-v1
DT_INPUT="s3://$DT_BUCKET/ml/$DT_TENANT/input/$DT_DATASET/"
printf 'Bucket privado: %s\nRuta de carga: %s\n' "$DT_BUCKET" "$DT_INPUT"
```

### 6.2 Cargar los archivos en S3

1. En la consola de AWS abre **S3 → Buckets** y selecciona el bucket que imprimió `DT_BUCKET`. También puedes obtener su nombre en **CloudFormation → Stacks → tu stack → Outputs → DataBucket**. El bucket del frontend es `DashboardBucketName`. Usa `DataBucket` para estos archivos.
2. En **Objects**, entra o usa **Create folder** para crear, de uno en uno, `ml`, el valor de `MlTenant`, `input` y `reto3-v1`. Si el tenant es `banco-demo`, la ruta final es `s3://<DataBucket>/ml/banco-demo/input/reto3-v1/`.
3. Dentro del prefijo elegido, pulsa **Upload → Add files** y elige los cinco archivos de la tabla. Agrega el mapa de sedes si la corrida usa esa asignación. Deja los nombres exactos y coloca los archivos en la raíz de ese prefijo. Mantén activado **Block all public access** y usa el cifrado predeterminado del bucket. Pulsa **Upload** y comprueba que todos los objetos indiquen carga exitosa. [Subir objetos desde S3](https://docs.aws.amazon.com/AmazonS3/latest/userguide/upload-objects.html)

| Archivo | Qué debe contener |
| --- | --- |
| `entrenamiento.csv` | Histórico etiquetado de mayo a agosto de 2025. |
| `prueba.csv` | Cartera de 68.248 registros al 30 de septiembre de 2025. |
| `mapa_lotes_reto3.csv` | Correspondencia entre registros y lotes oficiales. |
| `plantilla_envio_reto3.csv` | Plantilla oficial con los 20 lotes de `L01` a `L20`. |
| `diccionario.xlsx` | Diccionario oficial en Excel. |

Para generar la demanda por sede, usa un prefijo nuevo, por ejemplo `reto3-sedes-v1`, y agrega `asignacion_sedes.csv` junto con los cinco archivos oficiales. El mapa debe contener las columnas `ID_REGISTRO` e `ID_SEDE`, cubrir los 68.248 registros exactamente una vez e incluir diez sedes.

La consola toma los archivos del equipo desde el que se abre el navegador. Si los archivos ya están en una carpeta privada de la EC2, usa la carga por CLI desde allí. El bloque primero comprueba la cuenta y la presencia local de los cinco archivos. Los insumos privados se mantienen fuera de Git.

```bash
read -rp "Ruta privada de la EC2 con los cinco archivos: " DT_DATA_DIR
(
  set -e
  python3 infra/aws/deploy.py check --region "$AWS_REGION" --account "$DT_ACCOUNT"
  inputs=(entrenamiento.csv prueba.csv mapa_lotes_reto3.csv plantilla_envio_reto3.csv diccionario.xlsx)
  if [ -f "$DT_DATA_DIR/asignacion_sedes.csv" ]; then
    inputs+=(asignacion_sedes.csv)
  fi
  for filename in "${inputs[@]}"; do
    test -s "$DT_DATA_DIR/$filename" || { printf 'Falta o está vacío: %s\n' "$filename"; exit 1; }
  done
  for filename in "${inputs[@]}"; do
    aws s3 cp "$DT_DATA_DIR/$filename" "$DT_INPUT$filename" --region "$AWS_REGION" --only-show-errors
  done
)
```

Verifica los objetos y sus tamaños sin imprimir el contenido.

```bash
aws s3 ls "$DT_INPUT" --region "$AWS_REGION" --summarize
```

Deberías ver los cuatro CSV oficiales y el Excel, además del CSV de sedes cuando corresponda, todos con contenido. La consola de S3 puede mostrar una entrada que representa la carpeta. El comando `frozen check` rechaza archivos extra o vacíos dentro del prefijo.

### 6.3 Validar la carga y preparar la imagen

En la EC2 instala Docker si todavía falta. El administrador debe autorizar el acceso al grupo `docker`, que concede privilegios administrativos. Si te agrega al grupo, vuelve a abrir la terminal, regresa al repo y recupera las variables de los pasos 4.1 y 6.1. El contenedor usa su propio Python 3.12. Para el orquestador basta el Python 3 de Ubuntu 22.04. [Docker en Ubuntu](https://docs.docker.com/engine/install/ubuntu/)

```bash
sudo apt-get install -y docker.io
sudo systemctl enable --now docker
sudo usermod -aG docker "$(id -un)"
```

Tras reconectar, comprueba Docker y prepara el orquestador. El último comando lista los archivos que recibirá SageMaker. Para una corrida por sede, confirma que la lista incluya `asignacion_sedes.csv`.

```bash
docker info --format '{{.ServerVersion}}'
python3 -m venv .venv
source .venv/bin/activate
python -m pip install 'boto3>=1.39,<2'
frozen() {
  python infra/ml/run_frozen.py --region "$AWS_REGION" --account "$DT_ACCOUNT" --stage "$DT_STAGE" "$@"
}
frozen check "$DT_DATASET"
```

Con la validación correcta, construye y sube a ECR la imagen del modelo congelado desde la raíz del repo. El contexto de Docker excluye los archivos privados.

```bash
DT_TAG="$(git rev-parse --short HEAD)-$(date -u +%Y%m%d%H%M%S)"
DT_REGISTRY=$(printf '%s\n' "$DT_REPOSITORY" | cut -d/ -f1)
DT_ECR_NAME=$(printf '%s\n' "$DT_REPOSITORY" | cut -d/ -f2-)
(
  set -eo pipefail
  docker build --platform linux/amd64 -f infra/ml/Dockerfile.frozen -t "$DT_REPOSITORY:$DT_TAG" .
  aws ecr get-login-password --region "$AWS_REGION" |
    docker login --username AWS --password-stdin "$DT_REGISTRY"
  docker push "$DT_REPOSITORY:$DT_TAG"
)
```

### 6.4 Ejecutar y comprobar SageMaker

Confirma que la cuenta tenga cuota regional de SageMaker Processing para una `ml.m5.2xlarge`, el tamaño predeterminado del proyecto. El trabajo ajusta EBM + RFF con el histórico, calcula el conteo de cada lote y mide la deriva. Subir archivos o redeplegar el sitio deja los datos listos. Este comando inicia la corrida. [SageMaker Processing](https://docs.aws.amazon.com/sagemaker/latest/dg/processing-job.html)

```bash
DT_DIGEST=$(aws ecr describe-images --region "$AWS_REGION" --repository-name "$DT_ECR_NAME" \
  --image-ids imageTag="$DT_TAG" --query 'imageDetails[0].imageDigest' --output text)
DT_IMAGE="$DT_REPOSITORY@$DT_DIGEST"
DT_RUN="reto3-$(date -u +%Y%m%d-%H%M%S)"
printf 'Corrida: %s\n' "$DT_RUN"
frozen start "$DT_DATASET" "$DT_RUN" --image "$DT_IMAGE" --wait
```

Anota `DT_RUN` y el nombre del job. Espera el estado **Completed**. Si cierras la terminal, recupera las variables y la función `frozen` de los pasos anteriores y consulta la misma corrida. Si falla, abre **SageMaker AI → Processing jobs → job → View logs** en la consola. Corrige el insumo o permiso y usa otro nombre para un intento nuevo.

```bash
read -rp "Nombre de la corrida que vas a verificar: " DT_RUN
frozen status "$DT_RUN" --wait
DT_RESULTS="s3://$DT_BUCKET/ml/$DT_TENANT/runs/$DT_RUN/report/"
aws s3 ls "$DT_RESULTS" --region "$AWS_REGION"
```

El resultado esperado incluye `submission.csv` con 20 lotes, `portfolio.json` con el total, `drift.json` con la comparación estadística y `manifest.json` con la trazabilidad. El modelo queda en `model/model.joblib` dentro del mismo prefijo de corrida. [Detalle del modelo](infra/ml/README.md)

Si incluiste la asignación, `frozen status` verifica también `report/demanda_por_sede.csv`. El reporte contiene `ID_SEDE`, `CLIENTES_ASIGNADOS` y `TOTAL_ESTIMADO`. La asignación se usa para agrupar las predicciones y la suma por sede coincide con la suma por lote.

### 6.5 Publicar el agregado en el panel operativo

Descarga los dos reportes para revisarlos en la EC2. Mantén privada esa carpeta.

```bash
DT_REVIEW=$(mktemp -d)
aws s3 cp "${DT_RESULTS}portfolio.json" "$DT_REVIEW/portfolio.json" --region "$AWS_REGION" --only-show-errors
aws s3 cp "${DT_RESULTS}drift.json" "$DT_REVIEW/drift.json" --region "$AWS_REGION" --only-show-errors
python -m json.tool "$DT_REVIEW/portfolio.json"
```

Comprueba el corte, el total, la versión y que la cohorte tenga 68.248 registros. Con el agregado aprobado, ejecuta el siguiente comando con el rol autorizado para escribir en la partición del tenant de DynamoDB.

```bash
python infra/aws/publish_portfolio.py --table "$DT_OPERATIONS_TABLE" --tenant "$DT_TENANT" \
  --region "$AWS_REGION" "$DT_REVIEW/portfolio.json"
```

Si el panel de ese stage sigue en modo demo y quieres que muestre los datos reales, publica la variante autenticada. Configura además un usuario Cognito con el mismo `custom:tenant_id` y MFA según la [guía del panel operativo](README.md#panel-operativo-con-cognito).

```bash
python3 infra/aws/deploy.py publish --region "$AWS_REGION" --account "$DT_ACCOUNT" \
  --stage "$DT_STAGE" --frontend authenticated
```

Abre `DashboardUrl`, inicia sesión y verifica el total contra `portfolio.json`. Si la publicación del agregado devuelve un error de condición, comprueba si ya existe un resultado con el mismo corte o uno posterior. Conserva el corte real del archivo. La demo pública sigue mostrando datos sintéticos en los stages donde esté publicada.

## Redeploy automático desde GitHub

El workflow [BLB](.github/workflows/deploy.yml) valida la compilación y el paquete en cada push a `main`. El despliegue automático necesita que un administrador configure el destino una vez. La validación sigue disponible mientras falta esa configuración.

1. En **IAM → Identity providers**, comprueba que exista el proveedor OIDC `https://token.actions.githubusercontent.com` con audiencia `sts.amazonaws.com` en la **cuenta de destino**.
2. En **IAM → Roles**, usa un rol para GitHub Actions con los permisos de despliegue de la primera sección. Limita la confianza OIDC con `StringEquals` para `token.actions.githubusercontent.com:aud = sts.amazonaws.com` y `token.actions.githubusercontent.com:sub = repo:Aldebaran2105/DeepThinkers:ref:refs/heads/main`. Usa el claim del repositorio si tu organización personaliza el formato de `sub`. [Configuración OIDC en AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)
3. En **GitHub → Settings → Secrets and variables → Actions → Variables**, crea `BLB_AWS_ROLE_ARN`, `BLB_AWS_ACCOUNT`, `BLB_AWS_REGION`, `BLB_STAGE` y `BLB_ML_TENANT` con el rol, ID de cuenta, región, stage actual y tenant del stack. Opcionalmente usa `BLB_FRONTEND=authenticated` para publicar el panel operativo. Por defecto se publica la demo.
4. Ve a **Actions → BLB → Run workflow → main** si ya hiciste push. Espera a que los trabajos `check` y `deploy` finalicen y verifica `DashboardUrl`. Los siguientes pushes a `main` usan esa configuración. La primera carga de datos y la ejecución del modelo se hacen según el paso 6.

## 7. Actualizar, recuperar y revisar errores

- **Actualizar la revisión.** Sigue el paso 4 y conserva el stage y tenant existentes. Usa `deploy` si cambió infraestructura o `publish` si cambió solo el frontend y el stack está sano.
- **Falló el stack.** En **CloudFormation → Stacks → Events**, busca el primer recurso fallido y su motivo. Desde la terminal puedes verlo con `aws cloudformation describe-stack-events --region "$AWS_REGION" --stack-name "$DT_STACK" --max-items 25 --output table`. Si el estado queda en `ROLLBACK_COMPLETE` tras el primer intento, revisa el error y coordina la recuperación con el administrador. El stack puede haber creado recursos que se retienen.
- **Stack creado, panel sin actualizar.** Confirma la URL en **Outputs** y revisa **CloudFront → distribución → Invalidations**. Vuelve a ejecutar `publish` con la misma cuenta, región y stage. Conserva los assets de la versión que ya funciona mientras se completa la publicación.
- **`AccessDenied` o identidad incorrecta.** Ejecuta `aws configure list` y `aws sts get-caller-identity`, confirma cuenta y perfil y comparte con el administrador el nombre de la acción denegada. Evita copiar claves en la terminal.
- **`npm` o `npx` no aparece.** Ejecuta `. "$HOME/.nvm/nvm.sh"` y `nvm use 22`. Si una instalación se interrumpió, repite `npm --prefix infra/dashboard ci`.
- **Final de sesión.** Puedes cerrar Cloud9 o Session Manager después de que termine el despliegue y la publicación. CloudFront, S3 y la API siguen funcionando independientemente de la EC2.
