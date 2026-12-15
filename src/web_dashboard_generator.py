"""Generador del Dashboard Web Estático Reescribible (GitHub Pages).

Produce un sitio 100% estático que se regenera tras cada escaneo rutinario.
Por defecto se publica en la raíz del repositorio (la misma carpeta que sirve
GitHub Pages), pero `generar_sitio()` acepta cualquier carpeta destino:

    index.html            maquetado responsive (Tailwind CSS, paleta SENA)
    app.js                logica ES6: fetch de data_dashboard.json
    data_dashboard.json   dataset consolidado reescrito por la canalizacion
    assets/echarts.min.js libreria grafica local (si esta vendored)
    CNAME | .nojekyll     configuracion lista para GitHub Pages

El dataset incluye identificaciones y nombres reales (sin tokenizar), tal como
los entrega el pipeline; el sitio se publica solo en el repositorio interno.
"""

from __future__ import annotations

import json
import logging
import shutil
import unicodedata
from datetime import datetime
from pathlib import Path
from typing import Optional

log = logging.getLogger("astin.dashboard")

# Paleta institucional SENA
PALETA_DEFAULT = {
    "verde": "#006633",
    "azul": "#2F5496",
    "amarillo": "#FDC300",
    "rojo": "#B3261E",
    "oscuro": "#00304D",
    "gris": "#5B6B7F",
}

ESTADO_COLORES = {
    "Al Día": "#39A900",
    "Incompleto": "#FDC300",
    "Rechazado": "#B3261E",
    "En Revisión": "#7A5AF8",
    "Sin Carpeta": "#00304D",
}

HALLAZGO_CLAVES = [
    ("bitacoras_incompletas", "Bitácoras mensuales incompletas"),
    ("sin_firma_instructor", "Falta firma del instructor (F-023)"),
    ("sin_firma_aprendiz", "Falta firma del aprendiz (F-023)"),
    ("sin_firma_empresa", "Falta firma del co-formador (F-023)"),
    ("arl_invalida", "ARL inválida (fecha posterior al inicio)"),
    ("sin_certificado_arl", "Sin certificado de afiliación ARL"),
    ("sin_f165", "Falta Formato GFPI-F-165"),
    ("f165_sin_aval", "F-165 sin visto bueno de Coordinación"),
    ("sin_carta_empresa", "Pendiente carta de certificación empresarial"),
    ("sin_carpeta", "Sin carpeta de evidencias en OneDrive"),
]


def _verdadero(valor) -> bool:
    if isinstance(valor, str):
        return valor.strip().upper() == "TRUE"
    return bool(valor)


def _entero(valor) -> int:
    try:
        return int(valor)
    except (TypeError, ValueError):
        return 0


def _clave_programa(programa: str) -> str:
    """Clave de agrupacion insensible a tildes, mayusculas y espacios."""
    texto = unicodedata.normalize("NFKD", programa or "")
    texto = "".join(c for c in texto if not unicodedata.combining(c))
    return " ".join(texto.upper().split())


def estado_dashboard(fila: dict) -> str:
    """Convierte el estado de auditoria a la etiqueta del dashboard."""
    if str(fila.get("MOTIVO_ESTADO", "")).upper() == "SIN_CARPETA_EVIDENCIAS":
        return "Sin Carpeta"
    estado = str(fila.get("ESTADO_AUDITORIA", "") or "").strip().upper()
    mapa = {
        "AL_DIA": "Al Día",
        "INCOMPLETO": "Incompleto",
        "RECHAZADO": "Rechazado",
        "EN_REVISION": "En Revisión",
    }
    return mapa.get(estado, estado or "En Revisión")


