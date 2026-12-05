"use strict";

const byId = (id) => document.getElementById(id);
const number = new Intl.NumberFormat("es-EC", { maximumFractionDigits: 1 });
const date = new Intl.DateTimeFormat("es-EC", { dateStyle: "medium", timeStyle: "short" });
const calendarDate = new Intl.DateTimeFormat("es-EC", { dateStyle: "medium", timeZone: "UTC" });
const loginKey = "deepthinkers.oauth-pkce";
const maxWorkers = 50;
const maxActiveBranches = 50;
const idPattern = "[A-Za-z0-9][A-Za-z0-9_\\-]{0,63}";
const branchForm = byId("branch-form");
const ticketForm = byId("ticket-form");
const allocationForm = byId("allocation-form");
const lookupForm = byId("lookup-form");
let config;
let token;
let sessionTimer;
let branches = [];
let ticketingMode;
let workerChoices = "";
let branchRequest = 0;
let allocationPending = false;
let ticketWatch = 0;

function element(tag, content, className) {
  const node = document.createElement(tag);
  if (content !== undefined) node.textContent = content;
  if (className) node.className = className;
  return node;
}

function button(label, listener) {
  const node = element("button", label, "button button-secondary");
  node.type = "button";
  node.addEventListener("click", listener);
  return node;
}

function message(id, content = "", failed = false) {
  const node = byId(id);
  node.textContent = content;
  node.dataset.level = failed ? "error" : "info";
}

function configFromWindow() {
  const raw = window.DEEPTHINKERS_CONFIG;
  const apiBaseUrl = new URL(raw.apiBaseUrl);
  const cognitoDomain = new URL(raw.cognitoDomain);
  const redirectUri = new URL(raw.redirectUri);
  if (apiBaseUrl.protocol !== "https:" || cognitoDomain.protocol !== "https:" ||
      redirectUri.origin !== location.origin || redirectUri.pathname !== "/" ||
      redirectUri.search || redirectUri.hash || !/^[a-z0-9]+$/i.test(raw.clientId)) {
    throw new Error("Configuración de inicio de sesión inválida.");
  }
  return {
    apiBaseUrl: apiBaseUrl.href.replace(/\/+$/, ""),
    cognitoDomain: cognitoDomain.origin,
    clientId: raw.clientId,
    redirectUri: redirectUri.href,
  };
}

function base64url(bytes) {
  return btoa(String.fromCharCode(...bytes)).replaceAll("+", "-").replaceAll("/", "_").replace(/=+$/, "");
}

function randomValue() {
  return base64url(crypto.getRandomValues(new Uint8Array(32)));
}

async function login() {
  const loginButton = byId("login");
  loginButton.disabled = true;
  message("auth-message", "Abriendo inicio de sesión…");
  try {
    const verifier = randomValue();
    const state = randomValue();
    const nonce = randomValue();
    const challenge = await crypto.subtle.digest("SHA-256", new TextEncoder().encode(verifier));
    const target = new URL("/oauth2/authorize", config.cognitoDomain);
    target.search = new URLSearchParams({
      response_type: "code",
      client_id: config.clientId,
      redirect_uri: config.redirectUri,
      scope: "openid",
      code_challenge_method: "S256",
      code_challenge: base64url(new Uint8Array(challenge)),
      state,
      nonce,
    });
    sessionStorage.setItem(loginKey, JSON.stringify({ verifier, state, nonce, createdAt: Date.now() }));
    location.assign(target);
  } catch {
    message("auth-message", "No fue posible iniciar el acceso. Revisa la conexión y vuelve a intentarlo.", true);
    loginButton.disabled = false;
  }
}

function tokenClaims(jwt) {
  const encoded = jwt.split(".")[1].replaceAll("-", "+").replaceAll("_", "/");
  const bytes = Uint8Array.from(atob(encoded), (character) => character.charCodeAt(0));
  return JSON.parse(new TextDecoder().decode(bytes));
}

