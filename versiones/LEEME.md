# Versiones anteriores de los bots

Pedido de Lean (08/12/2026): antes de cambiar cualquier bot, guardar aca una copia de la version anterior, para poder
volver atras si el cambio sale peor. Nombre: `<archivo>_<AAAA-MM-DD>_antes-de-<cambio>.<ext>`.
Para volver a una version: copiarla encima del archivo original (avisando a Lean).

| Fecha | Archivo original | Copia | Cambio |
|---|---|---|---|
| 08/12/2026 | order.py | order_2026-12-08_antes-de-P4-y-pausa-real.py | Opciones C + D: envio en paper solo con P4 >= 70 y cuenta real en pausa |
| 08/12/2026 | ~/.claude/scheduled-tasks/ross-paper-reddit-diario/SKILL.md | tarea-ross-paper-reddit-diario_2026-12-08_antes-de-linea-combinada.md | Linea "v5 + segunda pierna" en el informe diario |
| 08/12/2026 | puntaje4.py | puntaje4_2026-12-08_antes-de-tendencia-QQQ.py | Suma +10/-10 segun QQQ vs su promedio de 200 dias |
| 09/12/2026 | pilares/vivo.py | vivo_2026-12-09_antes-de-modo-px1.py | Modo sombra "px1" (precio minimo $1) calculado al cierre; paper sigue en $2 |
| 09/12/2026 | ~/.claude/scheduled-tasks/ross-paper-reddit-diario/SKILL.md | tarea-ross-paper-reddit-diario_2026-12-09_antes-de-px1.md | Informe diario incluye la sombra px1 ($1) |
| 09/12/2026 | qull/estado_paper_reddit.json | estado_paper_reddit_2026-12-09_corrupto_nulos.json | Archivo de estado danado (21 bytes nulos desde el cuelgue de la PC del 08/12); se reemplazo por {"abiertas": {}} |
| 09/12/2026 | qull/ejecutor_reddit.py | qull_ejecutor_reddit_2026-12-09_antes-de-guardado-atomico.py | guardar() escribe a un .tmp y reemplaza con os.replace (un corte ya no deja el estado roto) |
| 09/12/2026 | shorts/ibit_paper.py | ibit_paper_2026-12-09_antes-de-guardado-atomico.py | guardar estado a un .tmp y reemplazar con os.replace |
| 09/12/2026 | pilares/vivo.py | vivo_2026-12-09_antes-de-px1-sip.py | Modo sombra "SIP px1" (precio minimo $1 con datos SIP, calculado al cierre) |
| 09/12/2026 | pilares/segunda_pierna_bot.py | segunda_pierna_bot_2026-12-09_antes-de-paper-sp.py | Engancha el ejecutor paper sp- (pilares/ejecutor_sp.py) en las fechas de paper_sp_dias.txt |
| 09/12/2026 | ~/.claude/scheduled-tasks/ross-paper-reddit-diario/SKILL.md | tarea-ross-paper-reddit-diario_2026-12-09_antes-de-sp-paper.md | Bot sp- en paper: no tocar sus ordenes + linea en el informe |
