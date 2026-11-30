const els = {
  configured: document.getElementById("cameras-configured"),
  online: document.getElementById("online-now"),
  offline: document.getElementById("offline-now"),
  lastCycle: document.getElementById("last-cycle"),
  lastCycleDuration: document.getElementById("last-cycle-duration"),
  refreshNote: document.getElementById("refresh-note"),
  criticalChip: document.getElementById("critical-chip"),
  criticalCount: document.getElementById("critical-count"),
  deviceModal: document.getElementById("device-modal"),
  deviceModalClose: document.getElementById("device-modal-close"),
  deviceModalKicker: document.getElementById("device-modal-kicker"),
  deviceModalTitle: document.getElementById("device-modal-title"),
  deviceModalNote: document.getElementById("device-modal-note"),
  deviceModalRiskLabel: document.getElementById("device-modal-risk-label"),
  deviceModalStatus: document.getElementById("device-modal-status"),
  deviceModalIp: document.getElementById("device-modal-ip"),
  deviceModalOfflineRow: document.getElementById("device-modal-offline-row"),
  deviceModalOffline: document.getElementById("device-modal-offline"),
  deviceModalCheck: document.getElementById("device-modal-check"),
  deviceModalChange: document.getElementById("device-modal-change"),
  deviceModalReason: document.getElementById("device-modal-reason"),
  deviceModalDelete: document.getElementById("device-modal-delete"),
  deviceModalFeedback: document.getElementById("device-modal-feedback"),
  deviceModalView: document.getElementById("device-modal-view"),
  deviceModalEdit: document.getElementById("device-modal-edit"),
  deviceModalActionsView: document.getElementById("device-modal-actions-view"),
  deviceModalActionsEdit: document.getElementById("device-modal-actions-edit"),
  deviceModalEditBtn: document.getElementById("device-modal-edit-btn"),
  deviceModalSaveBtn: document.getElementById("device-modal-save-btn"),
  deviceModalCancelBtn: document.getElementById("device-modal-cancel-btn"),
  deviceModalEditId: document.getElementById("device-modal-edit-id"),
  deviceModalEditIp: document.getElementById("device-modal-edit-ip"),
  deviceModalEditRtsp: document.getElementById("device-modal-edit-rtsp"),
  deviceModalEditRtspField: document.getElementById("device-modal-edit-rtsp-field"),
  deviceForm: document.getElementById("device-form"),
  deviceType: document.getElementById("device-type"),
  deviceId: document.getElementById("device-id"),
  deviceIp: document.getElementById("device-ip"),
  deviceRtspUrl: document.getElementById("device-rtsp-url"),
  deviceRtspField: document.getElementById("device-rtsp-field"),
  deviceSubmit: document.getElementById("device-submit"),
  deviceFeedback: document.getElementById("device-feedback"),
  deviceTypeNote: document.getElementById("device-type-note"),
  error: document.getElementById("error-banner"),
  availabilitySummary: document.getElementById("availability-summary"),
  availabilityBody: document.getElementById("availability-body"),
  tableFilterBar: document.getElementById("table-filter-bar"),
  tableShownCount: document.getElementById("table-shown-count"),
  tableTotalCount: document.getElementById("table-total-count"),
  windowSelect: document.getElementById("window-select"),
  thresholdUnstableAvailability: document.getElementById("threshold-unstable-availability"),
  slaForm: document.getElementById("sla-form"),
  slaInput: document.getElementById("sla-input"),
  slaSaveBtn: document.getElementById("sla-save-btn"),
  slaResetBtn: document.getElementById("sla-reset-btn"),
  slaFeedback: document.getElementById("sla-feedback"),
  timelineWindowSelect: document.getElementById("timeline-window-select"),
  timelineShowAll: document.getElementById("timeline-show-all"),
  timelineBody: document.getElementById("timeline-body"),
  timelinePeriod: document.getElementById("timeline-period"),
  incidentsWindowSelect: document.getElementById("incidents-window-select"),
  incidentsBody: document.getElementById("incidents-body"),
  incidentsCount: document.getElementById("incidents-count"),
  resetHistoryBtn: document.getElementById("reset-history-btn"),
};

function setIncidentsCount(text, kind = "neutral") {
  if (!els.incidentsCount) {
    return;
  }
  const tones = {
    neutral: "bg-slate-100 text-slate-600 border-slate-200",
    alert: "bg-rose-100 text-rose-700 border-rose-200",
    ok: "bg-emerald-100 text-emerald-700 border-emerald-200",
  };
  els.incidentsCount.className =
    `shrink-0 rounded-full text-xs font-semibold px-2.5 py-1 border ${tones[kind] || tones.neutral}`;
  els.incidentsCount.textContent = text;
}

const FEEDBACK_BASE = "text-sm font-medium";
const FEEDBACK_KINDS = {
  "": "text-slate-500",
  success: "text-emerald-600",
  error: "text-rose-600",
};

let camerasById = {};
let currentModalDeviceId = null;
let currentModalDeviceName = null;
let lastAvailabilityCameras = [];
let lastTimelinePayload = null;
let tableFilter = "all";

const TABLE_FILTER_PREDICATES = {
  all: () => true,
  oscilando: (c) => c.risk_status === "unstable",
  offline: (c) => c.current_status === "F",
  saudavel: (c) => c.risk_status === "healthy",
};

const FILTER_ACTIVE_CLASSES = ["bg-navy-900", "border-navy-900", "text-white"];
const FILTER_INACTIVE_CLASSES = ["bg-white", "border-slate-300", "text-slate-600", "hover:border-slate-400"];

function formatDate(value) {
  if (!value) {
    return "-";
  }

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return date.toLocaleString("pt-BR", {
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
  });
}

function formatShortDateTime(value) {
  if (!value) {
    return "-";
  }

  const date = new Date(value);
  if (Number.isNaN(date.getTime())) {
    return value;
  }

  return date.toLocaleString("pt-BR", {
    day: "2-digit",
    month: "2-digit",
    hour: "2-digit",
    minute: "2-digit",
  });
}

function cameraStatusClass(status) {
  if (status === "O") {
    return "online";
  }

  if (status === "F") {
    return "offline";
  }

  return "pending";
}

function cameraStatusText(status) {
  if (status === "O") {
    return "Online";
  }

  if (status === "F") {
    return "Offline";
  }

  return status || "Aguardando leitura";
}

