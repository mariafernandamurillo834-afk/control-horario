import io
import re
import unicodedata
from datetime import datetime, time, timedelta

import pandas as pd
import streamlit as st

st.set_page_config(page_title="CONTROL HORARIO", page_icon="🕒", layout="wide")

DAYS = ["Lunes", "Martes", "Miércoles", "Jueves", "Viernes", "Sábado", "Domingo"]
DAY_MAP = {d.lower(): i for i, d in enumerate(DAYS)}
DAY_MAP.update({str(i): i for i in range(7)})

ALIASES = {
    "time": ["tiempo", "fecha y hora", "fecha hora", "timestamp", "datetime"],
    "user_id": ["id de usuario", "id usuario", "usuario id", "employee id", "id"],
    "name": ["nombre", "name"],
    "surname": ["apellido", "apellidos", "surname", "last name"],
    "status": ["estado", "status", "tipo de marcacion", "tipo"],
    "notes": ["notas", "nota", "observaciones", "novedad", "comments"],
}

def norm(value):
    value = unicodedata.normalize("NFKD", str(value)).encode("ascii", "ignore").decode("ascii").lower()
    return re.sub(r"[^a-z0-9]+", "", value)

def find_col(df, key):
    cols = {norm(c): c for c in df.columns}
    for alias in ALIASES[key]:
        if norm(alias) in cols:
            return cols[norm(alias)]
    for n, original in cols.items():
        if any(norm(alias) in n for alias in ALIASES[key]):
            return original
    return None

def employee_id(value):
    if pd.isna(value):
        return ""
    if isinstance(value, float) and value.is_integer():
        return str(int(value))
    return str(value).strip()

def read_report(upload):
    if upload.name.lower().endswith(".csv"):
        try:
            raw = pd.read_csv(upload)
        except UnicodeDecodeError:
            upload.seek(0)
            raw = pd.read_csv(upload, encoding="latin-1")
    else:
        raw = pd.read_excel(upload)
    mapping = {key: find_col(raw, key) for key in ALIASES}
    if not mapping["time"] or not mapping["status"]:
        raise ValueError("No encontré las columnas de fecha/hora y estado. Revisa que el reporte incluya 'Tiempo' y 'Estado'.")
    out = pd.DataFrame()
    out["fecha_hora"] = pd.to_datetime(raw[mapping["time"]], errors="coerce", dayfirst=True)
    out["id"] = raw[mapping["user_id"]].map(employee_id) if mapping["user_id"] else ""
    first = raw[mapping["name"]].fillna("").astype(str).str.strip() if mapping["name"] else pd.Series("", index=raw.index)
    last = raw[mapping["surname"]].fillna("").astype(str).str.strip() if mapping["surname"] else pd.Series("", index=raw.index)
    out["empleado"] = (first + " " + last).str.strip()
    out["estado"] = raw[mapping["status"]].fillna("").astype(str).str.strip()
    out["notas"] = raw[mapping["notes"]].fillna("").astype(str).str.strip() if mapping["notes"] else ""
    out["fila_origen"] = range(2, len(out) + 2)
    out["fecha"] = out["fecha_hora"].dt.date
    return out, raw, mapping

def default_mapping(statuses):
    defaults = {
        "entrada": "Inicio",
        "salida": "Fin",
        "salida a descanso": "Fin",
        "regreso descanso": "Inicio",
        "entrada t.e.": "Inicio",
    }
    rows = []
    for status in sorted(statuses):
        rows.append({"Estado del reporte": status, "Interpretación": defaults.get(status.lower(), "Sin asignar")})
    return pd.DataFrame(rows)

def parse_clock(value):
    if pd.isna(value) or str(value).strip() == "":
        return None
    if isinstance(value, time):
        return value
    if isinstance(value, datetime):
        return value.time()
    try:
        return pd.to_datetime(str(value)).time()
    except Exception:
        return None

def schedule_template(employees):
    rows = []
    for _, emp in employees.iterrows():
        for day_num, day in enumerate(DAYS):
            rows.append({
                "ID de Usuario": emp["id"],
                "Empleado": emp["empleado"],
                "Día": day,
                "Entrada": "",
                "Inicio descanso": "",
                "Fin descanso": "",
                "Salida": "",
                "Tolerancia (min)": 0,
            })
    return pd.DataFrame(rows)

