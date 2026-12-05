# Desplegar BLB desde Cloud9 Ubuntu 22.04

Tu compañero puede hacer todo desde la terminal web de la EC2. Necesita recibir la **cuenta AWS**, la **región**, el **ID de instancia**, la **rama publicada** y, de ser posible, el **SHA del commit**. El código se descarga desde GitHub. BLB se publica en S3 y CloudFront. El modelo se ejecuta en SageMaker.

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

## 4. Terminal EC2 · desplegar el stack y el panel

### Opción A · despliegue completo en un comando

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
  --frontend demo
```

Mantén abierta la terminal hasta ver **Panel disponible**. CloudFormation y CloudFront pueden tardar varios minutos. El primer despliegue muestra el botón **Entrar** y datos sintéticos. El modelo real se prepara por separado en el paso 6.

### Opción B · Serverless comando por comando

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
dt_guard_account && npx --yes serverless@3.40.0 deploy \
  --config Serverless.yml --stage "$DT_STAGE" --region "$AWS_REGION" \
  --param="mlTenant=$DT_TENANT" --package "$DT_PACKAGE"
```

Cuando Serverless termine correctamente, publica el frontend. El script reconstruye a partir del lockfile y publica primero los assets y después el HTML.

```bash
python3 infra/aws/deploy.py publish \
  --region "$AWS_REGION" --account "$DT_ACCOUNT" --stage "$DT_STAGE" --frontend demo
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

## 6. Preparar el modelo en SageMaker

Para publicar solo la demo puedes dejar este paso para cuando estén los cinco archivos de la cartera. Se hace también desde la EC2. Confirma cuotas de SageMaker en **Service Quotas → AWS services → Amazon SageMaker AI** y el acceso del operador a ECR y al bucket de modelos.

1. Si vas a construir la imagen de SageMaker y Docker aún no está instalado, instala el paquete de Ubuntu. Usa Docker con un usuario autorizado. El grupo `docker` concede privilegios administrativos, así que el administrador debe autorizar ese acceso. Tras agregarlo al grupo, vuelve a abrir la terminal y comprueba `docker info`. [Docker en Ubuntu](https://docs.docker.com/engine/install/ubuntu/)

   ```bash
   sudo apt-get install -y docker.io
   sudo systemctl enable --now docker
   sudo usermod -aG docker "$(id -un)"
   ```

   Cuando vuelvas a entrar, recupera la carpeta con `cd` y vuelve a definir las variables del paso 3. Para los comandos de ML instala Python 3.12 con la herramienta aprobada por el equipo. Una opción es uv. [Instalación de uv](https://docs.astral.sh/uv/getting-started/installation/) · [Instalación de Python con uv](https://docs.astral.sh/uv/guides/install-python/)

   ```bash
   curl -fsSL https://astral.sh/uv/install.sh -o /tmp/blb-uv-install.sh
   sh /tmp/blb-uv-install.sh
   export PATH="$HOME/.local/bin:$PATH"
   uv python install 3.12
   python3.12 --version
   docker info --format '{{.ServerVersion}}'
   ```

2. En **CloudFormation → Outputs**, abre `DataBucket` y `MlTenant`. Sube los archivos por **S3 → bucket privado → ml → tenant → input → reto3-v1 → Upload**. Para el tenant `banco-demo`, la carpeta completa es `ml/banco-demo/input/reto3-v1/`. Sube `entrenamiento.csv`, `prueba.csv`, `mapa_lotes_reto3.csv`, `plantilla_envio_reto3.csv` y `diccionario.xlsx` con esos nombres.
3. Sigue los [comandos del modelo congelado desde EC2](infra/ml/README.md) para construir la imagen de ECR desde este repo, comprobar los insumos, lanzar SageMaker Processing y verificar los resultados. El modelo se ajusta desde los datos.
4. Tras revisar el informe, publica el resumen en la [variante autenticada](README.md#panel-operativo-con-cognito) si necesitas que el panel muestre resultados reales.

## Redeploy automático desde GitHub

El workflow [BLB](.github/workflows/deploy.yml) valida la compilación y el paquete en cada push a `main`. El despliegue automático necesita que un administrador configure el destino una vez. La validación sigue disponible mientras falta esa configuración.

1. En **IAM → Identity providers**, comprueba que exista el proveedor OIDC `https://token.actions.githubusercontent.com` con audiencia `sts.amazonaws.com` en la **cuenta de destino**.
2. En **IAM → Roles**, usa un rol para GitHub Actions con los permisos de despliegue de la primera sección. Limita la confianza OIDC con `StringEquals` para `token.actions.githubusercontent.com:aud = sts.amazonaws.com` y `token.actions.githubusercontent.com:sub = repo:Aldebaran2105/DeepThinkers:ref:refs/heads/main`. Usa el claim del repositorio si tu organización personaliza el formato de `sub`. [Configuración OIDC en AWS](https://docs.github.com/en/actions/how-tos/secure-your-work/security-harden-deployments/oidc-in-aws)
3. En **GitHub → Settings → Secrets and variables → Actions → Variables**, crea `BLB_AWS_ROLE_ARN`, `BLB_AWS_ACCOUNT`, `BLB_AWS_REGION`, `BLB_STAGE` y `BLB_ML_TENANT` con el rol, ID de cuenta, región, stage actual y tenant del stack. Opcionalmente usa `BLB_FRONTEND=authenticated` para publicar el panel operativo. Por defecto se publica la demo.
4. Ve a **Actions → BLB → Run workflow → main** si ya hiciste push. Espera a que los trabajos `check` y `deploy` finalicen y verifica `DashboardUrl`. Los siguientes pushes a `main` usan esa configuración. La primera carga de datos y la ejecución del modelo se hacen según el paso 6.

## 7. Actualizar, recuperar y revisar errores

- **Actualizar la revisión.** Abre la terminal y carga NVM, vuelve a la carpeta del repo y ejecuta `git status --short --branch`, `git pull --ff-only` y `git log -1 --oneline`. Restaura las variables del paso 3. Usa `deploy` si cambió infraestructura o `publish` si cambió solo el frontend y el stack está sano.
- **Falló el stack.** En **CloudFormation → Stacks → Events**, busca el primer recurso fallido y su motivo. Desde la terminal puedes verlo con `aws cloudformation describe-stack-events --region "$AWS_REGION" --stack-name "$DT_STACK" --max-items 25 --output table`. Si el estado queda en `ROLLBACK_COMPLETE` tras el primer intento, revisa el error y coordina la recuperación con el administrador. El stack puede haber creado recursos que se retienen.
- **Stack creado, panel sin actualizar.** Confirma la URL en **Outputs** y revisa **CloudFront → distribución → Invalidations**. Vuelve a ejecutar `publish` con la misma cuenta, región y stage. Conserva los assets de la versión que ya funciona mientras se completa la publicación.
- **`AccessDenied` o identidad incorrecta.** Ejecuta `aws configure list` y `aws sts get-caller-identity`, confirma cuenta y perfil y comparte con el administrador el nombre de la acción denegada. Evita copiar claves en la terminal.
- **`npm` o `npx` no aparece.** Ejecuta `. "$HOME/.nvm/nvm.sh"` y `nvm use 22`. Si una instalación se interrumpió, repite `npm --prefix infra/dashboard ci`.
- **Final de sesión.** Puedes cerrar Cloud9 o Session Manager después de que termine el despliegue y la publicación. CloudFront, S3 y la API siguen funcionando independientemente de la EC2.