async function completeLogin(parameters) {
  const pending = JSON.parse(sessionStorage.getItem(loginKey));
  sessionStorage.removeItem(loginKey);
  if (!pending || pending.state !== parameters.get("state") || Date.now() - pending.createdAt > 900000) {
    throw new Error("La solicitud de acceso venció o no corresponde a esta pestaña. Inicia sesión de nuevo.");
  }
  if (parameters.has("error")) throw new Error("El acceso no se completó. Vuelve a iniciar sesión.");

  const response = await fetch(`${config.cognitoDomain}/oauth2/token`, {
    method: "POST",
    body: new URLSearchParams({
      grant_type: "authorization_code",
      client_id: config.clientId,
      redirect_uri: config.redirectUri,
      code: parameters.get("code"),
      code_verifier: pending.verifier,
    }),
    cache: "no-store",
    credentials: "omit",
    signal: AbortSignal.timeout(15000),
  });
  if (!response.ok) throw new Error("La sesión no se pudo abrir. Vuelve a iniciar sesión.");

  const { id_token: idToken } = await response.json();
  const claims = tokenClaims(idToken);
  const expiresAt = Number(claims.exp) * 1000;
  const tenant = claims["custom:tenant_id"];
  if (claims.aud !== config.clientId || claims.token_use !== "id" || claims.nonce !== pending.nonce ||
      !Number.isFinite(expiresAt) || expiresAt <= Date.now()) {
    throw new Error("La sesión recibida no es válida. Vuelve a iniciar sesión.");
  }
  if (!tenant) throw new Error("Tu cuenta necesita una organización asignada por el administrador.");

  token = idToken;
  sessionTimer = setTimeout(expireSession, expiresAt - Date.now());
  byId("organization").textContent = `Organización ${tenant}`;
  byId("sign-in").hidden = true;
  byId("dashboard").hidden = false;
  byId("session").hidden = false;
  byId("main").focus();
  await refreshDashboard();
}

function clearSession() {
  token = undefined;
  clearTimeout(sessionTimer);
  sessionStorage.removeItem(loginKey);
  branches = [];
  ticketingMode = undefined;
  workerChoices = "";
  branchRequest += 1;
  ticketWatch += 1;
  ["branch-list", "portfolio-result", "worker-rows", "worker-head", "allocation-result"].forEach((id) => {
    byId(id).replaceChildren();
  });
  ["branch-dialog", "ticket-dialog"].forEach((id) => byId(id).close());
  lookupForm.reset();
  branchForm.reset();
  ticketForm.reset();
  byId("dashboard").hidden = true;
  byId("session").hidden = true;
  byId("organization").textContent = "";
  byId("sign-in").hidden = false;
}

function expireSession() {
  clearSession();
  message("auth-message", "La sesión terminó. Inicia sesión para continuar.");
  byId("login").focus();
}

function logout() {
  clearSession();
  const target = new URL("/logout", config.cognitoDomain);
  target.search = new URLSearchParams({ client_id: config.clientId, logout_uri: config.redirectUri });
  location.replace(target);
}

async function request(path, method = "GET", payload) {
  const sessionToken = token;
  if (!sessionToken) throw new Error("Inicia sesión para continuar.");
  const headers = { Authorization: `Bearer ${sessionToken}` };
  if (payload !== undefined) headers["Content-Type"] = "application/json";
  const response = await fetch(`${config.apiBaseUrl}${path}`, {
    method,
    headers,
    body: payload === undefined ? undefined : JSON.stringify(payload),
    cache: "no-store",
    credentials: "omit",
    signal: AbortSignal.timeout(20000),
  });
  if (sessionToken !== token) throw new Error("La sesión cambió. Vuelve a intentarlo.");
  if (response.status === 401) expireSession();
  const data = await response.json().catch(() => ({}));
  if (!response.ok) {
    const reason = response.status === 401 ? "La sesión terminó." : "La operación no pudo completarse.";
    throw new Error(typeof data.error === "string" ? data.error : reason);
  }
  return data;
}

function dateLabel(value) {
  const timestamp = Date.parse(value);
  if (!Number.isFinite(timestamp)) return "Fecha no disponible";
  return /^\d{4}-\d{2}-\d{2}$/.test(value) ? calendarDate.format(timestamp) : date.format(timestamp);
}