def construir_dataset(filas: list[dict], titulo: str = "", subtitulo: str = "",
                      fuente: str = "", paleta: Optional[dict] = None,
                      bitacoras_requeridas: int = 6) -> dict:
    """Consolida las filas de auditoria en el dataset del dashboard web.

    Args:
        filas: filas del esquema de revision_auditoria.csv (identidades sin tokenizar,
        es decir, valores reales de NUMERO_DOCUMENTO y NOMBRE_APRENDIZ).
        titulo/subtitulo/fuente: metadatos del sitio.
        paleta: colores institucionales (defecto paleta SENA).
        bitacoras_requeridas: seguimientos mensuales esperados (6 por directiva).
    """
    paleta = paleta or PALETA_DEFAULT
    aprendices: list[dict] = []
    contadores: dict[str, dict] = {}
    omitidos = 0
    etiquetas_programa: dict[str, str] = {}

    def _bump(contenedor: dict, clave: str, campo: str) -> None:
        contenedor.setdefault(clave, {"total": 0, "al_dia": 0, "incompleto": 0,
                                      "rechazado": 0, "en_revision": 0, "sin_carpeta": 0})
        contenedor[clave]["total"] += 1
        contenedor[clave][campo] += 1

    hallazgos: dict[str, int] = {clave: 0 for clave, _etiqueta in HALLAZGO_CLAVES}
    instructores: set[str] = set()
    total_alertas_arl = 0
    total_alertas_firmas = 0

    for fila in filas:
        identificacion = str(fila.get("NUMERO_DOCUMENTO", "") or "").strip()
        nombre = str(fila.get("NOMBRE_APRENDIZ", "") or "").strip()
        # El tablero publica solo identidades reales: una fila sin identificar o
        # con tokens del maestro cifrado se conserva en el CSV para revision
        # manual, pero nunca se muestra en el sitio.
        if (not identificacion or identificacion == "SIN_IDENTIFICAR"
                or "TKN_" in identificacion or "TKN_" in nombre):
            omitidos += 1
            continue

        estado = estado_dashboard(fila)
        campo_estado = {
            "Al Día": "al_dia",
            "Incompleto": "incompleto",
            "Rechazado": "rechazado",
            "En Revisión": "en_revision",
            "Sin Carpeta": "sin_carpeta",
        }.get(estado, "en_revision")

        programa_original = (str(fila.get("PROGRAMA_FORMACION", "") or "").strip()
                             or "Sin programa")
        programa = etiquetas_programa.setdefault(
            _clave_programa(programa_original), programa_original)
        ficha = str(fila.get("FICHA_FORMACION", "") or "").strip() or "Sin ficha"
        _bump(contadores.setdefault("programas", {}), programa, campo_estado)
        _bump(contadores.setdefault("fichas", {}), f"{ficha}|{programa}", campo_estado)

        # Hallazgos por tipologia
        arl_no_aplica = _verdadero(fila.get("ARL_NO_APLICA", "FALSE"))
        bitacoras = _entero(fila.get("BITACORAS_ENCONTRADAS", 0))
        if bitacoras < bitacoras_requeridas:
            hallazgos["bitacoras_incompletas"] += 1
        if _verdadero(fila.get("F023_EXISTE", "FALSE")) and not _verdadero(fila.get("F023_FIRMA_INSTRUCTOR", "FALSE")):
            hallazgos["sin_firma_instructor"] += 1
            total_alertas_firmas += 1
        if _verdadero(fila.get("F023_EXISTE", "FALSE")) and not _verdadero(fila.get("F023_FIRMA_APRENDIZ", "FALSE")):
            hallazgos["sin_firma_aprendiz"] += 1
        if _verdadero(fila.get("F023_EXISTE", "FALSE")) and not _verdadero(fila.get("F023_FIRMA_EMPRESA", "FALSE")):
            hallazgos["sin_firma_empresa"] += 1
        if not arl_no_aplica and not _verdadero(fila.get("ARL_VALIDA", "FALSE")):
            hallazgos["arl_invalida"] += 1
            total_alertas_arl += 1
        if not arl_no_aplica and not _verdadero(fila.get("ARL_EXISTE", "FALSE")):
            hallazgos["sin_certificado_arl"] += 1
        if not _verdadero(fila.get("F165_EXISTE", "FALSE")):
            hallazgos["sin_f165"] += 1
        elif not _verdadero(fila.get("F165_FIRMADO", "FALSE")):
            hallazgos["f165_sin_aval"] += 1
        if not _verdadero(fila.get("CARTA_EMPRESA_EXISTE", "FALSE")):
            hallazgos["sin_carta_empresa"] += 1
        if estado == "Sin Carpeta":
            hallazgos["sin_carpeta"] += 1

        instructor = str(fila.get("INSTRUCTOR_SEGUIMIENTO", "") or "").strip()
        if instructor:
            instructores.add(instructor)

        aprendices.append({
            "identificacion": str(fila.get("NUMERO_DOCUMENTO", "") or ""),
            "nombre": str(fila.get("NOMBRE_APRENDIZ", "") or ""),
            "programa": programa,
            "ficha": ficha,
            "alternativa": str(fila.get("ALTERNATIVA_REGISTRADA", "") or ""),
            "estado": estado,
            "bitacoras_cargadas": bitacoras,
            "bitacoras_faltantes": max(0, bitacoras_requeridas - bitacoras),
            "firma_f023": _verdadero(fila.get("F023_FIRMA_INSTRUCTOR", "FALSE")),
            "arl_valida": _verdadero(fila.get("ARL_VALIDA", "FALSE")),
            "arl_estado": ("No aplica" if arl_no_aplica else
                           ("Válida" if _verdadero(fila.get("ARL_VALIDA", "FALSE"))
                            else "Inconsistencia")),
            "instructor": instructor,
            "observaciones": str(fila.get("OBSERVACIONES_COORDINADOR", "") or ""),
            "fecha_escaneo": str(fila.get("FECHA_AUDITORIA", "") or ""),
            "sin_carpeta": estado == "Sin Carpeta",
        })

    if omitidos:
        log.warning("Dashboard: %d fila(s) sin identificacion o con tokens se "
                    "omiten del sitio y quedan solo en el CSV.", omitidos)

    total = len(aprendices)
    al_dia = sum(1 for a in aprendices if a["estado"] == "Al Día")
    sin_carpeta = sum(1 for a in aprendices if a["estado"] == "Sin Carpeta")
    incompletos = sum(1 for a in aprendices if a["estado"] == "Incompleto")

    def _serie(claves: dict, orden: list[str]) -> list[dict]:
        salida = []
        for clave in orden:
            datos = claves.get(clave)
            if not datos:
                continue
            total_grupo = datos["total"]
            etiqueta = clave.split("|")[0]
            salida.append({
                "etiqueta": etiqueta,
                "total": total_grupo,
                "al_dia": datos["al_dia"],
                "incompleto": datos["incompleto"],
                "rechazado": datos["rechazado"],
                "en_revision": datos["en_revision"],
                "sin_carpeta": datos["sin_carpeta"],
                "pct_cumplimiento": round(100.0 * datos["al_dia"] / total_grupo, 1)
                if total_grupo else 0.0,
            })
        return salida

    programas = _serie(contadores.get("programas", {}),
                       sorted(contadores.get("programas", {}).keys()))
    fichas = _serie(contadores.get("fichas", {}),
                    sorted(contadores.get("fichas", {}).keys()))

    dataset = {
        "metadata": {
            "generado": datetime.now().isoformat(timespec="seconds"),
            "ultima_actualizacion": max(
                (str(f.get("FECHA_AUDITORIA", "") or "") for f in filas), default=""
            ),
            "titulo": titulo or "Auditoría Documental de Etapa Productiva",
            "subtitulo": subtitulo or "ETAPA PRODUCTIVA  |  CENTRO ASTIN · SENA",
            "fuente": fuente,
            "paleta": paleta,
            "bitacoras_requeridas": bitacoras_requeridas,
        },
        "kpis": {
            "total_aprendices": total,
            "al_dia": al_dia,
            "pct_cumplimiento": round(100.0 * al_dia / total, 1) if total else 0.0,
            "incompletos": incompletos,
            "sin_carpeta": sin_carpeta,
            "en_revision": sum(1 for a in aprendices if a["estado"] == "En Revisión"),
            "rechazados": sum(1 for a in aprendices if a["estado"] == "Rechazado"),
            "alertas_arl": total_alertas_arl,
            "alertas_firmas": total_alertas_firmas,
            "alertas_criticas": total_alertas_arl + total_alertas_firmas,
        },
        "por_programa": programas,
        "por_ficha": fichas,
        "hallazgos": [{"hallazgo": etiqueta, "cantidad": hallazgos[clave]}
                      for clave, etiqueta in HALLAZGO_CLAVES],
        "instructores": sorted(instructores),
        "aprendices": aprendices,
    }
    return dataset


