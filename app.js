/* Dashboard Web Estatico - SENA Centro ASTIN (Titulada Virtual) */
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