def normalize_schedule(sched):
    required = ["ID de Usuario", "Día", "Entrada", "Salida"]
    missing = [c for c in required if c not in sched.columns]
    if missing:
        raise ValueError("Al horario le faltan columnas obligatorias: " + ", ".join(missing))
    s = sched.copy()
    s["ID de Usuario"] = s["ID de Usuario"].map(employee_id)
    s["_dia"] = s["Día"].astype(str).str.strip().str.lower().map(DAY_MAP)
    for col in ["Entrada", "Inicio descanso", "Fin descanso", "Salida"]:
        if col not in s.columns:
            s[col] = ""
        s[col] = s[col].map(parse_clock)
    if "Tolerancia (min)" not in s.columns:
        s["Tolerancia (min)"] = 0
    s["Tolerancia (min)"] = pd.to_numeric(s["Tolerancia (min)"], errors="coerce").fillna(0).clip(0, 240)
    return s

def expected_minutes(row):
    start, end = row["Entrada"], row["Salida"]
    if start is None or end is None:
        return None
    base = (datetime.combine(datetime.today(), end) - datetime.combine(datetime.today(), start)).total_seconds() / 60
    b1, b2 = row.get("Inicio descanso"), row.get("Fin descanso")
    if b1 is not None and b2 is not None:
        base -= (datetime.combine(datetime.today(), b2) - datetime.combine(datetime.today(), b1)).total_seconds() / 60
    return max(0, base)