def escribir_dataset(dataset: dict, ruta: str | Path) -> Path:
    """Escribe data_dashboard.json (UTF-8, indentado)."""
    ruta = Path(ruta)
    ruta.parent.mkdir(parents=True, exist_ok=True)
    with ruta.open("w", encoding="utf-8") as fh:
        json.dump(dataset, fh, ensure_ascii=False, indent=2)
    log.info("Dataset del dashboard escrito: %s", ruta)
    return ruta


def _copiar_activos(dist_dir: Path, plantillas: Path) -> None:
    """Copia las librerias vendored (echarts) desde la carpeta de plantillas."""
    destino = dist_dir / "assets"
    destino.mkdir(parents=True, exist_ok=True)
    origen = plantillas / "assets"
    if origen.exists():
        for archivo in origen.iterdir():
            if archivo.is_file():
                shutil.copy2(str(archivo), str(destino / archivo.name))
                log.debug("Activo copiado: %s", archivo.name)


def _referencia_echarts(dist_dir: Path) -> str:
    """Devuelve la referencia a ECharts: local si esta vendored, si no CDN."""
    if (dist_dir / "assets" / "echarts.min.js").exists():
        return "assets/echarts.min.js"
    return "https://cdn.jsdelivr.net/npm/echarts@5.5.1/dist/echarts.min.js"