function renderBranches() {
  const list = byId("branch-list");
  list.replaceChildren();
  byId("total-branches").textContent = number.format(branches.length);
  byId("full-branches").textContent = number.format(branches.filter((branch) => branch.full === true).length);
  byId("unreported-branches").textContent = number.format(branches.filter((branch) => branch.occupancy === null).length);
  byId("staff-gap").textContent = number.format(branches.reduce((sum, branch) => sum + branch.staff_needed, 0));

  for (const branch of branches) {
    const observed = branch.occupancy !== null;
    let status = "Sin lectura";
    if (observed) {
      status = branch.full ? "Aforo al límite" : "Con cupo";
      if (branch.occupancy > branch.capacity) status = "Aforo sobrepasado";
    }
    const card = element("article", undefined, `branch ${observed ? (branch.full ? "is-full" : "is-open") : "is-unreported"}`);
    const heading = element("header");
    const titleGroup = element("div");
    titleGroup.append(element("h3", branch.name), element("span", branch.branch_id, "branch-code"));
    heading.append(titleGroup, element("span", status, "status"));
    card.append(heading);

    const reading = element("div", undefined, "reading");
    if (observed) {
      const occupancyLabel = `${number.format(branch.occupancy)} de ${number.format(branch.capacity)} personas`;
      const meter = element("meter");
      meter.max = branch.capacity;
      meter.value = Math.min(branch.capacity, branch.occupancy);
      meter.setAttribute("aria-label", "Aforo");
      meter.setAttribute("aria-valuetext", occupancyLabel);
      reading.append(element("strong", occupancyLabel), meter);
      const source = branch.ticket_source === "simulated" ? "Simulación" : "Ticketería";
      reading.append(element("p", `${source} · ${dateLabel(branch.ticket_observed_at)}`, "stamp"));
    } else {
      reading.append(element("p", `Aforo máximo de ${number.format(branch.capacity)} personas`, "muted"));
    }
    card.append(reading);
    const coverage = `${number.format(branch.staff_on_duty)} en turno · ${number.format(branch.desired_staff)} objetivo · ${number.format(branch.staff_needed)} por cubrir`;
    card.append(element("p", coverage, "staff"));
    const actions = element("div", undefined, "actions");
    actions.append(button("Editar", () => openBranch(branch)));
    if (ticketingMode === "simulation") actions.append(button("Simular aforo", () => openTicket(branch)));
    card.append(actions);
    list.append(card);
  }
  if (!branches.length) list.append(element("p", "Agrega una sede para empezar.", "empty muted"));
  if (workerChoices !== workerChoicesKey(activeBranches())) renderWorkers();
}

function metric(list, label, value) {
  const row = element("div");
  row.append(element("dt", label), element("dd", value));
  list.append(row);
}

function renderPortfolio(portfolio) {
  const output = byId("portfolio-result");
  output.replaceChildren();
  if (!portfolio) {
    output.append(element("p", "Aún no hay una estimación publicada para tu organización.", "muted"));
    return;
  }
  const summary = element("dl", undefined, "portfolio");
  metric(summary, "Clientes evaluados", number.format(portfolio.cohort_size));
  metric(summary, "Demanda estimada", number.format(portfolio.expected_count));
  metric(summary, "Fecha de corte", dateLabel(portfolio.as_of));
  metric(summary, "Modelo", portfolio.model_version);
  output.append(summary);
}

async function refreshBranches() {
  const active = ++branchRequest;
  const list = byId("branch-list");
  list.setAttribute("aria-busy", "true");
  try {
    const { branches: next, ticketing_mode: nextMode } = await request("/branches");
    if (active === branchRequest && token) {
      branches = next;
      ticketingMode = nextMode;
      renderBranches();
    }
    return next;
  } finally {
    if (active === branchRequest) list.setAttribute("aria-busy", "false");
  }
}

async function refreshPortfolio() {
  const output = byId("portfolio-result");
  output.setAttribute("aria-busy", "true");
  try {
    const { portfolio } = await request("/portfolio");
    renderPortfolio(portfolio);
  } catch {
    output.replaceChildren(element("p", "No se pudo consultar la estimación. Usa Actualizar para reintentar.", "muted"));
  } finally {
    output.setAttribute("aria-busy", "false");
  }
}

