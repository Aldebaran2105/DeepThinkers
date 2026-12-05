# Despliegue desde la consola de AWS

La EC2 ejecuta el despliegue desde la terminal web de **Session Manager**, sin SSH. CloudFront sirve el frontend almacenado en S3 y SageMaker ejecuta los trabajos del modelo. El botón **Entrar** abre el panel de demostración con datos sintéticos en el navegador. Puedes publicar y probar esa experiencia en cuanto termine el stack.

## 1. Prepara la instancia y abre la terminal

1. Entra a la consola de **la cuenta de destino** y selecciona la región de tu EC2. Anota el **ID de cuenta de 12 dígitos** del menú superior derecho y el **ID de la instancia**.
2. Ve a **EC2 → Instances**. Si vas a crear la instancia, elige Amazon Linux 2023 y arquitectura x86_64. Usa una subred con salida HTTPS hacia AWS y los repositorios de paquetes y contenedores necesarios. El servicio del sitio se publica desde CloudFront. Puedes dejar vacío el ingreso del grupo de seguridad.
3. Revisa el rol en **EC2 → Instances → Actions → Security → Modify IAM role**. Asocia un perfil de instancia con permisos de Systems Manager y los permisos aprobados de despliegue. El operador que abre la terminal requiere permiso de Session Manager sobre esa instancia. [Permisos de Session Manager](https://docs.aws.amazon.com/systems-manager/latest/userguide/session-manager-getting-started-instance-profile.html)
4. Con la instancia en estado **Running**, selecciona **Connect → Session Manager → Connect**. La terminal se abre en el navegador. Si la pestaña está deshabilitada, confirma que el agente SSM está activo, que la instancia figura en **Systems Manager → Managed nodes** y que tiene conectividad saliente con el servicio. [Abrir la sesión desde EC2](https://docs.aws.amazon.com/AWSEC2/latest/UserGuide/connect-with-systems-manager-session-manager.html)

| Permiso | Uso |
| --- | --- |
| `AmazonSSMManagedInstanceCore` en el rol de la EC2, o configuración de gestión equivalente | Registrar la instancia y recibir conexiones de Session Manager. |
| `s3:GetObject` para el ZIP de código | Descargar la revisión aprobada desde el bucket privado de intercambio. |
| CloudFormation y permisos de los recursos de `Serverless.yml` | Crear y actualizar el stack. Si tu cuenta exige un rol de servicio para CloudFormation, configúralo en `provider.iam.deploymentRole`. Limita `iam:PassRole` a los roles y servicios del proyecto. |
| Escritura en el bucket del panel, invalidaciones de CloudFront y lectura de las salidas de CloudFormation | Publicar el frontend y comprobar la distribución. |
| ECR, SageMaker y acceso a los prefijos privados del tenant | Publicar la imagen, preparar datos y ejecutar trabajos cuando el modelo esté listo. |

La ruta de despliegue usa las credenciales temporales del perfil IAM de la instancia.

## 2. Instala herramientas y comprueba la cuenta

Si la terminal de Session Manager abre otra shell, ejecuta `bash` antes de pegar este bloque. El paquete de npm incluye `npx`. Actualiza la revisión de Amazon Linux 2023 del entorno si su repositorio todavía carece de Node.js 22.

```bash
sudo dnf install -y unzip nodejs22 nodejs22-npm python3.12 python3.12-pip
node --version
npm --version
npx --version
python3.12 --version
aws --version
read -rp "Región AWS de la EC2 y del stack: " AWS_REGION
read -rp "ID de cuenta AWS de destino (12 dígitos): " DT_ACCOUNT
export AWS_REGION DT_ACCOUNT
export AWS_DEFAULT_REGION="$AWS_REGION"
export DT_STAGE=demo DT_TENANT=banco-demo
aws sts get-caller-identity --no-cli-pager
```

Comprueba que `Account` coincide con la cuenta que anotaste. Si la AMI no incluye AWS CLI v2, instálalo antes de continuar. [Instalar AWS CLI v2](https://docs.aws.amazon.com/cli/latest/userguide/getting-started-install.html)

Usa un `DT_STAGE` distinto si ya hay un entorno activo con el mismo nombre. Cada stage genera su propio stack `deepthinkers-bank-<stage>`.

## 3. Lleva esta versión del código a la EC2

1. En tu PC, abre PowerShell en la raíz del repo. Prepara un ZIP con el código local. El comando incluye los cambios y archivos nuevos del workspace, y deja los datos, los modelos, Git y los builds fuera del ZIP.

   ```powershell
   $dtDate = Get-Date -Format 'yyyyMMdd-HHmmss'
   $dtSourceDir = Join-Path $env:TEMP ("deepthinkers-source-" + $dtDate)
   $dtArchive = "$dtSourceDir.zip"
   New-Item -ItemType Directory -Path $dtSourceDir | Out-Null
   $dtFiles = git -c core.quotepath=false ls-files --cached --others --exclude-standard -- Serverless.yml infra README.md README_EC2.md README_BLB.md
   if ($LASTEXITCODE -ne 0) { throw 'No se pudo leer el inventario de código.' }
   $dtAllowed = @(
       'Serverless.yml', 'README.md', 'README_EC2.md', 'README_BLB.md',
       'infra/ml/Dockerfile', 'infra/ml/.dockerignore', 'infra/ml/requirements-container.txt',
       'infra/dashboard/package.json', 'infra/dashboard/package-lock.json', 'infra/dashboard/tsconfig.json'
   )
   $dtFiles | Sort-Object -Unique | Where-Object {
       $_ -in $dtAllowed -or
       $_ -match '^infra/(aws|features|ml|operations)/[^/]+\.(py|md)$' -or
       $_ -match '^infra/web/[^/]+\.(js|html|css)$' -or
       $_ -match '^infra/dashboard/((src|public)/.+|[^/]+)\.(ts|tsx|css|html|png|jpg|jpeg|webp|avif|svg|ico|woff2?)$'
   } | ForEach-Object {
       if (Test-Path -LiteralPath $_ -PathType Leaf) {
           $dtTarget = Join-Path $dtSourceDir $_
           New-Item -ItemType Directory -Path (Split-Path -Parent $dtTarget) -Force | Out-Null
           Copy-Item -LiteralPath $_ -Destination $dtTarget
       }
   }
   if (-not (Test-Path -LiteralPath (Join-Path $dtSourceDir 'infra/dashboard/package-lock.json'))) { throw 'Falta package-lock.json en el frontend.' }
   Compress-Archive -Path "$dtSourceDir/*" -DestinationPath $dtArchive
   $dtArchive
   ```

2. En la consola de la cuenta de destino, abre **S3 → Buckets**. Usa un bucket privado de intercambio o elige **Create bucket**, asigna un nombre único, selecciona la región de tu EC2 y conserva activado **Block all public access**. En **Objects → Upload → Add files**, selecciona el ZIP de código y pulsa **Upload**. Abre el objeto y copia su **S3 URI**.
3. Regresa a Session Manager. Descarga y abre esa revisión. Conserva la ruta que imprime `pwd` para volver después.

   ```bash
   read -rp "URI del ZIP de código en S3 (s3://...): " DT_CODE_URI
   DT_WORKDIR=$(mktemp -d "$HOME/deepthinkers.XXXXXX")
   aws s3 cp "$DT_CODE_URI" "$DT_WORKDIR/code.zip" --region "$AWS_REGION" --only-show-errors
   unzip -q "$DT_WORKDIR/code.zip" -d "$DT_WORKDIR"
   cd "$DT_WORKDIR"
   pwd
   test -f Serverless.yml && test -f infra/dashboard/package-lock.json
   python3.12 infra/aws/deploy.py check --region "$AWS_REGION" --account "$DT_ACCOUNT"
   ```

## 4. Despliega y abre el panel

El comando comprueba la identidad, instala las dependencias del lockfile, ejecuta TypeScript y Vite, empaqueta `Serverless.yml`, despliega CloudFormation y publica el resultado en S3 y CloudFront. El modelo, la imagen de ECR y los conjuntos de ML se preparan en el paso siguiente.

```bash
python3.12 infra/aws/deploy.py deploy \
  --region "$AWS_REGION" --account "$DT_ACCOUNT" --stage "$DT_STAGE" --ml-tenant "$DT_TENANT"
```

Cuando termine, abre la dirección que aparece junto a **Panel disponible**. También puedes hallarla en **CloudFormation → Stacks → deepthinkers-bank-demo → Outputs → DashboardUrl**. En el sitio, pulsa **Entrar** y prueba las funciones del panel con los datos de ejemplo. No se necesita crear usuarios de Cognito para esta demo.

Si la infraestructura aparece como `CREATE_COMPLETE` o `UPDATE_COMPLETE` y se interrumpió solo la publicación, reintenta con el siguiente comando. Sirve también para actualizar solo el frontend desde una nueva copia del código.

```bash
python3.12 infra/aws/deploy.py publish \
  --region "$AWS_REGION" --account "$DT_ACCOUNT" --stage "$DT_STAGE"
```

Durante un fallo de infraestructura, revisa **CloudFormation → Stacks → Events** y sigue el motivo del primer recurso con error. Si hay un error de cuenta, vuelve a verificar el perfil IAM y la sesión.

## 5. Prepara SageMaker

1. Instala Docker en la EC2 cuando vayas a publicar la imagen del modelo. Trata la pertenencia al grupo Docker como acceso administrativo. Si tu rol de sesión está autorizado a tenerlo y todavía no lo tiene, añádelo y vuelve a abrir Session Manager. Tras reconectar, vuelve a la carpeta de trabajo y repite las variables del paso 2.

   ```bash
   sudo dnf install -y docker
   sudo systemctl enable --now docker
   sudo usermod -aG docker "$(id -un)"
   ```

2. Consulta las salidas del stack para identificar `DataBucket`, `ModelRepositoryUri` y `SageMakerRoleArn`. La guía de ML usa el nombre de stack `deepthinkers-bank-demo` con las variables de ejemplo y el tenant `banco-demo`.

   ```bash
   python3.12 infra/aws/deploy.py outputs --region "$AWS_REGION" --account "$DT_ACCOUNT" --stage "$DT_STAGE"
   ```

3. Cuando recibas el ZIP del modelo, conserva el original con su hash en el prefijo privado de recepción y verifica el contenido y su procedencia. Sigue el [procedimiento de SageMaker desde la misma EC2](infra/ml/README.md) para subir la imagen a ECR, preparar el histórico y la cohorte, entrenar o ajustar hiperparámetros, registrar el candidato aprobado y ejecutar Batch Transform y monitoreo. Para reconstruir variables a un corte histórico sigue las [consultas de Feature Store](README.md#consultas-históricas).
4. Mantén los resultados individuales en el bucket de datos y revisa los agregados autorizados. La demo del frontend sigue mostrando datos sintéticos. Para consultar resultados reales se usa el [panel autenticado](README.md#panel-operativo-con-cognito), con permisos por organización.
