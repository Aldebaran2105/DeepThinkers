# Supervisor V2 · autoría dinámica

Ejecutar desde la raíz: `.venv-tadq/Scripts/python.exe scripts/research_supervisor.py --minutes 60`. `--max-calls` (18 por defecto), `--agent-seconds` y `--experiment-seconds` acotan el consumo. El presupuesto es de tiempo, invocaciones y tamaño de logs, no una cifra monetaria exacta. `STOP_REQUESTED` y `Ctrl+C` interrumpen también al hijo activo; el corte sigue siendo 16:59 Lima. `--fresh` ignora resultados V2 guardados; V1 permanece accesible con `--v1`.

V2 rota seis perspectivas en sesiones nuevas, no selecciona un trabajo de un catálogo. OpenCode recibe un contrato numérico y resultados agregados recientes; puede consultar literatura pública en arXiv y PMLR. Cada sesión devuelve hipótesis, falsación y **código fuente nuevo**. El supervisor valida estructura, tamaños, neutralidad y respuesta bilateral (macro), o invariancia al orden (micro), guarda `program.lab`, `proposal.json` y `registration.json` con huella, y ejecuta el programa contra un banco histórico local. La siguiente sesión recibe la hipótesis y resultados agregados para revisarlos. Si una perspectiva no propone un experimento válido, rota a otra; tras seis sin progreso, pide una revisión final. También revisa al alcanzar la última llamada presupuestada.

**Aislamiento:** el agente de OpenCode corre fuera del repositorio. No tiene shell, acceso a archivos ni edición. El lenguaje permite construir fórmulas nuevas con arreglos y funciones numéricas, pero no ejecuta Python arbitrario ni permite importar paquetes, hacer I/O o acceder a ID, fecha, lote, etiquetas destino o red. El supervisor materializa el código que el agente entrega y lo interpreta localmente; no hace `eval`/`exec`. Los progenitores EBM/RFF usan el pipeline congelado solo con historia. La caché efímera queda fuera del workspace de OpenCode; se elimina al salir normalmente. Los logs y las propuestas conservan solo agregados y código.

**Evaluación:** cinco folds, error firmado, MAE rolling/embargo/normal/shock, oráculo, estrés y simulación emparejada de 14 lotes. Los resultados proceden de los mismos cortes retrospectivos usados anteriormente. No se abre septiembre, no se usa Kaggle y no se promocionan ni generan envíos automáticamente. La evidencia de un challenger debe auditarse y reproducirse independientemente antes de liberar un artefacto.

Estado: [LIVE_STATUS.md](LIVE_STATUS.md) y [supervisor_checkpoint.json](supervisor_checkpoint.json). Las rondas y el registro dinámico quedan en `experiments/autonomous_final_loop/supervisor_v2/<fecha>/`.

### Qué se conserva al reanudar

Se reutilizan resultados completos de rondas anteriores, no su caché individual. La huella de programa proviene del árbol sintáctico, de modo que un mero cambio de espacios no cuenta como método nuevo; no sustituye una revisión de equivalencia estadística. Un programa que mejora el benchmark no reemplaza al champion por sí mismo. La carpeta del experimento es evidencia para réplica y no una entrega oficial.

La validación sintética automática comprueba el contrato y detecta algunos fallos, no certifica identificación ni novedad. Una optimización ajustada tras ver estos folds sigue siendo exploratoria. La sesión siguiente debe explicar qué resultado del intento anterior condicionó su decisión y qué supuesto añade o falsifica.