async function refreshDashboard() {
  byId("refresh").disabled = true;
  message("dashboard-message", "Consultando sedes…");
  const [branchResult] = await Promise.allSettled([refreshBranches(), refreshPortfolio()]);
  byId("refresh").disabled = false;
  if (branchResult.status === "rejected") {
    message("dashboard-message", "No se pudieron actualizar las sedes. Reintenta la consulta.", true);
    return;
  }
  message("dashboard-message");
}

function openBranch(branch) {
  branchForm.reset();
  branchForm.dataset.version = branch ? String(branch.version) : "0";
  branchForm.elements.branch_id.disabled = Boolean(branch);
  if (branch) {
    for (const name of ["branch_id", "name", "capacity", "staff_on_duty", "desired_staff"]) {
      branchForm.elements.namedItem(name).value = branch[name];
    }
  }
  byId("branch-dialog-title").textContent = branch ? `Editar ${branch.name}` : "Agregar sede";
  message("branch-message");
  byId("branch-dialog").showModal();
}

async function saveBranch(event) {
  event.preventDefault();
  const submit = branchForm.querySelector("button[type=submit]");
  const fields = branchForm.elements;
  branchForm.setAttribute("aria-busy", "true");
  submit.disabled = true;
  message("branch-message", "Guardando sede…");
  try {
    const branchId = fields.branch_id.value;
    await request(`/branches/${encodeURIComponent(branchId)}`, "PUT", {
      name: fields.namedItem("name").value.trim(),
      capacity: fields.capacity.valueAsNumber,
      staff_on_duty: fields.staff_on_duty.valueAsNumber,
      desired_staff: fields.desired_staff.valueAsNumber,
      version: Number(branchForm.dataset.version),
    });
    byId("branch-dialog").close();
    message("dashboard-message", "Sede guardada.");
    try {
      await refreshBranches();
    } catch {
      message("dashboard-message", "Sede guardada. Usa Actualizar para volver a consultar el panel.");
    }
  } catch (error) {
    message("branch-message", error.message, true);
  } finally {
    branchForm.setAttribute("aria-busy", "false");
    submit.disabled = false;
  }
}

function openTicket(branch) {
  ticketForm.reset();
  ticketForm.dataset.branch = branch.branch_id;
  byId("ticket-branch").textContent = `${branch.name} · ${branch.branch_id}`;
  message("ticket-message");
  byId("ticket-dialog").showModal();
}

async function trackTicket(branchId, eventId) {
  const active = ++ticketWatch;
  for (let attempt = 0; attempt < 5; attempt += 1) {
    await new Promise((resolve) => setTimeout(resolve, 1600));
    if (active !== ticketWatch || !token) return;
    try {
      const next = await refreshBranches();
      if (active === ticketWatch && next.some((branch) => branch.branch_id === branchId && branch.ticket_event_id === eventId)) {
        message("dashboard-message", "Lectura de ticketería aplicada.");
        return;
      }
    } catch {
      if (!token) return;
    }
  }
  if (active === ticketWatch) message("dashboard-message", "Lectura aceptada y pendiente de confirmación. Usa Actualizar para comprobar el aforo.");
}

async function sendTicket(event) {
  event.preventDefault();
  const submit = ticketForm.querySelector("button[type=submit]");
  const branchId = ticketForm.dataset.branch;
  ticketForm.setAttribute("aria-busy", "true");
  submit.disabled = true;
  message("ticket-message", "Enviando lectura…");
  try {
    const result = await request("/ticketing/simulate", "POST", {
      branch_id: branchId,
      occupancy: ticketForm.elements.occupancy.valueAsNumber,
    });
    byId("ticket-dialog").close();
    message("dashboard-message", "Lectura aceptada. Esperando confirmación de la ticketería…");
    void trackTicket(branchId, result.event_id);
  } catch (error) {
    message("ticket-message", error.message, true);
  } finally {
    ticketForm.setAttribute("aria-busy", "false");
    submit.disabled = false;
  }
}

function activeBranches() {
  return branches.filter((branch) => branch.staff_needed > 0);
}

function workerChoicesKey(choices) {
  return JSON.stringify(choices.map((branch) => [branch.branch_id, branch.name]));
}

