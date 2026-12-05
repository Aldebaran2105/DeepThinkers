# Desplegar BLB desde Cloud9 Ubuntu 22.04

## Terminal EC2 · preparar Ubuntu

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

## Terminal EC2 · verificar cuenta y clonar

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

## Terminal EC2 · redeploy del stack y del panel

### Confirmar el destino y actualizar el código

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

```bash
read -rp "Región del stack: " AWS_REGION
read -rp "ID de cuenta AWS esperado: " DT_ACCOUNT
read -rp "Stage del stack existente: " DT_STAGE
read -rp "Tenant del stack existente (MlTenant): " DT_TENANT
export AWS_REGION DT_ACCOUNT DT_STAGE DT_TENANT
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

```bash
read -rp "Issuer HTTPS del backend JWT: " BLB_JWT_ISSUER
read -rp "Audiencia del JWT: " BLB_JWT_AUDIENCE
export BLB_JWT_ISSUER BLB_JWT_AUDIENCE
test -n "$BLB_JWT_AUDIENCE" && [[ "$BLB_JWT_ISSUER" == https://* ]]
```

```bash
DT_LEGACY_POOL="$(
  aws cloudformation list-stack-resources --region "$AWS_REGION" --stack-name "$DT_STACK" \
    --query "StackResourceSummaries[?LogicalResourceId=='TenantUsers' && ResourceType=='AWS::Cognito::UserPool'].PhysicalResourceId | [0]" --output text
)"
printf '%s\n' "$DT_LEGACY_POOL"
```

### Desplegar con Serverless y publicar la demo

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

```bash
python3 infra/aws/deploy.py publish \
  --region "$AWS_REGION" --account "$DT_ACCOUNT" --stage "$DT_STAGE" --frontend demo
```

## Verificar desde la terminal y el navegador

```bash
python3 infra/aws/deploy.py outputs --region "$AWS_REGION" --account "$DT_ACCOUNT" --stage "$DT_STAGE"
```

```bash
DT_URL=$(aws cloudformation describe-stacks --region "$AWS_REGION" --stack-name "$DT_STACK" \
  --query "Stacks[0].Outputs[?OutputKey=='DashboardUrl'].OutputValue | [0]" --output text)
printf 'BLB: %s\n' "$DT_URL"
curl -fLsS "$DT_URL" | grep -i '<title>'
```

## Subir los archivos y ejecutar SageMaker

### Encontrar el bucket privado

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
read -rp "Version del dataset (ejemplo reto3-sedes-v1): " DT_DATASET
export DT_DATASET
DT_INPUT="s3://$DT_BUCKET/ml/$DT_TENANT/input/$DT_DATASET/"
printf 'Bucket privado: %s\nRuta de carga: %s\n' "$DT_BUCKET" "$DT_INPUT"
```

### Cargar los archivos en S3

```bash
read -rp "Ruta privada de la EC2 con los archivos del dataset: " DT_DATA_DIR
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

```bash
aws s3 ls "$DT_INPUT" --region "$AWS_REGION" --summarize
```

### Validar la carga y preparar la imagen

```bash
sudo apt-get install -y docker.io
sudo systemctl enable --now docker
sudo usermod -aG docker "$(id -un)"
```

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

### Ejecutar y comprobar SageMaker

```bash
DT_DIGEST=$(aws ecr describe-images --region "$AWS_REGION" --repository-name "$DT_ECR_NAME" \
  --image-ids imageTag="$DT_TAG" --query 'imageDetails[0].imageDigest' --output text)
DT_IMAGE="$DT_REPOSITORY@$DT_DIGEST"
DT_RUN="reto3-$(date -u +%Y%m%d-%H%M%S)"
printf 'Corrida: %s\n' "$DT_RUN"
frozen start "$DT_DATASET" "$DT_RUN" --image "$DT_IMAGE" --wait
```

```bash
read -rp "Nombre de la corrida que vas a verificar: " DT_RUN
frozen status "$DT_RUN" --wait
DT_RESULTS="s3://$DT_BUCKET/ml/$DT_TENANT/runs/$DT_RUN/report/"
aws s3 ls "$DT_RESULTS" --region "$AWS_REGION"
```

### Publicar el agregado en el panel operativo

```bash
DT_REVIEW=$(mktemp -d)
aws s3 cp "${DT_RESULTS}portfolio.json" "$DT_REVIEW/portfolio.json" --region "$AWS_REGION" --only-show-errors
aws s3 cp "${DT_RESULTS}drift.json" "$DT_REVIEW/drift.json" --region "$AWS_REGION" --only-show-errors
python -m json.tool "$DT_REVIEW/portfolio.json"
```

```bash
python infra/aws/publish_portfolio.py --table "$DT_OPERATIONS_TABLE" --tenant "$DT_TENANT" \
  --region "$AWS_REGION" "$DT_REVIEW/portfolio.json"
```

## Verificar el stack y eliminar el pool vacío anterior

```bash
aws cloudformation list-stack-resources --region "$AWS_REGION" --stack-name "$DT_STACK" \
  --query "StackResourceSummaries[?starts_with(ResourceType, 'AWS::Cognito::') && ResourceStatus!='DELETE_COMPLETE'].[LogicalResourceId,PhysicalResourceId]" --output json
```

```bash
(
  set -e
  python3 infra/aws/deploy.py check --region "$AWS_REGION" --account "$DT_ACCOUNT"
  [[ "${DT_LEGACY_POOL:-}" == "${AWS_REGION}_"* ]]
  test "$(aws cloudformation list-stack-resources --region "$AWS_REGION" --stack-name "$DT_STACK" \
    --query "length(StackResourceSummaries[?starts_with(ResourceType, 'AWS::Cognito::') && ResourceStatus!='DELETE_COMPLETE'])" --output text)" = 0
  test "$(aws cognito-idp list-users --region "$AWS_REGION" --user-pool-id "$DT_LEGACY_POOL" \
    --query 'length(Users)' --output json)" = 0
  read -rp "Escribe $DT_LEGACY_POOL para confirmar el borrado del pool vacío: " DT_CONFIRM_POOL
  test "$DT_CONFIRM_POOL" = "$DT_LEGACY_POOL"
  aws cognito-idp delete-user-pool --region "$AWS_REGION" --user-pool-id "$DT_LEGACY_POOL"
)
```

## Revisar un fallo de CloudFormation

```bash
aws cloudformation describe-stack-events --region "$AWS_REGION" --stack-name "$DT_STACK" --max-items 25 --output table
```
