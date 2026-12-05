# Supervisor de investigación

Desde la raíz: `.venv-tadq/Scripts/python.exe scripts/research_supervisor.py --minutes 20 --max-calls 5`.

Cada llamada `opencode run --standalone --format json` abre una sesión distinta. Usa OpenCode v2.1.4, GPT‑6.2 Sol y `build`; se pueden cambiar por argumentos. El trabajo local solo acepta los identificadores de `supervisor_experiments.py`. La CLI recibe un resumen escrito y resultados agregados; corre fuera del repositorio con herramientas denegadas por configuración local y no recibe filas ni comandos para ejecutar. No se cambian permisos globales ni se usa `--auto`. El listado de hipótesis ejecutables es revisado localmente: el agente puede proponer otras en la revisión, pero no autoautorizar código, exportaciones o acceso a datos.

La exclusión mutua evita dos supervisores; respeta `STOP_REQUESTED` y `Ctrl+C` y termina el árbol activo. El presupuesto limita invocaciones (incluidos reintentos), tiempo y tamaño de salida, no un monto monetario exacto. El corte duro es 16:59 Lima. Una invocación posterior recupera resultados completos por defecto; `--fresh` los ignora, sin sobrescribirlos. Revisar el prerregistro y el checkpoint antes de añadir trabajos.

El estado canónico del supervisor es [LIVE_STATUS.md](LIVE_STATUS.md) y [supervisor_checkpoint.json](supervisor_checkpoint.json). Los eventos, respuestas y resultados están en la carpeta única `experiments/autonomous_final_loop/supervisor/<ejecución>/`. Para detener: crear `reports/autonomous_final_loop/STOP_REQUESTED` (borrarlo explícitamente antes de reanudar).

## Pruebas científicas iniciales

- A06 es una ablación de sensibilidad inspirada en los diagnósticos por eliminación, no un jackknife de inferencia ni una estimación de varianza ([Cook, 1977](https://doi.org/10.1080/00401706.1977.10489493)). Que todas las vistas coincidan no descarta un sesgo común; que discrepen tampoco identifica cuál estima bien la tasa. El control falsable es el MAE emparejado bajo perturbación e historia, conservando el mismo scorer y el mismo cap.
- A07 no prescribe niveles de tasa: si un intervalo continuo de longitud `L` debe ser cubierto por `K` decisiones fijas, la reunión de sus intervalos de radio `r` cubre a lo sumo `2·K·r`. Por tanto, aun con selección oracular, la distancia de tasa máxima no puede ser menor que `L/(2·K)` en ese problema hipotético. No documenta cómo se selecciona la entrega privada.