function workerDrafts() {
  return [...byId("worker-rows").querySelectorAll("tr[data-worker]")].map((row) => ({
    id: row.querySelector(".worker-id").value,
    costs: new Map([...row.querySelectorAll(".worker-cost")].map((field) => [field.dataset.branch, field.value])),
  }));
}

function workerRow(draft, index, choices) {
  const row = element("tr");
  row.dataset.worker = "";
  const worker = element("input", undefined, "worker-id");
  worker.pattern = idPattern;
  worker.maxLength = 64;
  worker.required = true;
  worker.disabled = allocationPending;
  worker.value = draft.id;
  worker.setAttribute("aria-label", `Código del trabajador ${index + 1}`);
  const workerCell = element("td");
  workerCell.append(worker);
  row.append(workerCell);

  for (const branch of choices) {
    const cost = element("input", undefined, "worker-cost");
    cost.type = "number";
    cost.min = 0;
    cost.max = 1000000;
    cost.step = 1;
    cost.disabled = allocationPending;
    cost.value = draft.costs.get(branch.branch_id) ?? "";
    cost.dataset.branch = branch.branch_id;
    cost.setAttribute("aria-label", `Costo del trabajador ${index + 1} a ${branch.name}`);
    const costCell = element("td");
    costCell.append(cost);
    row.append(costCell);
  }

  const remove = button("Quitar", () => {
    const drafts = workerDrafts();
    drafts.splice(index, 1);
    renderWorkers(drafts);
    byId("add-worker").focus();
  });
  remove.setAttribute("aria-label", `Quitar trabajador ${index + 1}`);
  remove.disabled = allocationPending;
  const removeCell = element("td");
  removeCell.append(remove);
  row.append(removeCell);
  return row;
}

function renderWorkers(drafts = workerDrafts()) {
  const choices = activeBranches();
  workerChoices = workerChoicesKey(choices);
  const head = byId("worker-head");
  const body = byId("worker-rows");
  const header = element("tr");
  const tableChoices = choices.length <= maxActiveBranches ? choices : [];
  const headers = ["Código de trabajador", ...tableChoices.map((branch) => branch.name), "Acción"];
  for (const label of headers) {
    const cell = element("th", label);
    cell.scope = "col";
    header.append(cell);
  }
  head.replaceChildren(header);
  body.replaceChildren(...drafts.map((draft, index) => workerRow(draft, index, tableChoices)));
  if (!drafts.length) {
    const row = element("tr");
    let text = "Agrega a los trabajadores disponibles para preparar una propuesta.";
    if (!choices.length) text = "La operación no tiene puestos por cubrir.";
    if (choices.length > maxActiveBranches) text = "El cálculo admite hasta 50 sedes con puestos por cubrir.";
    const cell = element("td", text, "muted");
    cell.colSpan = headers.length;
    row.append(cell);
    body.append(row);
  }
  const canAllocate = choices.length > 0 && choices.length <= maxActiveBranches;
  byId("add-worker").disabled = allocationPending || !canAllocate || drafts.length >= maxWorkers;
  byId("run-allocation").disabled = allocationPending || !canAllocate || !drafts.length;
}

function addWorker() {
  const drafts = workerDrafts();
  drafts.push({ id: "", costs: new Map() });
  renderWorkers(drafts);
  byId("worker-rows").lastElementChild.querySelector(".worker-id").focus();
}