def calculate(report, mapping_df, schedule):
    mapping = dict(zip(mapping_df["Estado del reporte"], mapping_df["Interpretación"]))
    valid = report[report["fecha_hora"].notna()].copy()
    exceptions = []
    # Novedades exportadas sin usuario o sin marcación real.
    for _, r in report.iterrows():
        if r["notas"] and (not r["id"] or pd.isna(r["fecha_hora"]) or r["fecha_hora"].time() == time(0, 0)):
            exceptions.append({"Fecha": str(r["fecha"]) if pd.notna(r["fecha"]) else "", "ID": r["id"], "Empleado": r["empleado"], "Novedad": r["notas"], "Detalle": "Novedad del archivo sin una marcación horaria utilizable", "Fila Excel": r["fila_origen"]})
    valid = valid[(valid["id"] != "") & (valid["estado"] != "")].copy()
    valid["interpretacion"] = valid["estado"].map(mapping).fillna("Sin asignar")
    valid = valid.sort_values(["id", "fecha_hora", "fila_origen"])
    # Identifica duplicados muy próximos sin borrarlos silenciosamente.
    duplicate_idx = set()
    for _, grp in valid.groupby(["id", "fecha"]):
        prev = None
        for idx, r in grp.iterrows():
            if prev is not None and (r["fecha_hora"] - prev).total_seconds() <= 60:
                duplicate_idx.add(idx)
                exceptions.append({"Fecha": str(r["fecha"]), "ID": r["id"], "Empleado": r["empleado"], "Novedad": "Marcación posiblemente duplicada", "Detalle": f"{r['estado']} a menos de 60 segundos de otra marcación", "Fila Excel": r["fila_origen"]})
            prev = r["fecha_hora"]

    sch = normalize_schedule(schedule) if schedule is not None and len(schedule) else pd.DataFrame()
    schedule_lookup = {}
    if not sch.empty:
        for _, r in sch.iterrows():
            if r["ID de Usuario"] and pd.notna(r["_dia"]):
                schedule_lookup[(r["ID de Usuario"], int(r["_dia"]))] = r

    daily = []
    for (emp_id, date), grp in valid.groupby(["id", "fecha"]):
        grp = grp.sort_values("fecha_hora")
        name = next((x for x in grp["empleado"] if x), emp_id)
        open_start = None
        intervals = []
        day_issues = []
        for idx, r in grp.iterrows():
            kind = r["interpretacion"]
            if idx in duplicate_idx:
                day_issues.append("Posible duplicado")
            if kind == "Sin asignar":
                day_issues.append(f"Estado sin configurar: {r['estado']}")
                continue
            if kind == "Inicio":
                if open_start is not None:
                    # Interpret a consecutive start as closing the prior interval.
                    # Then the next start begins a fresh interval, avoiding the
                    # prior bug where the earlier worked block was discarded.
                    minutes = (r["fecha_hora"] - open_start).total_seconds() / 60
                    if minutes < 0:
                        day_issues.append("Secuencia horaria inválida")
                    else:
                        intervals.append((open_start, r["fecha_hora"], minutes))
                        day_issues.append("Marcación consecutiva interpretada como fin de intervalo")
                    open_start = None
                else:
                    open_start = r["fecha_hora"]
            elif kind == "Fin":
                if open_start is None:
                    day_issues.append("Salida sin inicio correspondiente")
                else:
                    minutes = (r["fecha_hora"] - open_start).total_seconds() / 60
                    if minutes < 0:
                        day_issues.append("Secuencia horaria inválida")
                    else:
                        intervals.append((open_start, r["fecha_hora"], minutes))
                    open_start = None
        if open_start is not None:
            day_issues.append("Falta la marcación de fin")
        actual = sum(x[2] for x in intervals)
        weekday = date.weekday()
        sr = schedule_lookup.get((emp_id, weekday))
        planned = expected_minutes(sr) if sr is not None else None
        complete = len(day_issues) == 0 and len(intervals) > 0
        late = ""
        early = ""
        balance = None
        if sr is not None and intervals:
            tolerance = int(sr["Tolerancia (min)"])
            late_delta = (intervals[0][0].time().hour*60 + intervals[0][0].time().minute) - (sr["Entrada"].hour*60 + sr["Entrada"].minute)
            late = max(0, late_delta - tolerance)
            if sr["Salida"] is not None:
                early_delta = (sr["Salida"].hour*60 + sr["Salida"].minute) - (intervals[-1][1].time().hour*60 + intervals[-1][1].time().minute)
                early = max(0, early_delta)
            if complete and planned is not None:
                balance = actual - planned
        status = "Completo" if complete else "Revisar"
        if sr is None:
            status += " · Sin horario"
        daily.append({
            "Fecha": date, "Día": DAYS[weekday], "ID de Usuario": emp_id, "Empleado": name,
            "Horas trabajadas": round(actual/60, 2) if intervals else 0,
            "Horas programadas": round(planned/60, 2) if planned is not None else None,
            "Diferencia (h)": round(balance/60, 2) if balance is not None else None,
            "Llegada tarde (min)": late if late != "" else None,
            "Salida anticipada (min)": early if early != "" else None,
            "Estado": status, "Novedades": "; ".join(sorted(set(day_issues))),
            "Intervalos válidos": len(intervals),
        })
        for issue in sorted(set(day_issues)):
            exceptions.append({"Fecha": str(date), "ID": emp_id, "Empleado": name, "Novedad": issue, "Detalle": "Revisar marcaciones originales antes de cerrar el periodo", "Fila Excel": ""})
    return pd.DataFrame(daily), pd.DataFrame(exceptions), valid

def to_excel(daily, exceptions, schedule, mapping):
    buffer = io.BytesIO()
    with pd.ExcelWriter(buffer, engine="openpyxl") as writer:
        daily.to_excel(writer, index=False, sheet_name="Detalle diario")
        if not daily.empty:
            monthly = daily.copy()
            monthly["Mes"] = pd.to_datetime(monthly["Fecha"]).dt.to_period("M").astype(str)
            monthly.groupby(["Mes", "ID de Usuario", "Empleado"], dropna=False).agg(
                Dias=("Fecha", "count"), Horas_trabajadas=("Horas trabajadas", "sum"),
                Horas_programadas=("Horas programadas", "sum"), Diferencia_h=("Diferencia (h)", "sum")
            ).reset_index().to_excel(writer, index=False, sheet_name="Resumen mensual")
        exceptions.to_excel(writer, index=False, sheet_name="Novedades")
        schedule.to_excel(writer, index=False, sheet_name="Horarios")
        mapping.to_excel(writer, index=False, sheet_name="Estados")
    buffer.seek(0)
    return buffer.getvalue()