function formatDuration(totalSeconds) {
  if (totalSeconds === null || totalSeconds === undefined) {
    return "-";
  }

  const seconds = Math.max(0, Number(totalSeconds));
  const days = Math.floor(seconds / 86400);
  const hours = Math.floor((seconds % 86400) / 3600);
  const minutes = Math.floor((seconds % 3600) / 60);

  if (days > 0) {
    return `${days}d ${hours}h ${minutes}min`;
  }

  if (hours > 0) {
    return `${hours}h ${minutes}min`;
  }

  return `${minutes}min`;
}

function formatPercent(value) {
  if (value === null || value === undefined) {
    return "Sem dados";
  }

  return `${Number(value).toFixed(2)}%`;
}

const REASON_LABELS = {
  ok: "OK",
  tcp: "Sem resposta na porta (TCP)",
  rtsp: "Sem resposta no protocolo RTSP",
  auth: "Credencial invalida (RTSP 401/403)",
  ping: "Sem resposta ao ICMP ping",
};

function formatReason(reason) {
  if (!reason) {
    return "-";
  }
  return REASON_LABELS[reason] || reason;
}

function formatCycleDuration(seconds) {
  if (seconds === null || seconds === undefined) {
    return "-";
  }

  const value = Number(seconds);
  if (Number.isNaN(value) || value < 0) {
    return "-";
  }

  if (value < 1) {
    return `${Math.round(value * 1000)} ms`;
  }

  if (value < 60) {
    return `${value.toFixed(2)} s`;
  }

  const minutes = Math.floor(value / 60);
  const rest = Math.round(value - minutes * 60);
  return `${minutes}min ${rest}s`;
}

function formatThresholdSeconds(seconds) {
  if (seconds === null || seconds === undefined) {
    return "-";
  }

  const value = Number(seconds);
  if (Number.isNaN(value) || value < 0) {
    return "-";
  }

  if (value < 60) {
    return `${value} s`;
  }

  if (value < 3600) {
    const minutes = value / 60;
    return `${Number.isInteger(minutes) ? minutes : minutes.toFixed(1)} min`;
  }

  const hours = value / 3600;
  return `${Number.isInteger(hours) ? hours : hours.toFixed(1)} h`;
}

function riskVisualClass(riskStatus) {
  if (riskStatus === "critical") {
    return "risk-critical";
  }

  if (riskStatus === "offline") {
    return "risk-offline";
  }

  if (riskStatus === "unstable") {
    return "risk-unstable";
  }

  if (riskStatus === "healthy") {
    return "risk-healthy";
  }

  return "risk-pending";
}

function formatDeviceType(value) {
  if (value === "camera") {
    return "Camera";
  }

  if (value === "access_control_panel") {
    return "Controlador de acesso";
  }

  if (value === "rf_antenna") {
    return "Antena RF";
  }

  return value || "-";
}

function setDeviceFeedback(message, kind = "") {
  els.deviceFeedback.textContent = message || "";
  const tone = FEEDBACK_KINDS[kind] || FEEDBACK_KINDS[""];
  els.deviceFeedback.className = `${FEEDBACK_BASE} ${tone}`;
}

function showElement(el) {
  el.classList.remove("hidden");
}

function hideElement(el) {
  el.classList.add("hidden");
}

// RTSP so faz sentido para camera. Controlador de acesso e' monitorado por
// ICMP ping (sem stream). Remover o `required` ao esconder e' obrigatorio:
// um campo required escondido trava o submit nativo do form.
function applyAddFormRtspVisibility() {
  const isCamera = (els.deviceType.value || "camera") === "camera";
  if (isCamera) {
    showElement(els.deviceRtspField);
    els.deviceRtspUrl.required = true;
  } else {
    hideElement(els.deviceRtspField);
    els.deviceRtspUrl.required = false;
    els.deviceRtspUrl.value = "";
  }
}

function applyModalRtspVisibility(deviceType) {
  if ((deviceType || "camera") === "camera") {
    showElement(els.deviceModalEditRtspField);
  } else {
    hideElement(els.deviceModalEditRtspField);
    els.deviceModalEditRtsp.value = "";
  }
}

function renderDeviceTypeOptions(payload) {
  const deviceTypes = payload.supported_device_types || [];
  if (!deviceTypes.length) {
    return;
  }

  const selected = els.deviceType.value || "camera";
  els.deviceType.innerHTML = deviceTypes.map((item) => {
    const selectedAttr = item.value === selected ? "selected" : "";
    const disabledAttr = item.implemented ? "" : "disabled";
    const suffix = item.implemented ? "" : " (em breve)";
    return `<option value="${item.value}" ${selectedAttr} ${disabledAttr}>${item.label}${suffix}</option>`;
  }).join("");

  const pendingTypes = deviceTypes.filter((item) => !item.implemented).map((item) => item.label);
  els.deviceTypeNote.textContent = pendingTypes.length
    ? `Camera e controlador de acesso ja sao monitorados. ${pendingTypes.join(" e ")} entram nas proximas fases.`
    : "Todos os tipos listados ja podem ser monitorados.";

  applyAddFormRtspVisibility();
}

function indexCamerasById(cameras) {
  camerasById = Object.fromEntries(cameras.map((camera) => [camera.id, camera]));
}

function renderAvailabilitySummary(payload) {
  const summary = payload.summary || {};
  const riskCounts = summary.risk_counts || {};

  els.availabilitySummary.innerHTML = `
    <p class="flex flex-wrap items-center gap-x-5 gap-y-1">
      <span><strong class="font-bold text-navy-900">${formatPercent(summary.availability_percent)}</strong> disponibilidade media</span>
      <span class="text-slate-300">&middot;</span>
      <span><strong class="font-bold text-rose-600">${riskCounts.offline ?? 0}</strong> offline</span>
      <span class="text-slate-300">&middot;</span>
      <span><strong class="font-bold text-amber-600">${riskCounts.unstable ?? 0}</strong> oscilando</span>
      <span class="text-slate-300">&middot;</span>
      <span><strong class="font-bold text-emerald-600">${riskCounts.healthy ?? 0}</strong> saudaveis</span>
      <span class="text-slate-300">&middot;</span>
      <span><strong class="font-bold text-slate-500">${riskCounts.pending ?? 0}</strong> sem leitura</span>
    </p>
  `;
}

function setModalFeedback(message, kind) {
  if (!els.deviceModalFeedback) {
    return;
  }
  const colorClass = FEEDBACK_KINDS[kind || ""] ?? FEEDBACK_KINDS[""];
  els.deviceModalFeedback.className = `text-xs min-h-[1rem] ${colorClass}`;
  els.deviceModalFeedback.textContent = message || "";
}