# ---------------------------------------------------------------------------
# Plantillas del sitio
# ---------------------------------------------------------------------------
PLANTILLA_INDEX = """<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>__TITULO__</title>
<script>
/* IMPORTANTE: la configuracion de Tailwind DEBE definirse ANTES de cargar el
   CDN; de lo contrario los colores personalizados no se registran y los
   elementos quedan sin fondo (texto blanco sobre fondo blanco). */
tailwind.config = { theme: { extend: { colors: {
  sena: '__COLOR_VERDE__', senaazul: '__COLOR_AZUL__', senaamarillo: '__COLOR_AMARILLO__',
  senarojo: '__COLOR_ROJO__', senaoscuro: '__COLOR_OSCURO__'
} } } };
</script>
<script src="https://cdn.tailwindcss.com"></script>
<script src="__ECHARTS__"></script>
<script>
/* Datos embebidos como respaldo: al abrir el archivo localmente (file://)
   el navegador bloquea fetch(), por lo que el dashboard usa esta copia.
   Al servirse por HTTP (GitHub Pages) app.js prefiere data_dashboard.json. */
window.__DATOS_DASHBOARD__ = __DATOS_EMBEBIDOS__;
</script>
<style>
  /* Fondo y tipografia alineados con el tema SENA ASTIN 2026 del informe PBI */
  body { font-family: 'Segoe UI', system-ui, sans-serif; background: #F6F6F6; color: #00304D; }
  .kpi-valor { font-size: 1.9rem; font-weight: 800; line-height: 1.1; }
  .chip { display: inline-block; padding: 2px 10px; border-radius: 999px; font-size: .72rem; font-weight: 600; }
  #tabla-seguimiento tbody tr:nth-child(even) { background: #F6F6F6; }
  #tabla-seguimiento tbody tr:hover { background: #EAF1F6; }
  .oculto { display: none !important; }
</style>
</head>
<body class="bg-slate-100 text-slate-800">

<!-- Encabezado institucional (mismo esquema del informe Power BI:
     fondo #00304D, isotipo SENA-ASTIN, titulo blanco, subtitulo #D8E7EC) -->
<header style="background:#00304D; box-shadow:0 2px 6px rgba(0,0,0,.25)">
  <div class="max-w-7xl mx-auto px-6 py-4 flex items-center gap-4">
    <img src="assets/isotipo_sena_astin.png" alt="SENA ASTIN"
         class="w-14 h-14 rounded-full object-contain bg-white p-1 shrink-0"
         onerror="this.style.display='none';document.getElementById('isotipo-fallback').style.display='flex';">
    <div id="isotipo-fallback" class="w-14 h-14 rounded-full bg-white/15 border-2 border-white/60 items-center justify-center font-black text-white shrink-0" style="display:none">SENA</div>
    <div class="min-w-0">
      <h1 class="text-xl md:text-2xl font-bold leading-tight"
          style="color:#FFFFFF; font-family:'Segoe UI Semibold', 'Segoe UI', sans-serif;">AUDITORÍA DOCUMENTAL</h1>
      <p class="text-xs md:text-sm" style="color:#D8E7EC">__SUBTITULO__</p>
      <p class="text-[11px] mt-1 font-medium" style="color:#FDC300">Última actualización: <span id="ultima-actualizacion">—</span></p>
    </div>
  </div>
</header>

<main class="max-w-7xl mx-auto px-6 py-8 space-y-8">

  <!-- KPI -->
  <section id="kpis" class="grid grid-cols-2 md:grid-cols-3 xl:grid-cols-6 gap-4"></section>

  <!-- Graficos -->
  <section class="grid grid-cols-1 lg:grid-cols-2 gap-6">
    <div class="bg-white rounded-xl shadow p-5 border border-slate-200">
      <h2 class="font-semibold text-senaoscuro mb-2">Cumplimiento por Programa</h2>
      <div id="grafico-programa" class="h-80 w-full"></div>
    </div>
    <div class="bg-white rounded-xl shadow p-5 border border-slate-200">
      <h2 class="font-semibold text-senaoscuro mb-2">Tipología de Hallazgos</h2>
      <div id="grafico-hallazgos" class="h-80 w-full"></div>
    </div>
  </section>

  <section class="bg-white rounded-xl shadow p-5 border border-slate-200">
    <h2 class="font-semibold text-senaoscuro mb-2">Cumplimiento por Ficha</h2>
    <div id="grafico-ficha" class="h-96 w-full"></div>
  </section>

  <!-- Seguimiento -->
  <section class="bg-white rounded-xl shadow p-5 border border-slate-200">
    <div class="flex flex-wrap items-center gap-3 mb-4">
      <h2 class="font-semibold text-senaoscuro mr-auto">Seguimiento por Aprendiz</h2>
      <input id="buscador" type="search" placeholder="Buscar aprendiz, ficha, observación…"
             class="border border-slate-300 rounded-lg px-3 py-2 text-sm w-72 focus:outline-none focus:ring-2 focus:ring-sena">
      <select id="filtro-programa" class="border border-slate-300 rounded-lg px-3 py-2 text-sm bg-white"></select>
      <select id="filtro-ficha" class="border border-slate-300 rounded-lg px-3 py-2 text-sm bg-white"></select>
      <select id="filtro-estado" class="border border-slate-300 rounded-lg px-3 py-2 text-sm bg-white"></select>
      <select id="filtro-instructor" class="border border-slate-300 rounded-lg px-3 py-2 text-sm bg-white"></select>
    </div>
    <div class="overflow-x-auto max-h-[75vh] overflow-y-auto">
      <table id="tabla-seguimiento" class="w-full text-sm">
        <thead class="sticky top-0" style="background:#00304D; color:#FFFFFF">
          <tr>
            <th class="px-3 py-2 text-left">Identificación</th>
            <th class="px-3 py-2 text-left">Aprendiz</th>
            <th class="px-3 py-2 text-left">Programa</th>
            <th class="px-3 py-2 text-left">Ficha</th>
            <th class="px-3 py-2 text-left">Alternativa</th>
            <th class="px-3 py-2 text-left">Estado</th>
            <th class="px-3 py-2 text-center">Bitácoras</th>
            <th class="px-3 py-2 text-center">Firma F-023</th>
            <th class="px-3 py-2 text-center">ARL</th>
            <th class="px-3 py-2 text-left min-w-[360px]">Observaciones / recomendaciones</th>
          </tr>
        </thead>
        <tbody></tbody>
      </table>
    </div>
    <p id="contador-registros" class="text-xs text-slate-500 mt-3"></p>
  </section>

</main>

<footer style="background:#00304D; color:#D8E7EC" class="text-xs text-center py-4">
  Sistema Automatizado de Auditoría Documental de Etapa Productiva · SENA Centro ASTIN · Generado automáticamente por la canalización Python
</footer>

<script src="app.js"></script>
</body>
</html>
"""

