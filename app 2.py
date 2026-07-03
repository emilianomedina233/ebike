import streamlit as st
import pandas as pd
import requests
import plotly.express as px
from requests.exceptions import RequestException

# =====================================================
# Configuración de la página
# =====================================================
st.set_page_config(
    page_title="ECOBICI CDMX",
    page_icon="🚲",
    layout="wide"
)

# =====================================================
# Función para descargar datos
# =====================================================
@st.cache_data(ttl=300)  # Actualiza cada 5 minutos
def obtener_datos_ecobici():
    """
    Devuelve (tabla_final, timestamp) o lanza excepción si falla.
    """
    url_info = "https://gbfs.mex.lyftbikes.com/gbfs/en/station_information.json"
    url_status = "https://gbfs.mex.lyftbikes.com/gbfs/en/station_status.json"

    try:
        # Información de estaciones
        resp_info = requests.get(url_info, timeout=10)
        resp_info.raise_for_status()
        info_json = resp_info.json()
        df_info = pd.DataFrame(info_json["data"]["stations"])

        # Estado en tiempo real
        resp_status = requests.get(url_status, timeout=10)
        resp_status.raise_for_status()
        status_json = resp_status.json()
        df_status = pd.DataFrame(status_json["data"]["stations"])
    except RequestException as e:
        # Re-lanzar para que quien llame lo maneje (UI)
        raise RuntimeError(f"Error al descargar datos de ECOBICI: {e}")

    # Asegurar tipos y columnas mínimas
    df_info["station_id"] = df_info["station_id"].astype(str)
    df_status["station_id"] = df_status["station_id"].astype(str)

    tabla_final = pd.merge(
        df_info[["station_id", "name", "lat", "lon", "capacity"]],
        df_status[[
            "station_id",
            "num_bikes_available",
            "num_docks_available",
            "is_renting"
        ]],
        on="station_id",
        how="inner"
    )

    # Renombrar columnas
    tabla_final = tabla_final.rename(columns={
        "station_id": "ID",
        "name": "Nombre",
        "lat": "Latitud",
        "lon": "Longitud",
        "capacity": "Capacidad_Total",
        "num_bikes_available": "Bicis_Disponibles",
        "num_docks_available": "Puertos_Libres",
        "is_renting": "Operativa"
    })

    # Normalizar valores
    # Operativa puede venir como 0/1 o booleano
    tabla_final["Operativa"] = tabla_final["Operativa"].replace({True: 1, False: 0}).fillna(0).astype(int)
    tabla_final["Operativa"] = tabla_final["Operativa"].map({1: "Sí", 0: "No"})

    # Guardar tipos numéricos
    tabla_final["Bicis_Disponibles"] = pd.to_numeric(tabla_final["Bicis_Disponibles"], errors="coerce").fillna(0).astype(int)
    tabla_final["Puertos_Libres"] = pd.to_numeric(tabla_final["Puertos_Libres"], errors="coerce").fillna(0).astype(int)
    tabla_final["Capacidad_Total"] = pd.to_numeric(tabla_final["Capacidad_Total"], errors="coerce").fillna(0).astype(int)

    # Evitar filas con coordenadas faltantes
    tabla_final = tabla_final.dropna(subset=["Latitud", "Longitud"])

    timestamp = pd.Timestamp.now(tz="UTC")

    return tabla_final, timestamp

# =====================================================
# Interfaz: controles superiores
# =====================================================
st.title("🚲 Cicloestaciones ECOBICI CDMX")
st.markdown("Disponibilidad de bicicletas y estaciones en tiempo real.")

col_top_left, col_top_right = st.columns([3, 1])

with col_top_right:
    if st.button("Actualizar ahora"):
        # Limpiar cache y recargar datos abajo
        st.cache_data.clear()
        st.experimental_rerun()

# Cargar datos (con spinner y manejo de errores)
try:
    with st.spinner("Descargando datos de ECOBICI..."):
        df_ecobici, last_update = obtener_datos_ecobici()
except RuntimeError as e:
    st.error(str(e))
    st.stop()

# Mostrar última actualización en hora local (si quieres, cambiar zona)
st.caption(f"Última actualización (UTC): {last_update.strftime('%Y-%m-%d %H:%M:%S')}")

# =====================================================
# Métricas
# =====================================================
col1, col2, col3 = st.columns(3)

with col1:
    st.metric("Estaciones", len(df_ecobici))
with col2:
    st.metric("Bicicletas disponibles", int(df_ecobici["Bicis_Disponibles"].sum()))
with col3:
    st.metric("Puertos libres", int(df_ecobici["Puertos_Libres"].sum()))

# =====================================================
# Filtros laterales
# =====================================================
with st.sidebar:
    st.header("Filtros")
    solo_con_bicis = st.checkbox("Mostrar solo estaciones con bicicletas disponibles", value=False)
    operativa_selector = st.selectbox("Operativa", options=["Todas", "Sí", "No"], index=0)
    # Rango de capacidad
    min_cap = int(df_ecobici["Capacidad_Total"].min())
    max_cap = int(df_ecobici["Capacidad_Total"].max())
    capacidad_range = st.slider("Rango de capacidad", min_value=min_cap, max_value=max_cap, value=(min_cap, max_cap))
    # Búsqueda por nombre
    texto_busqueda = st.text_input("Buscar por nombre (texto libre)")

# Aplicar filtros
df_filtrado = df_ecobici.copy()
if solo_con_bicis:
    df_filtrado = df_filtrado[df_filtrado["Bicis_Disponibles"] > 0]

if operativa_selector != "Todas":
    df_filtrado = df_filtrado[df_filtrado["Operativa"] == operativa_selector]

df_filtrado = df_filtrado[
    (df_filtrado["Capacidad_Total"] >= capacidad_range[0]) &
    (df_filtrado["Capacidad_Total"] <= capacidad_range[1])
]

if texto_busqueda:
    df_filtrado = df_filtrado[df_filtrado["Nombre"].str.contains(texto_busqueda, case=False, na=False)]

# =====================================================
# Mapa
# =====================================================
if not df_filtrado.empty:
    fig = px.scatter_mapbox(
        df_filtrado,
        lat="Latitud",
        lon="Longitud",
        hover_name="Nombre",
        hover_data={
            "Bicis_Disponibles": True,
            "Puertos_Libres": True,
            "Capacidad_Total": True,
            "Latitud": False,
            "Longitud": False
        },
        color="Bicis_Disponibles",
        size="Capacidad_Total",
        color_continuous_scale="Viridis",
        size_max=15,
        zoom=11,
        height=700
    )
    fig.update_layout(
        mapbox_style="open-street-map",
        margin={"r":0, "t":0, "l":0, "b":0}
    )
    st.plotly_chart(fig, use_container_width=True)
else:
    st.info("No hay estaciones que cumplan los filtros seleccionados.")

# =====================================================
# Tabla de datos y descarga
# =====================================================
st.subheader("Datos de las estaciones")
st.dataframe(df_filtrado.reset_index(drop=True), use_container_width=True)

csv_bytes = df_filtrado.to_csv(index=False).encode("utf-8")
st.download_button(
    label="Descargar CSV",
    data=csv_bytes,
    file_name="ecobici_estaciones.csv",
    mime="text/csv"
)