st.title("🕒 CONTROL HORARIO")
st.caption("Procesamiento de marcaciones ZKTeco para múltiples empleados y horarios personalizados.")
with st.sidebar:
    st.header("Centro de control")
    st.write("1. Carga el reporte")
    st.write("2. Configura los estados")
    st.write("3. Asigna horarios por empleado")
    st.write("4. Revisa y exporta")
    st.divider()
    st.caption("Las jornadas incompletas no se cierran automáticamente. Las diferencias son informativas y deben revisarse con la programación aprobada.")

tab1, tab2, tab3 = st.tabs(["📥 Procesar marcaciones", "🗓️ Horarios por empleado", "📘 Guía y plantilla"])

with tab1:
    uploaded = st.file_uploader("Sube el reporte original de ZKTeco", type=["xlsx", "xls", "csv"], key="report")
    if uploaded:
        try:
            report, raw, detected = read_report(uploaded)
            employees = report[report["id"] != ""][["id", "empleado"]].drop_duplicates().sort_values(["id", "empleado"])
            st.success(f"Archivo leído: {len(report)} filas · {len(employees)} empleados identificados")
            st.dataframe(raw.head(12), use_container_width=True)
            st.subheader("Configura cómo interpretar cada estado")
            statuses = sorted(report.loc[report["estado"] != "", "estado"].unique().tolist())
            if "mapping_data" not in st.session_state or st.session_state.get("mapping_statuses") != statuses:
                st.session_state.mapping_data = default_mapping(statuses)
                st.session_state.mapping_statuses = statuses
            mapping_df = st.data_editor(
                st.session_state.mapping_data, use_container_width=True, hide_index=True,
                column_config={"Estado del reporte": st.column_config.TextColumn(disabled=True),
                               "Interpretación": st.column_config.SelectboxColumn(options=["Inicio", "Fin", "Sin asignar"], required=True)},
                key="mapping_editor"
            )
            unresolved = mapping_df[mapping_df["Interpretación"] == "Sin asignar"]["Estado del reporte"].tolist()
            if unresolved:
                st.warning("Hay estados sin configurar: " + ", ".join(unresolved) + ". Asígnales Inicio, Fin o Sin asignar antes de cerrar el cálculo.")
            st.subheader("Horarios de los empleados")
            st.caption("Carga una plantilla de horarios completada o configura los horarios en la pestaña correspondiente. Se usa el ID de ZKTeco para asociar cada persona.")
            schedule_upload = st.file_uploader("Cargar archivo de horarios (opcional)", type=["xlsx", "csv"], key="schedule_upload")
            schedule_df = None
            if schedule_upload:
                schedule_df = pd.read_csv(schedule_upload) if schedule_upload.name.lower().endswith(".csv") else pd.read_excel(schedule_upload)
                st.session_state.schedule_data = schedule_df
            elif "schedule_data" in st.session_state:
                schedule_df = st.session_state.schedule_data
            if schedule_df is None:
                st.info("Todavía no has cargado horarios. Puedes descargarlos y completarlos en la pestaña «Horarios por empleado».")
            if st.button("Calcular horas y detectar novedades", type="primary", use_container_width=True):
                try:
                    if schedule_df is None:
                        schedule_df = pd.DataFrame(columns=["ID de Usuario","Empleado","Día","Entrada","Inicio descanso","Fin descanso","Salida","Tolerancia (min)"])
                    daily, exceptions, valid = calculate(report, mapping_df, schedule_df)
                    st.session_state.daily_result = daily
                    st.session_state.exception_result = exceptions
                    st.session_state.last_report_name = uploaded.name
                    st.session_state.last_mapping = mapping_df
                    st.session_state.last_schedule = schedule_df
                except Exception as e:
                    st.error(f"No fue posible calcular: {e}")
            if "daily_result" in st.session_state:
                daily = st.session_state.daily_result
                exceptions = st.session_state.exception_result
                st.divider()
                st.subheader("Resultado del procesamiento")
                c1,c2,c3,c4 = st.columns(4)
                c1.metric("Días procesados", len(daily))
                c2.metric("Empleados", daily["ID de Usuario"].nunique() if not daily.empty else 0)
                c3.metric("Días para revisar", int((daily["Estado"].str.startswith("Revisar")).sum()) if not daily.empty else 0)
                c4.metric("Novedades", len(exceptions))
                st.dataframe(daily, use_container_width=True, hide_index=True)
                with st.expander("Ver novedades detectadas", expanded=True):
                    if exceptions.empty:
                        st.success("No se detectaron novedades con las reglas actuales.")
                    else:
                        st.dataframe(exceptions, use_container_width=True, hide_index=True)
                st.download_button("📊 Descargar informe completo en Excel", to_excel(daily, exceptions, st.session_state.last_schedule, st.session_state.last_mapping),
                                   file_name="informe_control_horario.xlsx",
                                   mime="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                                   use_container_width=True)
        except Exception as e:
            st.error(f"No se pudo leer el archivo: {e}")

with tab2:
    st.subheader("Configura la jornada individual de cada empleado")
    st.write("Cada fila representa un día de la semana para una persona. Deja vacíos los días que no trabaja.")
    emp_file = st.file_uploader("Carga el reporte ZKTeco para generar la lista de empleados", type=["xlsx","xls","csv"], key="employees_for_schedule")
    if emp_file:
        try:
            emp_report, _, _ = read_report(emp_file)
            emp_list = emp_report[emp_report["id"] != ""][["id","empleado"]].drop_duplicates().rename(columns={"id":"ID de Usuario"})
            if "schedule_data" not in st.session_state or st.button("Regenerar plantilla de horarios"):
                st.session_state.schedule_data = schedule_template(emp_list)
        except Exception as e:
            st.error(str(e))
    if "schedule_data" in st.session_state:
        edited = st.data_editor(st.session_state.schedule_data, num_rows="dynamic", use_container_width=True, hide_index=True,
            column_config={
                "Día": st.column_config.SelectboxColumn(options=DAYS, required=True),
                "Entrada": st.column_config.TextColumn(help="Formato HH:MM, por ejemplo 08:00"),
                "Inicio descanso": st.column_config.TextColumn(help="Opcional. Ejemplo 12:00"),
                "Fin descanso": st.column_config.TextColumn(help="Opcional. Ejemplo 13:00"),
                "Salida": st.column_config.TextColumn(help="Formato HH:MM, por ejemplo 17:00"),
                "Tolerancia (min)": st.column_config.NumberColumn(min_value=0, max_value=240, step=1),
            }, key="schedule_editor")
        st.session_state.schedule_data = edited
        buf = io.BytesIO()
        with pd.ExcelWriter(buf, engine="openpyxl") as writer:
            edited.to_excel(writer, index=False, sheet_name="Horarios")
        st.download_button("⬇️ Descargar plantilla de horarios", buf.getvalue(), "plantilla_horarios_empleados.xlsx",
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")
    else:
        st.info("Carga un reporte ZKTeco arriba para crear una plantilla con todos los empleados detectados.")

with tab3:
    st.subheader("Cómo empezar")
    st.markdown("""
1. Descarga el reporte de marcaciones desde ZKTeco en Excel o CSV.
2. En «Horarios por empleado», carga el reporte para crear una plantilla.
3. Completa la entrada, salida y, si aplica, inicio y fin del descanso de cada día trabajado.
4. Descarga la plantilla y consérvala para reutilizarla. Puedes volver a cargarla en la pestaña de procesamiento.
5. En «Procesar marcaciones», carga el reporte, revisa la interpretación de cada estado y calcula.
6. Revisa las jornadas incompletas, duplicados y notas antes de validar el periodo.
7. Descarga el informe Excel con detalle diario, resumen mensual y novedades.

**Importante:** el sistema no inventa marcaciones faltantes. Si hay una jornada incompleta, muestra los intervalos confirmados y la deja pendiente de revisión. La diferencia frente al horario es informativa; no clasifica automáticamente horas extras, recargos, ausencias ni sanciones legales.
""")
    st.info("El sistema utiliza el ID de usuario de ZKTeco como identificador principal. Verifica que sea único y estable para cada empleado.")
