# TADQ en un solo EC2

Todo el backend se levanta con **un único** `docker-compose.yml`. No usa
SageMaker, S3 ni Vercel: corre como un contenedor en un EC2 con Docker.

## 1. Prerrequisitos en el EC2

- Una instancia con Docker y el plugin `docker compose` (Amazon Linux 2023,
  Ubuntu 22.04+, o `t3.large`/`m5.large` con >= 4 GB RAM recomendado).
- Puertos: abre el `8000` en el Security Group (solo tu IP idealmente).
- Opcional: instalar Docker en Amazon Linux 2023 con
  `sudo dnf install -y docker && sudo systemctl enable --now docker`.

## 2. Datos

Copia en `./datos/` (junto al `docker-compose.yml`):

```
entrenamiento.csv
prueba.csv
mapa_lotes_reto3.csv
plantilla_envio_reto3.csv
diccionario.xlsx
```

También puedes subirlos desde la UI (`http://<IP>:8000`) una vez levantado.
Los CSV privados **nunca** se commitean: `datos/` está en `.gitignore`.

## 3. Levantar

```bash
git clone <repo> && cd DeepThinkers
docker compose up -d --build
docker compose logs -f tadq        # seguir el arranque
```

Abre `http://<IP-EC2>:8000`, pulsa **Subir CSV**, luego **Lanzar corrida**.
El resultado muestra los 20 conteos L01–L20, el total y el MAE de desarrollo,
con enlace de descarga del `submission.csv`.

## 4. API (para scripts o demo por CLI)

```bash
curl -s localhost:8000/health
curl -s localhost:8000/uploads/status
curl -s -X POST localhost:8000/runs -H 'Content-Type: application/json' \
     -d '{"method":"v7_full"}'
curl -s localhost:8000/runs/<run_id>
curl -s localhost:8000/runs/<run_id>/result
curl -s -o submission.csv localhost:8000/runs/<run_id>/submission
```

## 5. Salidas y reproducibilidad

Cada corrida escribe en una ruta única:

```
deploy_data/
├── runs.sqlite3                 # estado de corridas
├── artifacts/<run_id>/model.joblib
└── outputs/<run_id>/submission.csv + result.json
```

Nunca se sobrescribe una corrida. Con los mismos CSV (mismos SHA-256), la misma
semilla (`PYTHONHASHSEED=0`) y el mismo `configs/v7.json`, el `submission.csv`
sale idéntico (ver `result.json -> csv_sha256`).

## 6. Detener / limpiar

```bash
docker compose down            # detiene el contenedor
docker compose down -v         # + elimina volúmenes anónimos
sudo rm -rf deploy_data        # borra corridas y modelos (irreversible)
```

## Variables (opcionales, en un `.env` junto al compose)

| Variable | Default | Uso |
|---|---|---|
| `TADQ_PORT` | `8000` | Puerto publicado |
| `TADQ_DEV_EVAL` | `1` | `0` omite el MAE de desarrollo (más rápido) |
| `TADQ_THREADS` | `2` | Hilos BLAS/OpenMP |
| `TADQ_MAX_CONCURRENT` | `1` | Corridas simultáneas |
| `TADQ_ORIGIN` | `*` | CORS permitido |

> Nota: la API no tiene autenticación en esta versión de demo. Restringe el
> Security Group a tu IP o ponla detrás de un proxy con auth si la expones.