function setModalMode(mode) {
  // mode: "view" | "edit"
  const isEdit = mode === "edit";
  els.deviceModalView.classList.toggle("hidden", isEdit);
  els.deviceModalEdit.classList.toggle("hidden", !isEdit);
  els.deviceModalActionsView.classList.toggle("hidden", isEdit);
  els.deviceModalActionsView.classList.toggle("flex", !isEdit);
  els.deviceModalActionsEdit.classList.toggle("hidden", !isEdit);
  els.deviceModalActionsEdit.classList.toggle("flex", isEdit);
}

function closeDeviceModal() {
  els.deviceModal.classList.remove("flex");
  els.deviceModal.classList.add("hidden");
  els.deviceModal.setAttribute("aria-hidden", "true");
  currentModalDeviceId = null;
  currentModalDeviceName = null;
  setModalFeedback("", "");
  setModalMode("view");
}

function openDeviceModal(camera) {
  if (!camera) {
    return;
  }

  const isOffline = camera.offline_now || camera.current_status === "F";

  els.deviceModalKicker.textContent = camera.id !== (camera.name || camera.id)
    ? `Identificador interno: ${camera.id}`
    : "Detalhes do dispositivo";
  els.deviceModalTitle.textContent = camera.name || camera.id;
  els.deviceModalNote.textContent = camera.risk_note || "Ainda nao ha historico suficiente.";
  els.deviceModalRiskLabel.textContent = camera.risk_label || "Sem leitura";
  els.deviceModalStatus.textContent = camera.current_status === "F"
    ? "Offline"
    : camera.current_status === "O"
      ? "Online"
      : "Sem dado";
  els.deviceModalIp.textContent = camera.ip || "-";
  els.deviceModalOfflineRow.style.display = isOffline ? "" : "none";
  els.deviceModalOffline.textContent = isOffline ? formatDuration(camera.offline_duration_seconds) : "-";
  els.deviceModalCheck.textContent = formatDate(camera.last_check_utc);
  els.deviceModalChange.textContent = formatDate(camera.last_change_utc);
  els.deviceModalReason.textContent = formatReason(camera.current_reason || camera.reason);

  // Pre-popula inputs do modo edit com valores atuais (nome eh editavel,
  // id eh read-only mostrado pra referencia)
  els.deviceModalEditId.value = camera.name || camera.id || "";
  els.deviceModalEditIp.value = camera.ip || "";
  // rtsp_url nao vem em availability.cameras (e prudente: log/snapshot). Vai
  // ser preenchido sob demanda no enterEditMode via /devices.
  els.deviceModalEditRtsp.value = "";
  applyModalRtspVisibility(camera.device_type);

  currentModalDeviceId = camera.id;
  currentModalDeviceName = camera.name || camera.id;
  setModalFeedback("", "");
  if (els.deviceModalDelete) {
    els.deviceModalDelete.disabled = false;
  }
  setModalMode("view");

  els.deviceModal.classList.remove("hidden");
  els.deviceModal.classList.add("flex");
  els.deviceModal.setAttribute("aria-hidden", "false");
}

async function enterEditMode() {
  if (!currentModalDeviceId) {
    return;
  }
  setModalFeedback("Carregando dados atuais...", "");
  try {
    const payload = await fetchDevices();
    const current = (payload.devices || []).find((d) => d.id === currentModalDeviceId);
    if (!current) {
      throw new Error("Dispositivo nao encontrado.");
    }
    // /devices nao expoe rtsp_url (build_public_device_payload sanitiza).
    // Mostrar placeholder e tratar "deixar igual" via campo vazio no save.
    currentModalDeviceName = current.name || current.id;
    els.deviceModalEditId.value = currentModalDeviceName;
    els.deviceModalEditIp.value = current.ip || "";
    els.deviceModalEditRtsp.value = "";
    els.deviceModalEditRtsp.placeholder = "Deixe em branco para nao alterar";
    applyModalRtspVisibility(current.device_type);
    setModalFeedback("", "");
    setModalMode("edit");
    els.deviceModalEditId.focus();
    els.deviceModalEditId.select();
  } catch (error) {
    setModalFeedback(error.message || "Falha ao preparar edicao.", "error");
  }
}

function exitEditMode() {
  setModalFeedback("", "");
  setModalMode("view");
}

async function saveDeviceEdits() {
  if (!currentModalDeviceId) {
    return;
  }
  const newName = els.deviceModalEditId.value.trim();
  const newIp = els.deviceModalEditIp.value.trim();
  const newRtsp = els.deviceModalEditRtsp.value.trim();

  const partial = {};
  if (newName && newName !== currentModalDeviceName) {
    partial.name = newName;
  }
  if (newIp) {
    partial.ip = newIp;
  }
  if (newRtsp) {
    partial.rtsp_url = newRtsp;
  }

  if (Object.keys(partial).length === 0) {
    setModalFeedback("Nenhuma alteracao para salvar.", "");
    return;
  }

  els.deviceModalSaveBtn.disabled = true;
  els.deviceModalCancelBtn.disabled = true;
  setModalFeedback("Salvando...", "");

  try {
    await updateDevice(currentModalDeviceId, partial);
    closeDeviceModal();
    await refresh();
  } catch (error) {
    setModalFeedback(error.message || "Falha ao salvar alteracoes.", "error");
    els.deviceModalSaveBtn.disabled = false;
    els.deviceModalCancelBtn.disabled = false;
  }
}

function renderCriticalChip(cameras) {
  // Chip mostra contagem de dispositivos Oscilando (abaixo do SLA).
  // "Offline agora" ja eh visivel no KPI Offline do hero; nao duplicar.
  const unstableCount = (cameras || []).filter((c) => c.risk_status === "unstable").length;
  els.criticalCount.textContent = String(unstableCount);
  if (unstableCount > 0) {
    showElement(els.criticalChip);
  } else {
    hideElement(els.criticalChip);
  }
}

