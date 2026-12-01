# CONTROL HORARIO

Aplicación independiente desarrollada con Streamlit para procesar reportes de marcaciones ZKTeco de múltiples empleados y horarios individuales por día de la semana.

## Funcionalidades
- Carga de reportes Excel (.xlsx, .xls) y CSV.
- Identificación de empleados mediante el ID de usuario de ZKTeco.
- Configuración de cada estado como Inicio, Fin o Sin asignar.
- Plantillas de horarios individuales por empleado y día de la semana.
- Cálculo de intervalos confirmados, horas trabajadas y comparación informativa con el horario.
- Detección de marcaciones duplicadas, entradas o salidas faltantes y novedades.
- Exportación de detalle diario, resumen mensual, horarios y novedades a Excel.

## Ejecutar localmente
```bash
pip install -r requirements.txt
streamlit run app.py
```

## Despliegue en Streamlit Community Cloud
- Repositorio: `mariafernandamurillo834-afk/control-horario`
- Rama: `main`
- Archivo principal: `app.py`

## Uso
1. Descarga el reporte de marcaciones desde ZKTeco.
2. En «Horarios por empleado», carga el reporte para generar la plantilla.
3. Completa la entrada, salida y descansos de cada día trabajado.
4. Descarga y conserva la plantilla para reutilizarla.
5. En «Procesar marcaciones», carga el reporte y revisa la interpretación de cada estado.
6. Calcula, revisa las novedades y descarga el informe Excel.

## Criterios y limitaciones
- No inventa marcaciones faltantes; las jornadas incompletas quedan pendientes de revisión.
- Los estados sin configurar deben revisarse antes de interpretar los resultados.
- Las diferencias frente al horario son informativas. La aplicación no liquida automáticamente horas extras, recargos, ausencias, sanciones ni nómina.
- Verifica que el ID de ZKTeco sea único y estable para cada empleado.
- Los horarios y resultados cargados se mantienen en la sesión de la aplicación; descarga y conserva las plantillas e informes para no perderlos.

## Privacidad
Este repositorio es público y contiene únicamente código. No subas reportes reales, nombres, identificaciones, horarios personales ni información confidencial de empleados a GitHub. Usa datos ficticios o anonimizados para pruebas.