PLANTILLA_APP_JS = r"""/* Dashboard Web Estatico - SENA Centro ASTIN (Titulada Virtual) */
"use strict";

const COLORES_ESTADO = {
  "Al Día": "#39A900",
  "Incompleto": "#FDC300",
  "Rechazado": "#B3261E",
  "En Revisión": "#7A5AF8",
  "Sin Carpeta": "#00304D",
};

let DATOS = null;

async function iniciar() {
  let datos = null;
  try {
    const respuesta = await fetch("data_dashboard.json?v=" + Date.now(), { cache: "no-store" });
    if (!respuesta.ok) throw new Error("HTTP " + respuesta.status);
    datos = await respuesta.json();
  } catch (error) {
    // Apertura local (file://) o error de red: usar los datos embebidos
    datos = window.__DATOS_DASHBOARD__ || null;
  }
  if (!datos) {
    document.getElementById("ultima-actualizacion").textContent =
      "No se pudo cargar data_dashboard.json";
    return;
  }
  DATOS = datos;
  document.getElementById("ultima-actualizacion").textContent =
    DATOS.metadata.ultima_actualizacion || DATOS.metadata.generado || "—";

  renderizarKPIs();
  poblarFiltros();
  renderizarTabla();
  renderizarGraficos();
  document.getElementById("buscador").addEventListener("input", renderizarTabla);
  ["filtro-programa", "filtro-ficha", "filtro-estado", "filtro-instructor"]
    .forEach((id) => document.getElementById(id).addEventListener("change", renderizarTabla));
}

function kpi(titulo, valor, sub, color) {
  return `<div class="bg-white rounded-xl shadow p-4 border-t-4" style="border-color:${color}">
    <div class="text-[11px] uppercase tracking-wide text-slate-500">${titulo}</div>
    <div class="kpi-valor" style="color:${color}">${valor}</div>
    <div class="text-xs text-slate-500">${sub}</div>
  </div>`;
}

function renderizarKPIs() {
  const k = DATOS.kpis;
  const p = DATOS.metadata.paleta || {};
  const contenedor = document.getElementById("kpis");
  contenedor.innerHTML = [
    kpi("Aprendices en EP", k.total_aprendices, "expedientes en seguimiento", p.oscuro || "#00304D"),
    kpi("Cumplimiento documental", k.pct_cumplimiento + "%", k.al_dia + " expedientes al día", p.verde || "#006633"),
    kpi("Al día", k.al_dia, "expedientes completos", "#39A900"),
    kpi("Incompletos", k.incompletos, "con hallazgos pendientes", p.amarillo || "#FDC300"),
    kpi("Sin carpeta", k.sin_carpeta, "sin evidencias en OneDrive", p.oscuro || "#00304D"),
    kpi("Alertas críticas", k.alertas_criticas, "ARL: " + k.alertas_arl + " · Firmas: " + k.alertas_firmas, p.rojo || "#B3261E"),
  ].join("");
}

function poblarFiltros() {
  const programas = [...new Set(DATOS.aprendices.map((a) => a.programa))].sort();
  const fichas = [...new Set(DATOS.aprendices.map((a) => a.ficha))].sort();
  const estados = [...new Set(DATOS.aprendices.map((a) => a.estado))].sort();
  const instructores = [...new Set(DATOS.aprendices.map((a) => a.instructor).filter(Boolean))].sort();

  const llenar = (id, valores, etiquetaTodos) => {
    const select = document.getElementById(id);
    select.innerHTML = `<option value="">${etiquetaTodos}</option>` +
      valores.map((v) => `<option value="${v}">${v}</option>`).join("");
  };
  llenar("filtro-programa", programas, "Todos los programas");
  llenar("filtro-ficha", fichas, "Todas las fichas");
  llenar("filtro-estado", estados, "Todos los estados");
  llenar("filtro-instructor", instructores, "Todos los instructores");
}

function renderizarTabla() {
  const texto = document.getElementById("buscador").value.trim().toLowerCase();
  const fPrograma = document.getElementById("filtro-programa").value;
  const fFicha = document.getElementById("filtro-ficha").value;
  const fEstado = document.getElementById("filtro-estado").value;
  const fInstructor = document.getElementById("filtro-instructor").value;

  const filas = DATOS.aprendices.filter((a) => {
    if (fPrograma && a.programa !== fPrograma) return false;
    if (fFicha && a.ficha !== fFicha) return false;
    if (fEstado && a.estado !== fEstado) return false;
    if (fInstructor && a.instructor !== fInstructor) return false;
    if (texto) {
      const objetivo = [a.identificacion, a.nombre, a.ficha, a.programa, a.observaciones]
        .join(" ").toLowerCase();
      if (!objetivo.includes(texto)) return false;
    }
    return true;
  });

  const cuerpo = document.querySelector("#tabla-seguimiento tbody");
  cuerpo.innerHTML = filas.map((a) => {
    const color = COLORES_ESTADO[a.estado] || "#666";
    const obs = a.observaciones || "—";
    const obsHtml = obs.split(" | ").map((parte) =>
      `<div>${parte.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;")}</div>`
    ).join("");
    return `<tr class="align-top border-t border-slate-100">
      <td class="px-3 py-2 font-mono">${a.identificacion}</td>
      <td class="px-3 py-2">${a.nombre || "—"}</td>
      <td class="px-3 py-2">${a.programa}</td>
      <td class="px-3 py-2">${a.ficha}</td>
      <td class="px-3 py-2">${a.alternativa || "—"}</td>
      <td class="px-3 py-2"><span class="chip text-white" style="background:${color}">${a.estado}</span></td>
      <td class="px-3 py-2 text-center">${a.bitacoras_cargadas}/${DATOS.metadata.bitacoras_requeridas || 6}</td>
      <td class="px-3 py-2 text-center">${a.firma_f023 ? "✔" : "✘"}</td>
      <td class="px-3 py-2 text-center">${a.arl_estado}</td>
      <td class="px-3 py-2 text-slate-600 min-w-[360px] max-w-[560px] whitespace-normal break-words leading-relaxed space-y-1">${obsHtml}</td>
    </tr>`;
  }).join("");

  document.getElementById("contador-registros").textContent =
    filas.length + " de " + DATOS.aprendices.length + " registros";
}

function opcionesBase(paleta) {
  return {
    color: ["#39A900", paleta.amarillo || "#FDC300", paleta.rojo || "#B3261E",
            "#7A5AF8", paleta.oscuro || "#00304D"],
    textStyle: { fontFamily: "'Segoe UI', sans-serif" },
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" } },
  };
}

function renderizarGraficos() {
  if (typeof echarts === "undefined") {
    document.querySelectorAll("[id^='grafico-']").forEach((el) => {
      el.innerHTML = "<p class='text-sm text-slate-500'>Librería de gráficos no disponible.</p>";
    });
    return;
  }
  const paleta = DATOS.metadata.paleta || {};

  // Cumplimiento por programa (barras horizontales apiladas)
  const programas = DATOS.por_programa.sort((a, b) => b.total - a.total).slice(0, 12).reverse();
  const graficoPrograma = echarts.init(document.getElementById("grafico-programa"));
  graficoPrograma.setOption({
    ...opcionesBase(paleta),
    legend: { bottom: 0 },
    grid: { left: 180, right: 20, top: 10, bottom: 40 },
    xAxis: { type: "value" },
    yAxis: { type: "category", data: programas.map((p) => p.etiqueta) },
    series: [
      { name: "Al día", type: "bar", stack: "t", data: programas.map((p) => p.al_dia), itemStyle: { color: "#39A900" } },
      { name: "Incompleto", type: "bar", stack: "t", data: programas.map((p) => p.incompleto), itemStyle: { color: paleta.amarillo || "#FDC300" } },
      { name: "Rechazado", type: "bar", stack: "t", data: programas.map((p) => p.rechazado), itemStyle: { color: paleta.rojo || "#B3261E" } },
      { name: "Sin carpeta", type: "bar", stack: "t", data: programas.map((p) => p.sin_carpeta), itemStyle: { color: paleta.oscuro || "#00304D" } },
    ],
  });

  // Tipologia de hallazgos (dona con etiquetas legibles)
  // - Leyenda horizontal al pie (nombres completos, con scroll si hace falta)
  // - Etiquetas externas CORTAS (solo el conteo), alineadas con su linea guia
  // - hideOverlap oculta automaticamente las etiquetas que aun se solapen
  // - Las porciones muy pequenas no muestran etiqueta externa (solo leyenda)
  const hallazgos = DATOS.hallazgos.filter((h) => h.cantidad > 0);
  const graficoHallazgos = echarts.init(document.getElementById("grafico-hallazgos"));
  graficoHallazgos.setOption({
    ...opcionesBase(paleta),
    tooltip: {
      trigger: "item",
      formatter: (p) => "<b>" + p.name + "</b><br/>" + p.value + " aprendices (" + p.percent + "%)",
    },
    legend: {
      orient: "horizontal",
      bottom: 0,
      left: "center",
      type: "scroll",
      icon: "circle",
      itemWidth: 10,
      itemHeight: 10,
      textStyle: { fontSize: 11, color: "#00304D" },
      formatter: (nombre) => (nombre.length > 34 ? nombre.slice(0, 33) + "…" : nombre),
    },
    series: [{
      name: "Hallazgos",
      type: "pie",
      radius: ["38%", "62%"],
      center: ["50%", "44%"],
      minShowLabelAngle: 14,      // porciones pequenas: solo leyenda
      avoidLabelOverlap: true,
      data: hallazgos.map((h) => ({ name: h.hallazgo, value: h.cantidad })),
      label: {
        show: true,
        position: "outside",
        alignTo: "labelLine",
        formatter: "{c}",
        color: "#00304D",
        fontSize: 11,
        fontWeight: "bold",
      },
      labelLine: { length: 14, length2: 10, smooth: true, lineStyle: { color: "#9AA8B8" } },
      labelLayout: { hideOverlap: true },
      emphasis: { scaleSize: 6 },
    }],
  });

  // Cumplimiento por ficha (barras)
  const fichas = DATOS.por_ficha.sort((a, b) => b.total - a.total).slice(0, 15);
  const graficoFicha = echarts.init(document.getElementById("grafico-ficha"));
  graficoFicha.setOption({
    ...opcionesBase(paleta),
    legend: { bottom: 0 },
    grid: { left: 50, right: 20, top: 30, bottom: 60 },
    xAxis: { type: "category", data: fichas.map((f) => f.etiqueta), axisLabel: { rotate: 35 } },
    yAxis: { type: "value" },
    series: [
      { name: "Al día", type: "bar", stack: "t", data: fichas.map((f) => f.al_dia), itemStyle: { color: "#39A900" } },
      { name: "Incompleto", type: "bar", stack: "t", data: fichas.map((f) => f.incompleto), itemStyle: { color: paleta.amarillo || "#FDC300" } },
      { name: "Sin carpeta", type: "bar", stack: "t", data: fichas.map((f) => f.sin_carpeta), itemStyle: { color: paleta.oscuro || "#00304D" } },
    ],
  });
}

document.addEventListener("DOMContentLoaded", iniciar);
"""