function renderAvailabilityTable(cameras) {
  lastAvailabilityCameras = cameras || [];
  const total = lastAvailabilityCameras.length;
  const predicate = TABLE_FILTER_PREDICATES[tableFilter] || TABLE_FILTER_PREDICATES.all;
  const filtered = lastAvailabilityCameras.filter(predicate);

  els.tableShownCount.textContent = String(filtered.length);
  els.tableTotalCount.textContent = String(total);

  if (!total) {
    els.availabilityBody.innerHTML = '<tr><td colspan="6" class="px-6 py-8 text-center text-sm text-slate-500">Nenhuma camera disponivel para o periodo selecionado.</td></tr>';
    return;
  }
  if (!filtered.length) {
    els.availabilityBody.innerHTML = `<tr><td colspan="6" class="px-6 py-8 text-center text-sm text-slate-500">Nenhuma camera no filtro '${tableFilter}'.</td></tr>`;
    return;
  }

  // Ordem de prioridade pro operador:
  // 1) Offline agora (acao imediata)
  // 2) Risco historico (Oscilando > Saudavel > Pending)
  // 3) Menor disponibilidade primeiro (dentro do mesmo bucket)
  const ranked = [...filtered].sort((left, right) => {
    const leftOffline = left.current_status === "F" ? 1 : 0;
    const rightOffline = right.current_status === "F" ? 1 : 0;
    if (leftOffline !== rightOffline) {
      return rightOffline - leftOffline;
    }

    const leftRisk = left.risk_score ?? -1;
    const rightRisk = right.risk_score ?? -1;
    if (leftRisk !== rightRisk) {
      return rightRisk - leftRisk;
    }

    const leftAvailability = left.availability_percent ?? -1;
    const rightAvailability = right.availability_percent ?? -1;
    if (leftAvailability !== rightAvailability) {
      return leftAvailability - rightAvailability;
    }

    return (right.offline_seconds ?? 0) - (left.offline_seconds ?? 0);
  });

  els.availabilityBody.innerHTML = ranked.map((camera) => {
    const statusClass = cameraStatusClass(camera.current_status);
    const availabilityValue = camera.availability_percent ?? 0;
    const riskClass = riskVisualClass(camera.risk_status);
    const coverageText = camera.coverage_percent === null || camera.coverage_percent === undefined
      ? "Sem cobertura"
      : `${Number(camera.coverage_percent).toFixed(2)}% da janela`;

    return `
      <tr class="${riskClass} hover:bg-slate-50/70 transition-colors cursor-pointer" data-device-id="${camera.id}">
        <td class="px-6 py-4 align-top">
          <strong class="block text-sm font-semibold text-navy-900">${camera.name || camera.id}</strong>
          <span class="text-xs font-mono text-slate-500">${camera.ip || "-"}</span>
        </td>
        <td class="px-6 py-4 align-top">
          <span class="severity-badge ${riskClass} inline-flex items-center px-2.5 py-1 rounded-full text-[11px] font-semibold">${camera.risk_label || "Sem leitura"}</span>
        </td>
        <td class="px-6 py-4 align-top">
          <strong class="status-dot ${statusClass} inline-flex items-center gap-1.5 text-sm font-semibold">${camera.current_status === "F" ? "Offline" : camera.current_status === "O" ? "Online" : "Sem dado"}</strong>
          <span class="block text-xs text-slate-500 mt-0.5">${formatReason(camera.current_reason)}</span>
        </td>
        <td class="px-6 py-4 align-top min-w-[180px]">
          <strong class="block text-sm font-semibold text-navy-900">${formatPercent(camera.availability_percent)}</strong>
          <div class="mt-1.5 h-1.5 w-full rounded-full bg-slate-200 overflow-hidden">
            <div class="meter-fill ${riskClass} h-full rounded-full" style="width: ${Math.max(0, Math.min(100, availabilityValue))}%;"></div>
          </div>
          <span class="block mt-1 text-[11px] text-slate-500">${coverageText}</span>
        </td>
        <td class="px-6 py-4 align-top text-sm text-slate-700">${camera.outage_count ?? 0}</td>
        <td class="px-6 py-4 align-top max-w-md">
          <div class="text-sm text-slate-700">${camera.risk_note || "Sem historico suficiente"}</div>
          <div class="text-xs text-slate-500 mt-0.5">${camera.offline_now ? `Offline ha ${formatDuration(camera.offline_duration_seconds)}` : `Ultima mudanca: ${formatDate(camera.last_change_utc)}`}</div>
        </td>
      </tr>
    `;
  }).join("");
}

async function fetchDevices() {
  const response = await fetch("/devices");
  if (!response.ok) {
    throw new Error("Falha ao consultar os dispositivos configurados.");
  }

  return response.json();
}

async function createDevice(payload) {
  const response = await fetch("/devices", {
    method: "POST",
    headers: {
      "Content-Type": "application/json",
    },
    body: JSON.stringify(payload),
  });

  if (!response.ok) {
    let detail = "Falha ao salvar o dispositivo.";
    try {
      const result = await response.json();
      detail = result.detail || detail;
    } catch (_) {
      // resposta nao e JSON (ex: 500 Internal Server Error)
    }
    throw new Error(detail);
  }

  return response.json();
}

async function deleteDevice(deviceId) {
  const response = await fetch(`/devices/${encodeURIComponent(deviceId)}`, {
    method: "DELETE",
  });

  if (!response.ok) {
    let detail = "Falha ao excluir o dispositivo.";
    try {
      const result = await response.json();
      detail = result.detail || detail;
    } catch (_) {
      // resposta nao e JSON
    }
    throw new Error(detail);
  }

  return response.json();
}