function renderAllocation(allocation) {
  const branchNames = new Map(branches.map((branch) => [branch.branch_id, branch.name]));
  const branchName = (id) => branchNames.get(id) ?? id;
  const output = byId("allocation-result");
  const summary = element("dl");
  metric(summary, "Código de propuesta", allocation.allocation_id);
  metric(summary, "Trabajadores asignados", number.format(allocation.assignments.length));
  metric(summary, "Costo total", number.format(allocation.total_cost));
  if (allocation.created_at) metric(summary, "Registrada", dateLabel(allocation.created_at));
  output.replaceChildren(element("h3", "Propuesta guardada"), summary);

  if (allocation.assignments.length) {
    const wrapper = element("div", undefined, "table-wrap");
    const table = element("table");
    const heading = table.createTHead().insertRow();
    for (const label of ["Trabajador", "Sede", "Costo"]) {
      const cell = element("th", label);
      cell.scope = "col";
      heading.append(cell);
    }
    const body = table.createTBody();
    for (const assignment of allocation.assignments) {
      const row = body.insertRow();
      row.insertCell().textContent = assignment.worker_id;
      row.insertCell().textContent = branchName(assignment.branch_id);
      row.insertCell().textContent = number.format(assignment.cost);
    }
    wrapper.append(table);
    output.append(wrapper);
  }
  if (allocation.unassigned_workers.length) {
    output.append(element("p", `Trabajadores sin asignación · ${allocation.unassigned_workers.join(", ")}`, "muted"));
  }
  if (allocation.unfilled_slots.length) {
    const unfilled = allocation.unfilled_slots.map((slot) => `${branchName(slot.branch_id)} (${number.format(slot.count)})`);
    output.append(element("p", `Puestos pendientes · ${unfilled.join(", ")}`, "muted"));
  }
  output.hidden = false;
  byId("lookup-id").value = allocation.allocation_id;
}

async function fetchAllocation(path, method, payload) {
  const lookupButton = lookupForm.querySelector("button[type=submit]");
  allocationPending = true;
  renderWorkers();
  lookupButton.disabled = true;
  byId("allocation-result").hidden = true;
  message("allocation-message", method === "POST" ? "Calculando propuesta…" : "Buscando propuesta…");
  try {
    renderAllocation(await request(path, method, payload));
    message("allocation-message", "Propuesta disponible.");
  } catch (error) {
    message("allocation-message", error.message, true);
  } finally {
    lookupButton.disabled = false;
    allocationPending = false;
    renderWorkers();
  }
}

function runAllocation(event) {
  event.preventDefault();
  if (allocationPending) return;
  const workers = workerDrafts().map((draft) => ({
    worker_id: draft.id,
    branch_costs: Object.fromEntries([...draft.costs].filter(([, value]) => value !== "").map(([id, value]) => [id, Number(value)])),
  }));
  if (new Set(workers.map((worker) => worker.worker_id)).size !== workers.length) {
    message("allocation-message", "Cada trabajador debe tener un código diferente.", true);
    return;
  }
  if (!workers.some((worker) => Object.keys(worker.branch_costs).length > 0)) {
    message("allocation-message", "Indica al menos un costo para calcular la propuesta.", true);
    return;
  }
  void fetchAllocation("/allocations", "POST", { workers });
}

function lookupAllocation(event) {
  event.preventDefault();
  if (allocationPending) return;
  const allocationId = byId("lookup-id").value.toLowerCase();
  void fetchAllocation(`/allocations/${encodeURIComponent(allocationId)}`, "GET");
}

async function start() {
  const parameters = new URLSearchParams(location.search);
  const isCallback = parameters.has("code") || parameters.has("error");
  if (isCallback) history.replaceState(null, "", location.pathname);
  try {
    config = configFromWindow();
  } catch {
    message("auth-message", "El panel todavía necesita la configuración de despliegue.", true);
    return;
  }

  byId("login").addEventListener("click", login);
  byId("logout").addEventListener("click", logout);
  byId("refresh").addEventListener("click", refreshDashboard);
  byId("new-branch").addEventListener("click", () => openBranch());
  byId("add-worker").addEventListener("click", addWorker);
  branchForm.addEventListener("submit", saveBranch);
  ticketForm.addEventListener("submit", sendTicket);
  allocationForm.addEventListener("submit", runAllocation);
  lookupForm.addEventListener("submit", lookupAllocation);
  for (const close of document.querySelectorAll(".close-dialog")) {
    const dialog = close.closest("dialog");
    const busy = () => dialog.querySelector("form").getAttribute("aria-busy") === "true";
    close.addEventListener("click", () => {
      if (!busy()) dialog.close();
    });
    dialog.addEventListener("cancel", (event) => {
      if (busy()) event.preventDefault();
    });
  }
  renderWorkers();
  if (isCallback) {
    message("auth-message", "Verificando el inicio de sesión…");
    try {
      await completeLogin(parameters);
    } catch (error) {
      message("auth-message", error instanceof TypeError ? "No fue posible abrir la sesión. Vuelve a intentarlo." : error.message, true);
    }
  }
  byId("login").disabled = false;
}

void start();