ARCHIVO_README_DESPLIEGUE = """# Despliegue del Dashboard Web en GitHub Pages

El dashboard estático (`index.html`, `app.js`, `data_dashboard.json` y `assets/`)
se genera en la raíz del repositorio. Un workflow de GitHub Actions publica
**solo esos archivos**, no el código fuente ni los CSV internos.

## Configuración (una sola vez)

1. En GitHub: Settings > Pages > Build and deployment > Source: **GitHub Actions**.
2. El workflow `.github/workflows/pages.yml` se ejecuta en cada push a `main` y
   también puede lanzarse manualmente desde la pestaña Actions.
3. Para dominio propio, escribe el dominio en el archivo `CNAME` y configura el
   registro DNS correspondiente.
4. El archivo `.nojekyll` evita el procesamiento de Jekyll.

## Actualización

Cada ejecución de la canalización (escaneo rutinario) reescribe
`data_dashboard.json`, `index.html` y `app.js` en la raíz. Al hacer commit/push,
el workflow prepara un artefacto con esos archivos y sus activos y lo despliega.

## Protección de datos

El artefacto publicado contiene únicamente el dashboard y sus activos. Los
archivos internos (`main.py`, `config.json`, `output/`, `logs/`, `tests/`) no se
publican en el sitio.

El dataset incluye identificaciones y nombres reales porque el tablero es de uso
interno de la Coordinación Académica. El repositorio es público: cualquier
persona con la URL puede consultar el dashboard. Si los datos deben restringirse,
usa un repositorio privado con GitHub Enterprise o un hosting con autenticación.
"""