async function updateDevice(deviceId, partial) {
  const response = await fetch(`/devices/${encodeURIComponent(deviceId)}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(partial),
  });

  if (!response.ok) {
    let detail = "Falha ao salvar as alteracoes.";
    try {
      const result = await response.json();
      detail = result.detail || detail;
    } catch (_) {
      // resposta nao e JSON
    }
    throw new Error(detail);
  }

  return response.json();
}

async function fetchAvailability(windowValue) {
  const response = await fetch(`/report/availability?window=${encodeURIComponent(windowValue)}`);
  if (!response.ok) {
    throw new Error("Falha ao consultar o relatorio de disponibilidade.");
  }

  return response.json();
}

async function fetchRiskThresholds() {
  const response = await fetch("/config/risk-thresholds");
  if (!response.ok) {
    throw new Error("Falha ao consultar limiares de risco.");
  }

  return response.json();
}

function renderRiskThresholds(payload) {
  const t = payload?.thresholds || {};
  const sla = t.unstable_availability_percent;
  els.thresholdUnstableAvailability.textContent = sla !== undefined ? `${sla}%` : "-";
  if (els.slaInput && sla !== undefined) {
    els.slaInput.value = sla;
  }
}

async function updateRiskThresholds(partial) {
  const response = await fetch("/config/risk-thresholds", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(partial),
  });
  if (!response.ok) {
    let detail = "Falha ao salvar SLA.";
    try {
      const result = await response.json();
      detail = result.detail || detail;
    } catch (_) {
      // resposta nao eh JSON
    }
    throw new Error(detail);
  }
  return response.json();
}

async function resetRiskThresholds() {
  const response = await fetch("/config/risk-thresholds", { method: "DELETE" });
  if (!response.ok) {
    let detail = "Falha ao restaurar SLA padrao.";
    try {
      const result = await response.json();
      detail = result.detail || detail;
    } catch (_) {
      // resposta nao eh JSON
    }
    throw new Error(detail);
  }
  return response.json();
}

function setSlaFeedback(message, kind) {
  const colorClass = FEEDBACK_KINDS[kind || ""] ?? FEEDBACK_KINDS[""];
  els.slaFeedback.className = `text-xs ${colorClass}`;
  els.slaFeedback.textContent = message || "";
}

async function loadRiskThresholds() {
  try {
    const payload = await fetchRiskThresholds();
    renderRiskThresholds(payload);
  } catch (error) {
    els.thresholdUnstableAvailability.textContent = "-";
  }
}

async function fetchTimeline(windowValue) {
  const response = await fetch(`/report/timeline?window=${encodeURIComponent(windowValue)}`);
  if (!response.ok) {
    throw new Error("Falha ao consultar a linha do tempo.");
  }
  return response.json();
}

function formatPeriodShort(startIso, endIso) {
  try {
    const start = new Date(startIso);
    const end = new Date(endIso);
    const fmt = (d) => d.toLocaleString("pt-BR", { day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit" });
    return `${fmt(start)} → ${fmt(end)}`;
  } catch (_) {
    return "";
  }
}

function computeHourStartCounts(offlineIntervals) {
  // Conta quantas quedas COMECARAM em cada hora-do-dia (timezone do operador).
  // Sinal mais limpo de periodicidade ("toda noite as 03h cai") do que tempo
  // total offline na hora, que pode mascarar quedas longas espalhadas.
  const counts = new Array(24).fill(0);
  for (const interval of offlineIntervals || []) {
    const start = new Date(interval.start_utc);
    if (Number.isNaN(start.getTime())) {
      continue;
    }
    counts[start.getHours()] += 1;
  }
  return counts;
}

function detectPeriodicityPattern(offlineIntervals) {
  // Identifica se as quedas concentram em uma faixa horaria recorrente.
  // Algoritmo: janela deslizante de +/-1h em cada hora-do-dia (3h totais);
  // se a melhor janela captura >= 60% das quedas, declara padrao recorrente.
  // Minimo de 3 quedas pra evitar inferencia em amostra pequena.
  const intervals = offlineIntervals || [];
  if (intervals.length < 3) {
    return null;
  }

  const counts = new Array(24).fill(0);
  for (const interval of intervals) {
    const start = new Date(interval.start_utc);
    if (Number.isNaN(start.getTime())) {
      continue;
    }
    counts[start.getHours()] += 1;
  }

  let bestHour = 0;
  let bestSum = 0;
  for (let hour = 0; hour < 24; hour++) {
    // Wrap circular pelas 24h
    const sum = counts[(hour + 23) % 24] + counts[hour] + counts[(hour + 1) % 24];
    if (sum > bestSum) {
      bestSum = sum;
      bestHour = hour;
    }
  }

  if (bestSum / intervals.length < 0.6) {
    return null;
  }

  return {
    hour: bestHour,
    matchedCount: bestSum,
    totalCount: intervals.length,
  };
}

function renderPeriodicityPattern(pattern) {
  if (!pattern) {
    return "";
  }
  const hourLabel = String(pattern.hour).padStart(2, "0");
  return `<p class="mt-1 text-[10px] text-rose-700 font-medium" title="Janela de +/-1h ao redor da hora indicada captura mais de 60% das quedas registradas.">↻ Padrao recorrente: ~${hourLabel}h±1h (${pattern.matchedCount} de ${pattern.totalCount} quedas)</p>`;
}

function renderHourHeatmap(hourCounts) {
  // 24 celulas em uma linha; intensidade visual por bucket de contagem.
  // Bucket pequeno (1) eh anomalia isolada; 2-3 sugere algo recorrente;
  // 4+ eh padrao forte.
  const cells = hourCounts.map((count, hour) => {
    let bg;
    if (count === 0) {
      bg = "bg-slate-100";
    } else if (count === 1) {
      bg = "bg-rose-200";
    } else if (count <= 3) {
      bg = "bg-rose-400";
    } else {
      bg = "bg-rose-600";
    }
    const hourLabel = String(hour).padStart(2, "0");
    const tooltip = count === 0
      ? `${hourLabel}h: sem quedas iniciadas`
      : `${hourLabel}h: ${count} queda(s) iniciada(s)`;
    return `<div class="flex-1 h-2.5 rounded-sm ${bg}" title="${tooltip}"></div>`;
  }).join("");
  return `<div class="mt-1 flex w-full gap-px" aria-label="Distribuicao de quedas por hora do dia">${cells}</div>`;
}

function buildTimelineTooltip(start, end, durationSeconds, reason) {
  const fmt = (iso) => {
    try {
      return new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "medium" });
    } catch (_) {
      return iso;
    }
  };
  const reasonText = reason ? ` · motivo: ${formatReason(reason)}` : "";
  return `${fmt(start)} → ${fmt(end)} · ${formatDuration(durationSeconds)}${reasonText}`;
}

function buildStatusBadge(currentStatus, currentReason) {
  // Pequena pill colorida indicando o estado AGORA. Operator scaneia a linha
  // sem precisar ler o numero offline ou caçar o blob mais recente.
  let label;
  let badgeClass;
  let dotClass;
  if (currentStatus === "O") {
    label = "Online";
    badgeClass = "text-emerald-700 bg-emerald-50 border-emerald-200";
    dotClass = "bg-emerald-500";
  } else if (currentStatus === "F") {
    const reasonShort = currentReason === "auth" ? " · credencial" : currentReason === "tcp" ? " · sem TCP" : currentReason === "rtsp" ? " · sem RTSP" : "";
    label = `Offline${reasonShort}`;
    badgeClass = "text-rose-700 bg-rose-50 border-rose-200";
    dotClass = "bg-rose-500";
  } else {
    label = "Sem dado";
    badgeClass = "text-slate-600 bg-slate-100 border-slate-200";
    dotClass = "bg-slate-400";
  }
  return `<span class="inline-flex items-center gap-1 text-[10px] uppercase font-semibold tracking-wider px-1.5 py-0.5 rounded border ${badgeClass} whitespace-nowrap">
    <span class="w-1.5 h-1.5 rounded-full ${dotClass}"></span>${label}
  </span>`;
}

function renderTimeline(payload) {
  if (!payload || !Array.isArray(payload.cameras)) {
    els.timelineBody.innerHTML = '<p class="text-sm text-slate-500">Sem dados de timeline.</p>';
    return;
  }
  lastTimelinePayload = payload;

  const periodStart = payload.period?.start_utc;
  const periodEnd = payload.period?.end_utc;
  const windowSeconds = payload.period?.window_seconds || 1;
  els.timelinePeriod.textContent = periodStart && periodEnd
    ? formatPeriodShort(periodStart, periodEnd)
    : "-";

  if (!payload.cameras.length) {
    els.timelineBody.innerHTML = '<p class="text-sm text-slate-500">Nenhum dispositivo cadastrado.</p>';
    return;
  }

  const showAll = els.timelineShowAll && els.timelineShowAll.checked;
  const cameras = showAll
    ? payload.cameras
    : payload.cameras.filter((c) => (c.offline_intervals || []).length > 0);

  if (!cameras.length) {
    const total = payload.cameras.length;
    els.timelineBody.innerHTML = `<p class="text-sm text-emerald-700">Sem quedas registradas no periodo (${total} dispositivo(s) saudaveis). Marque "Mostrar todas" para ver as faixas verdes.</p>`;
    return;
  }

  const periodStartMs = new Date(periodStart).getTime();

  els.timelineBody.innerHTML = cameras.map((camera) => {
    const totalOfflineSeconds = (camera.offline_intervals || []).reduce(
      (sum, item) => sum + (item.duration_seconds || 0),
      0,
    );
    const totalNoDataSeconds = (camera.no_data_intervals || []).reduce(
      (sum, item) => sum + (item.duration_seconds || 0),
      0,
    );

    const intervalDivs = (camera.offline_intervals || []).map((interval) => {
      const startMs = new Date(interval.start_utc).getTime();
      const endMs = new Date(interval.end_utc).getTime();
      const leftPct = Math.max(0, Math.min(100, ((startMs - periodStartMs) / 1000 / windowSeconds) * 100));
      const widthPct = Math.max(0.2, Math.min(100 - leftPct, ((endMs - startMs) / 1000 / windowSeconds) * 100));
      const tooltip = buildTimelineTooltip(interval.start_utc, interval.end_utc, interval.duration_seconds, interval.reason);
      return `<div class="absolute top-0 bottom-0 bg-rose-500 hover:brightness-110 cursor-pointer"
                   style="left: ${leftPct.toFixed(4)}%; width: ${widthPct.toFixed(4)}%;"
                   title="${tooltip}"></div>`;
    });

    const noDataDivs = (camera.no_data_intervals || []).map((interval) => {
      const startMs = new Date(interval.start_utc).getTime();
      const endMs = new Date(interval.end_utc).getTime();
      const leftPct = Math.max(0, Math.min(100, ((startMs - periodStartMs) / 1000 / windowSeconds) * 100));
      const widthPct = Math.max(0.2, Math.min(100 - leftPct, ((endMs - startMs) / 1000 / windowSeconds) * 100));
      const tooltip = `Sem observacao · ${formatDuration(interval.duration_seconds)}`;
      return `<div class="absolute top-0 bottom-0 bg-slate-300 cursor-help"
                   style="left: ${leftPct.toFixed(4)}%; width: ${widthPct.toFixed(4)}%;"
                   title="${tooltip}"></div>`;
    });

    const summaryParts = [];
    if (totalOfflineSeconds > 0) {
      summaryParts.push(`<span class="text-rose-700">offline ${formatDuration(totalOfflineSeconds)}</span>`);
    } else {
      summaryParts.push('<span class="text-emerald-700">sem quedas</span>');
    }
    if (totalNoDataSeconds > 0) {
      summaryParts.push(`<span class="text-slate-500">sem dado ${formatDuration(totalNoDataSeconds)}</span>`);
    }

    const statusBadge = buildStatusBadge(camera.current_status, camera.current_reason);
    const hourCounts = computeHourStartCounts(camera.offline_intervals);
    const hasOfflines = (camera.offline_intervals || []).length > 0;
    const heatmap = hasOfflines ? renderHourHeatmap(hourCounts) : "";
    const periodicity = renderPeriodicityPattern(detectPeriodicityPattern(camera.offline_intervals));

    return `
      <div class="grid grid-cols-12 items-start gap-3">
        <div class="col-span-12 sm:col-span-3 lg:col-span-2 pt-1">
          <div class="flex items-center gap-1.5 flex-wrap">
            <strong class="text-sm font-semibold text-navy-900 truncate" title="${camera.id}">${camera.name || camera.id}</strong>
            ${statusBadge}
          </div>
          <span class="text-xs font-mono text-slate-500 truncate block">${camera.ip || "-"}</span>
        </div>
        <div class="col-span-12 sm:col-span-6 lg:col-span-7">
          <div class="relative h-6 rounded-md overflow-hidden bg-emerald-100 border border-emerald-200">
            ${noDataDivs.join("")}
            ${intervalDivs.join("")}
          </div>
          ${heatmap}
          ${periodicity}
        </div>
        <div class="col-span-12 sm:col-span-3 lg:col-span-3 text-xs text-right font-medium flex flex-col gap-0.5 pt-1">
          ${summaryParts.join("")}
        </div>
      </div>
    `;
  }).join("");
}

async function fetchIncidents(windowValue) {
  const response = await fetch(`/report/incidents?window=${encodeURIComponent(windowValue)}`);
  if (!response.ok) {
    throw new Error("Falha ao consultar incidentes.");
  }
  return response.json();
}

function formatIncidentDateTime(iso) {
  try {
    return new Date(iso).toLocaleString("pt-BR", { dateStyle: "short", timeStyle: "medium" });
  } catch (_) {
    return iso;
  }
}

function renderIncidents(payload) {
  if (!payload || !Array.isArray(payload.incidents)) {
    setIncidentsCount("–");
    els.incidentsBody.innerHTML = '<p class="text-sm text-slate-500">Sem dados de incidentes.</p>';
    return;
  }

  if (payload.incidents.length === 0) {
    setIncidentsCount("0 no periodo", "ok");
    els.incidentsBody.innerHTML = `
      <p class="text-sm text-emerald-700">
        Nenhum incidente simultaneo no periodo
        (grupo se forma com 2+ dispositivos caindo em &lt;= ${payload.group_window_seconds || 90}s).
      </p>`;
    return;
  }

  const stillOfflineTotal = payload.incidents.filter((i) => i.still_offline_count > 0).length;
  setIncidentsCount(
    `${payload.incidents.length} no periodo`,
    stillOfflineTotal > 0 ? "alert" : "neutral",
  );

  els.incidentsBody.innerHTML = payload.incidents.map((inc) => {
    const stillOffline = inc.still_offline_count > 0;
    const headerClass = stillOffline
      ? "bg-rose-50 border-rose-200"
      : "bg-amber-50/40 border-amber-200";
    const titleClass = stillOffline ? "text-rose-800" : "text-amber-900";
    const statusBadge = stillOffline
      ? `<span class="inline-flex items-center gap-1 rounded-full bg-rose-100 border border-rose-200 text-[10px] uppercase font-bold tracking-wider text-rose-700 px-2 py-0.5">
          <span class="w-1.5 h-1.5 rounded-full bg-rose-500 animate-pulse"></span>
          ${inc.still_offline_count} ainda offline
        </span>`
      : '<span class="inline-flex items-center gap-1 rounded-full bg-emerald-100 border border-emerald-200 text-[10px] uppercase font-bold tracking-wider text-emerald-700 px-2 py-0.5">recuperado</span>';

    const reasonsText = Object.entries(inc.reasons_summary || {})
      .map(([reason, count]) => `<span class="font-mono">${reason}</span>: ${count}`)
      .join(" &middot; ");

    const affectedList = inc.affected_ids.map((id) => {
      const inactive = (inc.still_offline_ids || []).includes(id);
      const tag = inactive ? "text-rose-700 font-semibold" : "text-slate-700";
      const camera = camerasById[id];
      const display = camera ? (camera.name || id) : id;
      return `<span class="${tag} text-xs font-mono" title="ID interno: ${id}">${display}</span>`;
    }).join('<span class="text-slate-300">,</span> ');

    return `
      <div class="rounded-xl border ${headerClass} px-4 py-3 space-y-2">
        <div class="flex flex-wrap items-center gap-3 justify-between">
          <div class="flex items-center gap-2">
            <strong class="text-sm font-bold ${titleClass}">${formatIncidentDateTime(inc.start_utc)}</strong>
            <span class="text-xs text-slate-500">·</span>
            <span class="text-sm font-semibold text-slate-700">${inc.affected_count} dispositivos</span>
          </div>
          ${statusBadge}
        </div>
        <p class="text-xs text-slate-600 leading-relaxed">${affectedList}</p>
        <p class="text-[11px] text-slate-500">Motivos: ${reasonsText || "n/d"}</p>
      </div>
    `;
  }).join("");
}

async function loadIncidents() {
  const windowValue = els.incidentsWindowSelect ? els.incidentsWindowSelect.value : "7d";
  els.incidentsBody.innerHTML = '<p class="text-sm text-slate-500">Carregando incidentes...</p>';
  try {
    const payload = await fetchIncidents(windowValue);
    renderIncidents(payload);
  } catch (error) {
    setIncidentsCount("erro", "alert");
    els.incidentsBody.innerHTML = `<p class="text-sm text-rose-700">${error.message || "Falha ao carregar incidentes."}</p>`;
  }
}

async function resetHistory() {
  const confirmed = window.confirm(
    "Zerar TODO o historico de eventos e status?\n\n" +
    "Disponibilidade, incidentes simultaneos e linha do tempo recomecam " +
    "do zero. Os dispositivos cadastrados NAO sao removidos. Acao " +
    "irreversivel (uso em homologacao)."
  );
  if (!confirmed) {
    return;
  }
  els.resetHistoryBtn.disabled = true;
  const original = els.resetHistoryBtn.textContent;
  els.resetHistoryBtn.textContent = "Zerando...";
  try {
    const response = await fetch("/admin/reset-history", { method: "POST" });
    if (!response.ok) {
      let detail = "Falha ao zerar historico.";
      try {
        detail = (await response.json()).detail || detail;
      } catch (_) {}
      throw new Error(detail);
    }
    await Promise.all([refresh(), loadIncidents(), loadTimeline()]);
    els.resetHistoryBtn.textContent = "Historico zerado";
    setTimeout(() => {
      els.resetHistoryBtn.textContent = original;
    }, 2500);
  } catch (error) {
    window.alert(error.message || "Falha ao zerar historico.");
    els.resetHistoryBtn.textContent = original;
  } finally {
    els.resetHistoryBtn.disabled = false;
  }
}

async function loadTimeline() {
  const windowValue = els.timelineWindowSelect ? els.timelineWindowSelect.value : "7d";
  els.timelineBody.innerHTML = '<p class="text-sm text-slate-500">Carregando linha do tempo...</p>';
  try {
    const payload = await fetchTimeline(windowValue);
    renderTimeline(payload);
  } catch (error) {
    els.timelineBody.innerHTML = `<p class="text-sm text-rose-700">${error.message || "Falha ao carregar linha do tempo."}</p>`;
  }
}

async function refresh() {
  try {
    const selectedWindow = els.windowSelect.value;
    const [healthResponse, reportResponse, availability, devicesPayload] = await Promise.all([
      fetch("/health"),
      fetch("/report"),
      fetchAvailability(selectedWindow),
      fetchDevices(),
    ]);

    if (!healthResponse.ok || !reportResponse.ok) {
      throw new Error("Falha ao consultar os endpoints do monitor.");
    }

    const health = await healthResponse.json();
    const report = await reportResponse.json();

    els.configured.textContent = health.cameras_configured ?? "-";
    els.online.textContent = report.summary?.online_now ?? "-";
    els.offline.textContent = report.summary?.offline_now ?? "-";
    els.lastCycle.textContent = formatShortDateTime(health.last_cycle_utc);
    els.lastCycleDuration.textContent = formatCycleDuration(health.last_cycle_duration_seconds);
    els.refreshNote.textContent = `Atualizado em ${new Date().toLocaleTimeString("pt-BR")}`;
    hideElement(els.error);

    const cameras = availability.cameras || [];
    indexCamerasById(cameras);
    renderCriticalChip(cameras);
    renderAvailabilitySummary(availability);
    renderAvailabilityTable(cameras);
    renderDeviceTypeOptions(devicesPayload);
  } catch (error) {
    els.error.textContent = error.message || "Falha ao atualizar o painel.";
    showElement(els.error);
    els.refreshNote.textContent = "Nao foi possivel atualizar agora.";
    hideElement(els.criticalChip);
  }
}

els.windowSelect.addEventListener("change", () => {
  refresh();
});

function applyTableFilter(filter) {
  tableFilter = TABLE_FILTER_PREDICATES[filter] ? filter : "all";
  els.tableFilterBar.querySelectorAll("[data-filter]").forEach((btn) => {
    const isActive = btn.getAttribute("data-filter") === tableFilter;
    btn.classList.remove(...FILTER_ACTIVE_CLASSES, ...FILTER_INACTIVE_CLASSES);
    btn.classList.add(...(isActive ? FILTER_ACTIVE_CLASSES : FILTER_INACTIVE_CLASSES));
  });
  renderAvailabilityTable(lastAvailabilityCameras);
}

els.tableFilterBar.addEventListener("click", (event) => {
  const btn = event.target.closest("[data-filter]");
  if (!btn) {
    return;
  }
  applyTableFilter(btn.getAttribute("data-filter"));
});

els.criticalChip.addEventListener("click", () => {
  applyTableFilter("oscilando");
  els.tableFilterBar.scrollIntoView({ behavior: "smooth", block: "start" });
});

els.availabilityBody.addEventListener("click", (event) => {
  const row = event.target.closest("[data-device-id]");
  if (!row) {
    return;
  }
  openDeviceModal(camerasById[row.getAttribute("data-device-id")]);
});

els.deviceModalClose.addEventListener("click", () => {
  closeDeviceModal();
});

els.deviceModal.addEventListener("click", (event) => {
  if (event.target === els.deviceModal) {
    closeDeviceModal();
  }
});

els.deviceModalEditBtn.addEventListener("click", () => {
  enterEditMode();
});

els.deviceModalCancelBtn.addEventListener("click", () => {
  exitEditMode();
});

els.deviceModalSaveBtn.addEventListener("click", () => {
  saveDeviceEdits();
});

els.deviceModalDelete.addEventListener("click", async () => {
  if (!currentModalDeviceId) {
    return;
  }
  const deviceId = currentModalDeviceId;
  if (!window.confirm(`Excluir o dispositivo "${deviceId}"? Esta acao remove o cadastro, o estado atual e o historico de eventos. Esta acao nao pode ser desfeita.`)) {
    return;
  }

  els.deviceModalDelete.disabled = true;
  setModalFeedback("Excluindo...", "");
  try {
    await deleteDevice(deviceId);
    closeDeviceModal();
    await refresh();
  } catch (error) {
    setModalFeedback(error.message || "Falha ao excluir o dispositivo.", "error");
    els.deviceModalDelete.disabled = false;
  }
});

document.addEventListener("keydown", (event) => {
  if (event.key === "Escape") {
    closeDeviceModal();
  }
});

els.deviceType.addEventListener("change", applyAddFormRtspVisibility);

els.deviceForm.addEventListener("submit", async (event) => {
  event.preventDefault();
  els.deviceSubmit.disabled = true;
  setDeviceFeedback("Salvando dispositivo...");

  try {
    const deviceType = els.deviceType.value;
    const payload = {
      device_type: deviceType,
      id: els.deviceId.value.trim(),
      ip: els.deviceIp.value.trim(),
    };
    // Controlador de acesso nao tem stream; nao envia rtsp_url.
    if (deviceType === "camera") {
      payload.rtsp_url = els.deviceRtspUrl.value.trim();
    }
    await createDevice(payload);
    els.deviceForm.reset();
    els.deviceType.value = "camera";
    applyAddFormRtspVisibility();
    setDeviceFeedback("Dispositivo salvo. Ele entra no proximo ciclo de monitoramento.", "success");
    await refresh();
  } catch (error) {
    setDeviceFeedback(error.message || "Nao foi possivel salvar o dispositivo.", "error");
  } finally {
    els.deviceSubmit.disabled = false;
  }
});

refresh();
loadRiskThresholds();
loadTimeline();
loadIncidents();
setInterval(refresh, 15000);
// Timeline e incidentes recarregam menos frequentemente (mais pesados,
// agregam historico que nao muda por segundo)
setInterval(loadTimeline, 60000);
setInterval(loadIncidents, 60000);

if (els.timelineWindowSelect) {
  els.timelineWindowSelect.addEventListener("change", () => {
    loadTimeline();
  });
}

if (els.incidentsWindowSelect) {
  els.incidentsWindowSelect.addEventListener("change", () => {
    loadIncidents();
  });
}

if (els.resetHistoryBtn) {
  els.resetHistoryBtn.addEventListener("click", resetHistory);
}

if (els.timelineShowAll) {
  // Re-render local com o ultimo payload guardado (sem refetch).
  els.timelineShowAll.addEventListener("change", () => {
    if (lastTimelinePayload) {
      renderTimeline(lastTimelinePayload);
    } else {
      loadTimeline();
    }
  });
}

if (els.slaForm) {
  els.slaForm.addEventListener("submit", async (event) => {
    event.preventDefault();
    const raw = parseFloat(els.slaInput.value);
    if (Number.isNaN(raw) || raw <= 0 || raw > 100) {
      setSlaFeedback("SLA deve ser numero entre 0.1 e 100.", "error");
      return;
    }

    els.slaSaveBtn.disabled = true;
    els.slaResetBtn.disabled = true;
    setSlaFeedback("Salvando...", "");
    try {
      const payload = await updateRiskThresholds({ unstable_availability_percent: raw });
      renderRiskThresholds(payload);
      setSlaFeedback("SLA atualizado.", "success");
      // Re-classifica todas as cameras com o novo SLA imediatamente
      await refresh();
    } catch (error) {
      setSlaFeedback(error.message || "Falha ao salvar SLA.", "error");
    } finally {
      els.slaSaveBtn.disabled = false;
      els.slaResetBtn.disabled = false;
    }
  });
}

if (els.slaResetBtn) {
  els.slaResetBtn.addEventListener("click", async () => {
    if (!window.confirm("Restaurar SLA padrao do .env? O valor customizado sera apagado.")) {
      return;
    }
    els.slaSaveBtn.disabled = true;
    els.slaResetBtn.disabled = true;
    setSlaFeedback("Restaurando...", "");
    try {
      const payload = await resetRiskThresholds();
      renderRiskThresholds(payload);
      setSlaFeedback("SLA padrao restaurado.", "success");
      await refresh();
    } catch (error) {
      setSlaFeedback(error.message || "Falha ao restaurar SLA padrao.", "error");
    } finally {
      els.slaSaveBtn.disabled = false;
      els.slaResetBtn.disabled = false;
    }
  });
}