def generar_sitio(dataset: dict, dist_dir: str | Path,
                  plantillas_dir: Optional[str | Path] = None) -> list[Path]:
    """Genera (o reescribe) el sitio estatico completo en /dist/.

    Returns:
        Lista de archivos generados.
    """
    dist_dir = Path(dist_dir)
    dist_dir.mkdir(parents=True, exist_ok=True)

    paleta = dataset.get("metadata", {}).get("paleta", PALETA_DEFAULT)
    ruta_echarts = _referencia_echarts(dist_dir)

    # Las plantillas incluyen el isotipo y ECharts vendored. Se copian siempre
    # para que el sitio quede autocontenido, aunque no se configure plantillas_dir.
    plantillas = (Path(plantillas_dir) if plantillas_dir
                  else Path(__file__).resolve().parent.parent / "templates")
    _copiar_activos(dist_dir, plantillas)
    ruta_echarts = _referencia_echarts(dist_dir)

    escritos: list[Path] = []
    escritos.append(escribir_dataset(dataset, dist_dir / "data_dashboard.json"))

    # Datos embebidos en el HTML (respaldo para apertura local file://).
    # Se escapa "</" para que el JSON no cierre el <script> prematuramente.
    datos_embebidos = json.dumps(dataset, ensure_ascii=False).replace("</", "<\\/")

    sustituciones = {
        "__TITULO__": dataset["metadata"].get("titulo", "Auditoría Documental"),
        "__SUBTITULO__": dataset["metadata"].get("subtitulo", ""),
        "__COLOR_VERDE__": paleta.get("verde", "#006633"),
        "__COLOR_AZUL__": paleta.get("azul", "#2F5496"),
        "__COLOR_AMARILLO__": paleta.get("amarillo", "#FDC300"),
        "__COLOR_ROJO__": paleta.get("rojo", "#B3261E"),
        "__COLOR_OSCURO__": paleta.get("oscuro", "#00304D"),
        "__ECHARTS__": ruta_echarts,
        "__DATOS_EMBEBIDOS__": datos_embebidos,
    }

    index_html = PLANTILLA_INDEX
    for clave, valor in sustituciones.items():
        index_html = index_html.replace(clave, str(valor))

    ruta_index = dist_dir / "index.html"
    ruta_index.write_text(index_html, encoding="utf-8")
    escritos.append(ruta_index)

    ruta_app = dist_dir / "app.js"
    ruta_app.write_text(PLANTILLA_APP_JS, encoding="utf-8")
    escritos.append(ruta_app)

    for nombre, contenido in (
        ("CNAME", ""),
        (".nojekyll", ""),
        ("README_DESPLIEGUE.md", ARCHIVO_README_DESPLIEGUE),
    ):
        ruta = dist_dir / nombre
        ruta.write_text(contenido, encoding="utf-8")
        escritos.append(ruta)

    log.info("Sitio estatico generado en %s (%d archivos).", dist_dir, len(escritos))
    return escritos
