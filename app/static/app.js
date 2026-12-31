(() => {
  "use strict";
  const ROLES = [
    "Sales Executive",
    "Senior Sales Executive",
    "Assistant store manager",
    "Store Manager",
    "Cluster Manager",
    "Executive IT",
    "HR Executive",
    "Marketing Executive",
    "CRM Executive",
    "Inside Sales Executive",
    "Graphic Designer",
    "Merchandiser",
    "CRM Head"
  ];
  const STATUS_LABEL = { select: "Select", hold: "Hold", reject: "Reject", future: "Consider in Future" };
  const FILE_TYPES = ["PDF", "JPEG", "PNG", "DOCX", "MANUAL"];
  const state = { token: null, user: null, candidates: [], visibleCandidates: [], file: null, filePreviewUrl: null, modalObjectUrl: null, editingId: null, duplicateId: null, modalCandidate: null, pendingDeleteId: null, filterStatus: "", dateMode: "all", menuId: null, heartbeatTimer: null, heartbeatFailed: false, loginMode: "hr", showHrRegistration: false, adminSetupRequired: false, hrAccounts: [] };
  const $ = (id) => document.getElementById(id);
  const safe = (value) => String(value ?? "").replace(/[&<>"']/g, (char) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" })[char]);
  const dateToday = () => new Date().toLocaleDateString("en-CA");
  function storageGet(key) { try { return localStorage.getItem(key); } catch { return null; } }
  function storageSet(key, value) { try { localStorage.setItem(key, value); } catch { toast("Could not save your session on this device.", true); } }
  function storageRemove(key) { try { localStorage.removeItem(key); } catch { /* Session can still end in memory. */ } }
  function toast(message, error = false) {
    const node = document.createElement("div"); node.className = `toast${error ? " error" : ""}`; node.textContent = message;
    $("toast-region").append(node); window.setTimeout(() => node.remove(), 3200);
  }
  function openDeleteConfirmation(candidate) {
    state.pendingDeleteId = candidate.id;
    $("delete-candidate-name").textContent = candidate.full_name;
    $("delete-confirm-modal").classList.remove("hidden");
    syncModalLock();
  }
  function closeDeleteConfirmation() {
    $("delete-confirm-modal").classList.add("hidden");
    state.pendingDeleteId = null;
    syncModalLock();
  }
  async function deleteCandidate() {
    const candidateId = state.pendingDeleteId;
    const candidate = state.candidates.find((item) => item.id === candidateId);
    if (!candidateId || !candidate) return;
    const button = $("confirm-delete");
    button.disabled = true;
    try {
      await api(`/api/resumes/${encodeURIComponent(candidateId)}`, { method: "DELETE" });
      closeDeleteConfirmation();
      await refreshCandidates();
      toast(`Deleted ${candidate.full_name}'s profile.`);
    } catch (error) {
      toast(error.message, true);
    } finally {
      button.disabled = false;
    }
  }
  async function api(path, options = {}) {
    const headers = new Headers(options.headers || {});
    if (state.token) headers.set("Authorization", `Bearer ${state.token}`);
    const response = await fetch(path, { ...options, headers });
    const contentType = response.headers.get("content-type") || "";
    const payload = contentType.includes("application/json") ? await response.json() : null;
    if (response.status === 401 && state.token && payload?.detail === "Your session has expired. Please sign in again.") {
      logout(false); throw new Error("Your session expired. Please sign in again.");
    }
    if (!response.ok) throw new Error(payload?.detail || "Something went wrong. Please try again.");
    return payload;
  }
  function showLogin() { $("login-screen").classList.remove("hidden"); $("app").classList.add("hidden"); }
  function showApp() { $("login-screen").classList.add("hidden"); $("app").classList.remove("hidden"); }
  function setLoginMode(mode) {
    state.loginMode = mode;
    const isHr = mode === "hr";
    $("hr-login-mode").classList.toggle("selected", isHr);
    $("admin-login-mode").classList.toggle("selected", !isHr);
    $("login-form").classList.toggle("hidden", !isHr || state.showHrRegistration);
    $("registration-form").classList.toggle("hidden", !isHr || !state.showHrRegistration);
    $("admin-login-form").classList.toggle("hidden", isHr || state.adminSetupRequired);
    $("admin-setup-form").classList.toggle("hidden", isHr || !state.adminSetupRequired);
    $("login-title").textContent = isHr
      ? state.showHrRegistration ? "Create your account" : "Welcome back"
      : state.adminSetupRequired ? "Set up administrator" : "Administrator sign in";
    $("login-subtitle").textContent = isHr
      ? state.showHrRegistration ? "Create an HR account to access WondrHire." : state.adminSetupRequired ? "Set up an administrator before new HR accounts can register." : "Sign in to your HR workspace."
      : state.adminSetupRequired ? "Create the one-time administrator account for this workspace." : "Sign in to manage HR accounts.";
    $("login-register-prompt").classList.toggle("hidden", !isHr || state.showHrRegistration || state.adminSetupRequired);
    $("login-error").classList.add("hidden");
    $("registration-error").classList.add("hidden");
    $("admin-login-error").classList.add("hidden");
    $("admin-setup-error").classList.add("hidden");
  }
  async function refreshAdminSetupStatus() {
    const response = await fetch("/api/auth/admin/status");
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Unable to check administrator setup.");
    state.adminSetupRequired = result.setup_required;
    setLoginMode(state.loginMode);
  }
  function startSessionHeartbeat() {
    if (state.heartbeatTimer) window.clearInterval(state.heartbeatTimer);
    const heartbeat = async () => {
      if (!state.token) return;
      try {
        await api("/api/account/session/heartbeat", { method: "POST" });
        state.heartbeatFailed = false;
        if (state.user?.is_admin) await refreshActiveUsers(false);
      } catch (error) {
        if (state.token && !state.heartbeatFailed) toast(`Active-user status could not refresh: ${error.message}`, true);
        state.heartbeatFailed = true;
      }
    };
    heartbeat();
    state.heartbeatTimer = window.setInterval(heartbeat, 30000);
  }
  function syncModalLock() {
    document.body.style.overflow = [...document.querySelectorAll(".modal")].some((modal) => !modal.classList.contains("hidden")) ? "hidden" : "";
  }
  function setUser(user) {
    state.user = user; $("user-name").textContent = user.name;
    $("user-avatar").textContent = user.name.split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase();
    $("app").classList.toggle("admin-mode", user.is_admin);
    $("tab-upload").classList.toggle("hidden", user.is_admin);
    $("empty-upload-button").classList.toggle("hidden", user.is_admin);
    $("manage-accounts-menu-item").classList.toggle("hidden", !user.is_admin);
    $("delete-account-form").classList.toggle("hidden", user.is_admin);
  }
  function persistUser(user) {
    setUser(user);
    storageSet("smarthire_user", JSON.stringify({ name: user.name, email: user.email, is_admin: user.is_admin }));
  }
  async function login(email, password, accountType) {
    const loginPath = accountType === "admin" ? "/api/auth/admin/login" : "/api/auth/hr/login";
    const response = await fetch(loginPath, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ email, password }) });
    const result = await response.json();
    if (!response.ok) throw new Error(result.detail || "Unable to sign in.");
    state.token = result.access_token; storageSet("smarthire_token", state.token);
    persistUser({ name: result.name, email: result.email, is_admin: result.is_admin });
    showApp(); switchTab(result.is_admin ? "view" : "upload"); startSessionHeartbeat(); await refreshCandidates(); toast(`Welcome, ${result.name}.`);
  }
  function showRegistrationView(showRegistration) {
    state.showHrRegistration = showRegistration;
    $("registration-error").classList.add("hidden");
    setLoginMode("hr");
  }
  async function registerAccount(event) {
    event.preventDefault();
    const error = $("registration-error");
    if ($("register-password").value !== $("register-password-confirm").value) {
      error.textContent = "Passwords do not match.";
      error.classList.remove("hidden");
      return;
    }
    const button = $("registration-form").querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      const result = await api("/api/auth/register", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          display_name: $("register-name").value,
          email: $("register-email").value,
          password: $("register-password").value,
        }),
      });
      state.token = result.access_token;
      storageSet("smarthire_token", state.token);
      persistUser({ name: result.name, email: result.email, is_admin: result.is_admin });
      showApp();
      switchTab("upload");
      startSessionHeartbeat();
      await refreshCandidates();
      $("registration-form").reset();
      toast(`Welcome to WondrHire, ${result.name}.`);
    } catch (registrationError) {
      error.textContent = registrationError.message;
      error.classList.remove("hidden");
    } finally {
      button.disabled = false;
    }
  }
  async function setupAdminAccount(event) {
    event.preventDefault();
    const error = $("admin-setup-error");
    if ($("admin-setup-password").value !== $("admin-setup-password-confirm").value) {
      error.textContent = "Passwords do not match.";
      error.classList.remove("hidden");
      return;
    }
    const button = $("admin-setup-form").querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      const response = await fetch("/api/auth/admin/setup", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          display_name: $("admin-setup-name").value,
          email: $("admin-setup-email").value,
          password: $("admin-setup-password").value,
        }),
      });
      const result = await response.json();
      if (!response.ok) throw new Error(result.detail || "Unable to create the administrator account.");
      state.adminSetupRequired = false;
      state.token = result.access_token;
      storageSet("smarthire_token", state.token);
      persistUser({ name: result.name, email: result.email, is_admin: result.is_admin });
      showApp();
      switchTab("view");
      startSessionHeartbeat();
      await refreshCandidates();
      $("admin-setup-form").reset();
      toast("Administrator account created.");
    } catch (errorMessage) {
      error.textContent = errorMessage.message;
      error.classList.remove("hidden");
    } finally {
      button.disabled = false;
    }
  }
  function logout(notify = true) {
    const sessionToken = state.token;
    if (state.heartbeatTimer) window.clearInterval(state.heartbeatTimer);
    state.heartbeatTimer = null;
    if (notify && sessionToken) {
      fetch("/api/account/session/logout", {
        method: "POST",
        headers: { Authorization: `Bearer ${sessionToken}` },
        keepalive: true,
      }).then((response) => {
        if (!response.ok && response.status !== 401) toast("The login session will expire automatically.", true);
      }).catch(() => toast("The login session will expire automatically.", true));
    }
    state.token = null; state.user = null; state.candidates = []; state.visibleCandidates = [];
    if (state.filePreviewUrl) URL.revokeObjectURL(state.filePreviewUrl);
    if (state.modalObjectUrl) URL.revokeObjectURL(state.modalObjectUrl);
    state.filePreviewUrl = null; state.modalObjectUrl = null; state.modalCandidate = null;
    document.querySelectorAll(".modal").forEach((modal) => modal.classList.add("hidden"));
    document.body.style.overflow = "";
    $("app").classList.remove("admin-mode", "admin-editing");
    $("admin-dashboard").classList.add("hidden");
    $("workspace-heading").classList.remove("hidden");
    $("tab-upload").classList.remove("hidden");
    $("account-menu").classList.add("hidden"); $("account-menu-trigger").setAttribute("aria-expanded", "false");
    storageRemove("smarthire_token"); storageRemove("smarthire_user");
    $("login-password").value = ""; $("registration-form").reset(); $("login-error").classList.add("hidden"); clearForm(); showLogin();
    $("admin-login-password").value = "";
    $("admin-setup-form").reset();
    state.showHrRegistration = false;
    switchTab("upload");
    setLoginMode("hr");
    refreshAdminSetupStatus().catch((error) => {
      $("login-error").textContent = `Unable to check administrator setup: ${error.message}`;
      $("login-error").classList.remove("hidden");
    });
    if (notify) toast("You have been signed out.");
  }
  function optionsFor(select, entries, placeholder, includeRoles = false) {
    const selected = select.value; const values = [...new Set([...entries, ...(includeRoles ? ROLES : [])].filter(Boolean))].sort((a, b) => a.localeCompare(b));
    select.replaceChildren(new Option(placeholder, ""), ...values.map((value) => new Option(value, value)));
    if (values.includes(selected)) select.value = selected;
  }
  function populateRoleSelects() {
    const select = $("role");
    const selected = select.value;
    select.replaceChildren(new Option("Select a role", ""), ...ROLES.map((role) => new Option(role, role)));
    if (ROLES.includes(selected)) select.value = selected;
  }
  function stats() {
    const count = state.candidates.length; const selected = state.candidates.filter((candidate) => candidate.status === "select").length;
    const hold = state.candidates.filter((candidate) => candidate.status === "hold").length;
    const rejected = state.candidates.filter((candidate) => candidate.status === "reject").length;
    const future = state.candidates.filter((candidate) => candidate.status === "future").length;
    $("kpi-total").textContent = count;
    $("kpi-select").textContent = selected;
    $("kpi-hold").textContent = hold;
    $("kpi-reject").textContent = rejected;
    $("kpi-future").textContent = future;
    $("admin-profile-total").textContent = count;
    $("admin-selected-count").textContent = selected;
    $("admin-review-count").textContent = hold + future;
  }
  async function refreshCandidates() {
    state.candidates = await api("/api/resumes"); stats(); refreshFilterOptions(); renderCandidates();
    const hash = location.hash.match(/profile=([a-f0-9-]+)/i);
    if (hash) { const candidate = state.candidates.find((item) => item.id === hash[1]); if (candidate) { switchTab("view"); await openResume(candidate); } }
  }
  function refreshFilterOptions() {
    optionsFor($("location-filter"), state.candidates.map((candidate) => candidate.current_location), "Current location");
    optionsFor($("preferred-location-filter"), state.candidates.flatMap((candidate) => [
      candidate.preferred_location,
      candidate.preferred_location_2,
      candidate.preferred_location_3,
    ]), "Preferred location");
    optionsFor($("role-filter"), [], "All job roles", true);
  }
  function filterQuery() {
    const params = new URLSearchParams(); const q = $("search-filter").value.trim();
    if (q) params.set("q", q); if ($("location-filter").value) params.set("location", $("location-filter").value);
    if ($("preferred-location-filter").value) params.set("preferred_location", $("preferred-location-filter").value);
    if ($("identity-filter").value.trim()) params.set("identity_number", $("identity-filter").value.trim());
    if ($("role-filter").value) params.set("role", $("role-filter").value);
    const exp = $("experience-filter").value;
    if (exp === "0-2") { params.set("exp_min", "0"); params.set("exp_max", "2"); }
    if (exp === "2-5") { params.set("exp_min", "2"); params.set("exp_max", "5"); }
    if (exp === "5+") params.set("exp_min", "5");
    if (state.filterStatus) params.set("status", state.filterStatus);
    if (state.dateMode === "date" && $("date-filter").value) params.set("date", $("date-filter").value);
    if (state.dateMode === "month" && $("month-filter").value) params.set("month", $("month-filter").value);
    return params;
  }
  async function renderCandidates() {
    if (!state.token || $("list-view").classList.contains("hidden")) return;
    try {
      const candidates = await api(`/api/resumes?${filterQuery()}`);
      state.visibleCandidates = candidates;
      $("match-count").textContent = `Showing ${candidates.length} candidate${candidates.length === 1 ? "" : "s"}`;
      $("candidate-grid").innerHTML = candidates.map(candidateCard).join("");
      $("empty-state").classList.toggle("hidden", candidates.length !== 0);
      $("candidate-grid").classList.toggle("hidden", candidates.length === 0);
      $("export-excel").disabled = candidates.length === 0;
    } catch (error) { toast(error.message, true); }
  }
  function initials(name) { return String(name || "").trim().split(/\s+/).slice(0, 2).map((part) => part[0]).join("").toUpperCase() || "C"; }
  function maskedIdentityNumber(value) {
    const identity = String(value || "");
    return identity.length > 4 ? `${"•".repeat(identity.length - 4)}${identity.slice(-4)}` : "•".repeat(identity.length);
  }
  function formatDate(value) { if (!value) return "—"; const d = new Date(`${value}T00:00:00`); return Number.isNaN(d.valueOf()) ? value : d.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" }); }
  function candidateCard(candidate) {
    const fileType = FILE_TYPES.includes(candidate.file_type) ? candidate.file_type : "MANUAL";
    const skills = String(candidate.skills || "").split(",").map((skill) => skill.trim()).filter(Boolean).slice(0, 8);
    const preferredLocations = [candidate.preferred_location, candidate.preferred_location_2, candidate.preferred_location_3].filter(Boolean);
    const menuOpen = state.menuId === candidate.id;
    return `<article class="candidate-card" data-status="${safe(candidate.status)}">
      <div class="candidate-top"><span class="candidate-avatar">${safe(initials(candidate.full_name))}</span><div class="candidate-title"><h3>${safe(candidate.full_name)}</h3><span class="candidate-role">${safe(candidate.role)}</span></div>
      <div class="candidate-actions"><span class="format-badge mini">${safe(fileType)}</span><button class="menu-button" type="button" data-menu="${safe(candidate.id)}" aria-label="Candidate actions" aria-expanded="${menuOpen}">⋮</button>
      ${menuOpen ? `<div class="candidate-menu" role="menu"><button type="button" data-action="edit" data-id="${safe(candidate.id)}">Edit Profile</button><button type="button" data-action="history" data-id="${safe(candidate.id)}">Profile activity history</button><button type="button" data-action="download" data-id="${safe(candidate.id)}">Download Resume</button><button type="button" data-action="whatsapp" data-id="${safe(candidate.id)}">Share resume via WhatsApp</button><button type="button" data-action="telegram" data-id="${safe(candidate.id)}">Share via Telegram</button><button type="button" data-action="copy" data-id="${safe(candidate.id)}">Copy Profile Link</button><button class="danger-menu-item" type="button" data-action="delete" data-id="${safe(candidate.id)}">Delete Profile</button></div>` : ""}</div></div>
      <div class="contact-row"><span>✉ ${safe(candidate.email)}</span><span>☎ ${safe(candidate.phone)}</span><span>⌖ ${safe(candidate.current_location)}</span>${preferredLocations.length ? `<span>◎ ${safe(preferredLocations.join(", "))}</span>` : ""}${candidate.identity_number ? `<span>Candidate ID: ${safe(maskedIdentityNumber(candidate.identity_number))}</span>` : ""}</div>
      <div class="metric-row"><div class="metric"><span>Experience</span><strong>${safe(candidate.experience)} yrs</strong></div><div class="metric"><span>Current salary</span><strong>${safe(candidate.current_salary || "—")}</strong></div><div class="metric"><span>Expected</span><strong>${safe(candidate.expected_salary || "—")}</strong></div><div class="metric"><span>Notice</span><strong>${safe(candidate.notice_period || "—")}</strong></div></div>
      <div class="education-line"><strong>Education</strong> · ${safe(candidate.education)}</div>
      ${skills.length ? `<div class="skills-row">${skills.map((skill) => `<span class="skill-chip">${safe(skill)}</span>`).join("")}</div>` : ""}
      ${(candidate.remarks || candidate.feedback) ? `<div class="feedback-box">${candidate.remarks ? `<strong>Remarks:</strong> ${safe(candidate.remarks)} ` : ""}${candidate.feedback ? `<strong>Feedback:</strong> ${safe(candidate.feedback)}` : ""}</div>` : ""}
      <div class="candidate-footer"><span class="saved-date">Added ${safe(formatDate(candidate.profile_date))}</span><div class="candidate-footer-actions">
        <label class="card-status-picker" data-status="${safe(candidate.status)}">
          <i class="status-dot ${safe(candidate.status)}" aria-hidden="true"></i>
          <select class="card-status-select" data-card-status="${safe(candidate.id)}" aria-label="Profile status for ${safe(candidate.full_name)}">
            ${Object.entries(STATUS_LABEL).map(([status, label]) => `<option value="${safe(status)}"${candidate.status === status ? " selected" : ""}>${safe(label)}</option>`).join("")}
          </select><span class="picker-chevron" aria-hidden="true">⌄</span>
        </label>
        <button class="view-resume" type="button" data-view="${safe(candidate.id)}">View Resume</button>
      </div></div>
      </article>`;
  }
  function switchTab(tab) {
    const viewing = tab === "view";
    const isAdmin = state.user?.is_admin === true;
    if (!viewing && isAdmin && !state.editingId) {
      toast("Admins can edit existing profiles but cannot upload new resumes.", true);
      return;
    }
    $("app").classList.toggle("admin-editing", isAdmin && !viewing);
    $("admin-dashboard").classList.toggle("hidden", !isAdmin || !viewing);
    $("workspace-heading").classList.toggle("hidden", isAdmin && viewing);
    $("upload-view").classList.toggle("hidden", viewing); $("list-view").classList.toggle("hidden", !viewing);
    $("tab-upload").classList.toggle("active", !viewing); $("tab-view").classList.toggle("active", viewing);
    $("page-title").textContent = viewing ? "Candidate profiles" : isAdmin ? "Edit candidate profile" : state.editingId ? "Edit candidate" : "Add a candidate";
    if (viewing) renderCandidates();
    else $("export-excel").disabled = true;
    $("empty-state-message").textContent = isAdmin
      ? "No candidate profiles are available yet. HR users can add profiles to this workspace."
      : "Try adjusting your filters or add a new candidate.";
  }
  async function exportExcel() {
    try {
      const headers = new Headers();
      if (state.token) headers.set("Authorization", `Bearer ${state.token}`);
      const response = await fetch(`/api/resumes/export?${filterQuery()}`, { headers });
      if (!response.ok) {
        const payload = await response.json().catch(() => null);
        throw new Error(payload?.detail || "Unable to export candidate profiles.");
      }
      const url = URL.createObjectURL(await response.blob());
      const anchor = document.createElement("a");
      anchor.href = url;
      anchor.rel = "noopener";
      anchor.download = "smarthire-candidates.xlsx";
      document.body.append(anchor);
      anchor.click();
      anchor.remove();
      window.setTimeout(() => URL.revokeObjectURL(url), 1000);
      toast(`Exported ${state.visibleCandidates.length} candidate${state.visibleCandidates.length === 1 ? "" : "s"}.`);
    } catch (error) {
      toast(error.message, true);
    }
  }
  async function updateCandidateStatus(select) {
    const candidate = state.candidates.find((item) => item.id === select.dataset.cardStatus);
    if (!candidate || select.value === candidate.status) return;
    const previousStatus = candidate.status;
    select.disabled = true;
    try {
      await api("/api/resumes/bulk-status", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ candidate_ids: [candidate.id], status: select.value }),
      });
      const nextStatus = select.value;
      await refreshCandidates();
      toast(`Profile status updated to ${STATUS_LABEL[nextStatus]}.`);
    } catch (error) {
      select.value = previousStatus;
      toast(error.message, true);
    } finally {
      select.disabled = false;
    }
  }
  function openSettings() {
    $("account-menu").classList.add("hidden");
    $("account-menu-trigger").setAttribute("aria-expanded", "false");
    $("settings-name").value = state.user?.name || "";
    $("settings-email").value = state.user?.email || "";
    $("current-password").value = ""; $("new-password").value = "";
    $("delete-account-password").value = "";
    $("settings-modal").classList.remove("hidden"); syncModalLock();
  }
  function closeSettings() {
    $("settings-modal").classList.add("hidden");
    syncModalLock();
  }
  function activityEntries(records) {
    return records.length ? records.map((record) => `<article class="activity-entry"><span class="activity-dot"></span><div><p>${safe(record.summary)}</p><small>${safe(record.actor_email ? `${record.actor_name} · ${record.actor_email}` : record.actor_name)}</small><time>${safe(new Date(record.created_at).toLocaleString())}</time></div></article>`).join("") : `<p class="activity-empty">No activity recorded yet.</p>`;
  }
  async function refreshActiveUsers(reportError = true) {
    if (!state.user?.is_admin) return;
    const list = $("active-user-list");
    try {
      const result = await api("/api/hr-accounts/active");
      $("active-user-count").textContent = String(result.count);
      $("admin-active-count").textContent = String(result.count);
      list.innerHTML = result.users.length
        ? result.users.map((user) => `<article class="activity-entry"><span class="activity-dot"></span><div><p>${safe(user.name)}</p></div></article>`).join("")
        : `<p class="activity-empty">No users are currently signed in.</p>`;
    } catch (error) {
      $("admin-active-count").textContent = "—";
      list.textContent = error.message;
      if (reportError) toast(error.message, true);
    }
  }
  async function openActivity() {
    $("account-menu").classList.add("hidden");
    $("account-menu-trigger").setAttribute("aria-expanded", "false");
    $("activity-modal").classList.remove("hidden"); $("activity-list").innerHTML = `<p class="activity-empty">Loading activity…</p>`; syncModalLock();
    try {
      const records = await api("/api/activity?limit=100");
      $("activity-list").innerHTML = activityEntries(records);
    } catch (error) { $("activity-list").textContent = error.message; toast(error.message, true); }
  }
  function closeActivity() {
    $("activity-modal").classList.add("hidden");
    syncModalLock();
  }
  async function openCandidateHistory(candidate) {
    $("candidate-history-title").textContent = `Activity: ${candidate.full_name}`;
    $("candidate-history-subtitle").textContent = "HR account activity for this candidate profile";
    $("candidate-history-modal").classList.remove("hidden");
    $("candidate-history-list").innerHTML = `<p class="activity-empty">Loading activity…</p>`;
    syncModalLock();
    try {
      const records = await api(`/api/resumes/${encodeURIComponent(candidate.id)}/activity`);
      $("candidate-history-list").innerHTML = activityEntries(records);
    } catch (error) {
      $("candidate-history-list").textContent = error.message;
      toast(error.message, true);
    }
  }
  function closeCandidateHistory() {
    $("candidate-history-modal").classList.add("hidden");
    syncModalLock();
  }
  async function openAccounts() {
    $("account-menu").classList.add("hidden");
    $("account-menu-trigger").setAttribute("aria-expanded", "false");
    $("accounts-modal").classList.remove("hidden");
    $("hr-account-list").innerHTML = `<p class="activity-empty">Loading accounts…</p>`;
    syncModalLock();
    await Promise.all([refreshActiveUsers(), refreshHRAccounts()]);
  }
  async function refreshHRAccounts() {
    try {
      const accounts = await api("/api/hr-accounts");
      state.hrAccounts = accounts;
      $("hr-account-list").innerHTML = accounts.length ? accounts.map((account) => `<article class="activity-entry hr-account-entry"><span class="activity-dot"></span><div class="hr-account-details"><p>${safe(account.name)} · HR</p><small>${safe(account.email)}</small></div><div class="hr-account-actions"><button class="button secondary small" type="button" data-edit-hr-account="${safe(account.id)}">Edit</button><button class="button danger small" type="button" data-delete-hr-account="${safe(account.id)}">Delete</button></div></article>`).join("") : `<p class="activity-empty">No HR accounts found.</p>`;
    } catch (error) {
      $("hr-account-list").textContent = error.message;
      toast(error.message, true);
    }
  }
  function closeAccounts() {
    $("accounts-modal").classList.add("hidden");
    syncModalLock();
  }
  function openHRAccountEdit(accountId) {
    const account = state.hrAccounts.find((item) => item.id === accountId);
    if (!account) return;
    $("edit-hr-account-id").value = account.id;
    $("edit-hr-account-name").value = account.name;
    $("edit-hr-account-email").value = account.email;
    $("edit-hr-account-password").value = "";
    $("hr-account-edit-modal").classList.remove("hidden");
    syncModalLock();
  }
  function closeHRAccountEdit() {
    $("hr-account-edit-modal").classList.add("hidden");
    $("edit-hr-account-form").reset();
    syncModalLock();
  }
  async function saveHRAccount(event) {
    event.preventDefault();
    const form = $("edit-hr-account-form");
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      const account = await api(`/api/hr-accounts/${encodeURIComponent($("edit-hr-account-id").value)}`, {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          display_name: $("edit-hr-account-name").value,
          email: $("edit-hr-account-email").value,
          new_password: $("edit-hr-account-password").value || null,
        }),
      });
      closeHRAccountEdit();
      toast(`Updated HR account for ${account.name}.`);
      await Promise.all([refreshHRAccounts(), refreshActiveUsers()]);
    } catch (error) {
      toast(error.message, true);
    } finally {
      button.disabled = false;
    }
  }
  async function deleteHRAccount(accountId) {
    const account = state.hrAccounts.find((item) => item.id === accountId);
    if (!account || !window.confirm(`Delete the HR account for ${account.name}? Candidate profiles and resumes will be kept.`)) return;
    try {
      await api(`/api/hr-accounts/${encodeURIComponent(accountId)}`, { method: "DELETE" });
      toast(`Deleted HR account for ${account.name}.`);
      await Promise.all([refreshHRAccounts(), refreshActiveUsers()]);
    } catch (error) {
      toast(error.message, true);
    }
  }
  async function saveAccountProfile(event) {
    event.preventDefault();
    const button = event.submitter; if (button) button.disabled = true;
    try {
      const user = await api("/api/account/profile", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ display_name: $("settings-name").value, email: $("settings-email").value }) });
      persistUser(user); toast("Account profile updated.");
    } catch (error) { toast(error.message, true); }
    finally { if (button) button.disabled = false; }
  }
  async function saveAccountPassword(event) {
    event.preventDefault();
    const button = event.submitter; if (button) button.disabled = true;
    try {
      const result = await api("/api/account/password", { method: "PUT", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ current_password: $("current-password").value, new_password: $("new-password").value }) });
      state.token = result.access_token; storageSet("smarthire_token", state.token);
      $("current-password").value = ""; $("new-password").value = "";
      toast("Password updated. Other sessions have been signed out.");
    } catch (error) { toast(error.message, true); }
    finally { if (button) button.disabled = false; }
  }
  async function deleteAccount(event) {
    event.preventDefault();
    if (!window.confirm("Delete your HR account? Candidate profiles and resumes will be kept. This cannot be undone.")) return;
    const form = $("delete-account-form");
    const button = form.querySelector('button[type="submit"]');
    button.disabled = true;
    try {
      await api("/api/account", {
        method: "DELETE",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ current_password: $("delete-account-password").value }),
      });
      logout(false);
      toast("Account deleted. Candidate profiles and resumes were kept.");
    } catch (error) {
      toast(error.message, true);
    } finally {
      button.disabled = false;
    }
  }
  function setProfileStatus(status) {
    const label = STATUS_LABEL[status] || STATUS_LABEL.select;
    $("status").value = STATUS_LABEL[status] ? status : "select";
    $("status-current-label").textContent = label;
    $("status-current-dot").className = `status-dot ${$("status").value}`;
    $("status-options").classList.add("hidden"); $("status-trigger").setAttribute("aria-expanded", "false");
  }
  function formatOf(file) {
    const extension = file.name.toLowerCase().split(".").pop();
    return ({ pdf: "PDF", jpg: "JPEG", jpeg: "JPEG", png: "PNG", docx: "DOCX" })[extension] || "FILE";
  }
  function prettySize(size) { return size < 1024 * 1024 ? `${Math.max(1, Math.round(size / 1024))} KB` : `${(size / 1024 / 1024).toFixed(1)} MB`; }
  function setFile(file) {
    if (!file) return;
    const type = formatOf(file);
    if (!["PDF", "JPEG", "PNG", "DOCX"].includes(type)) { toast("Choose a PDF, JPEG, PNG, or DOCX file.", true); return; }
    if (file.size > 20 * 1024 * 1024) { toast("Files must be 20 MB or smaller.", true); return; }
    if (state.filePreviewUrl) URL.revokeObjectURL(state.filePreviewUrl);
    state.file = file; const status = $("file-status"); status.classList.add("attached"); status.innerHTML = `<i class="status-dot"></i><span>File attached</span>`;
    $("attachment-card").classList.remove("hidden"); $("attachment-name").textContent = file.name; $("attachment-meta").textContent = `${type} · ${prettySize(file.size)}`;
    $("attachment-preview").innerHTML = "";
    if (["JPEG", "PNG"].includes(type)) { const image = document.createElement("img"); image.alt = "Resume image preview"; state.filePreviewUrl = URL.createObjectURL(file); image.src = state.filePreviewUrl; $("attachment-preview").append(image); }
    else { $("attachment-preview").innerHTML = `<span class="format-badge">${safe(type)} FILE</span>`; }
  }
  function clearFile() {
    if (state.filePreviewUrl) URL.revokeObjectURL(state.filePreviewUrl);
    state.filePreviewUrl = null;
    state.file = null; $("resume-file").value = ""; $("attachment-card").classList.add("hidden");
    $("file-status").classList.remove("attached"); $("file-status").innerHTML = `<i class="status-dot"></i><span>No file selected</span>`;
  }
  function clearForm() {
    $("candidate-form").reset(); $("profile_date").value = dateToday(); setProfileStatus("select"); $("form-mode").classList.add("hidden");
    state.editingId = null; state.duplicateId = null; $("duplicate-alert").classList.add("hidden"); clearFile(); $("save-button").lastElementChild.previousElementSibling.textContent = "Save Candidate";
    $("clear-button").textContent = state.user?.is_admin ? "Cancel" : "Clear Form";
  }
  function formData() {
    const data = new FormData($("candidate-form"));
    if (state.file) data.set("file", state.file);
    if (state.editingId && !state.file) data.set("remove_file", $("attachment-card").classList.contains("hidden") && $("candidate-form").dataset.hadFile === "true" ? "true" : "false");
    return data;
  }
  function populateForm(candidate) {
    clearFile();
    Object.entries(candidate).forEach(([key, value]) => { const field = $(key); if (field && value != null) field.value = value; });
    setProfileStatus(candidate.status);
    $("form-mode").classList.remove("hidden"); $("save-button").querySelector("span").textContent = "Update Candidate";
    $("clear-button").textContent = state.user?.is_admin ? "Cancel editing" : "Clear Form";
    $("candidate-form").dataset.hadFile = candidate.has_file ? "true" : "false";
    if (candidate.has_file) {
      $("attachment-card").classList.remove("hidden"); $("attachment-name").textContent = candidate.file_name; $("attachment-meta").textContent = `${candidate.file_type} · ${prettySize(candidate.file_size || 0)}`;
      $("attachment-preview").innerHTML = `<span class="format-badge">${safe(candidate.file_type)} FILE</span>`; $("file-status").classList.add("attached"); $("file-status").innerHTML = `<i class="status-dot"></i><span>File attached</span>`;
      if (["JPEG", "PNG"].includes(candidate.file_type)) fileUrl(candidate).then((url) => {
        if (state.editingId !== candidate.id || state.file) { URL.revokeObjectURL(url); return; }
        if (state.filePreviewUrl) URL.revokeObjectURL(state.filePreviewUrl);
        state.filePreviewUrl = url;
        const image = document.createElement("img"); image.alt = "Attached resume preview"; image.src = url; $("attachment-preview").replaceChildren(image);
      }).catch((error) => toast(error.message, true));
    }
    state.editingId = candidate.id; switchTab("upload"); window.scrollTo({ top: 0, behavior: "smooth" });
  }
  async function checkDuplicate() {
    const email = $("email").value.trim();
    const phone = $("phone").value.trim();
    if (!email && !phone) return;
    const query = new URLSearchParams({ email, phone });
    if (state.editingId) query.set("exclude_id", state.editingId);
    try {
      const found = await api(`/api/resumes/duplicate?${query}`);
      if ($("email").value.trim() !== email || $("phone").value.trim() !== phone) return;
      state.duplicateId = found?.id || null; $("duplicate-alert").classList.toggle("hidden", !found);
    } catch (error) { toast(error.message, true); }
  }
  async function saveCandidate(event) {
    event.preventDefault();
    if (state.user?.is_admin && !state.editingId) {
      toast("Admins can update existing profiles but cannot create new ones.", true);
      return;
    }
    const phone = $("phone").value.trim();
    if (!/^[0-9]{10}$/.test(phone)) {
      $("phone").setCustomValidity("Invalid phone number. Enter exactly 10 digits.");
      $("phone").reportValidity();
      $("phone").focus();
      toast("Invalid phone number. Enter exactly 10 digits.", true);
      return;
    }
    $("phone").setCustomValidity("");
    const identityNumber = $("identity_number").value.replace(/[\s-]+/g, "");
    $("identity_number").setCustomValidity("");
    const button = $("save-button"); button.disabled = true;
    try {
      const endpoint = state.editingId ? `/api/resumes/${encodeURIComponent(state.editingId)}` : "/api/resumes";
      const candidate = await api(endpoint, { method: state.editingId ? "PUT" : "POST", body: formData() });
      clearForm(); await refreshCandidates(); toast("Candidate profile saved."); switchTab("view");
      if (location.hash) history.replaceState(null, "", `${location.pathname}${location.search}`);
      return candidate;
    } catch (error) { toast(error.message, true); }
    finally { button.disabled = false; }
  }
  function candidateSummary(candidate) {
    const preferredLocations = [candidate.preferred_location, candidate.preferred_location_2, candidate.preferred_location_3].filter(Boolean);
    return `${candidate.full_name} — ${candidate.role}\nExperience: ${candidate.experience} years\nLocation: ${candidate.current_location}${preferredLocations.length ? ` (preferred: ${preferredLocations.join(", ")})` : ""}\nEducation: ${candidate.education}\nStatus: ${STATUS_LABEL[candidate.status] || "Select"}`;
  }
  function whatsappCandidateSummary(candidate) {
    const preferredLocations = [candidate.preferred_location, candidate.preferred_location_2, candidate.preferred_location_3].filter(Boolean);
    return [
      "*CANDIDATE PROFILE*",
      "",
      `*Name:* ${candidate.full_name}`,
      `*Position:* ${candidate.role}`,
      `*Experience:* ${candidate.experience} years`,
      `*Current location:* ${candidate.current_location}`,
      ...(preferredLocations.length ? [`*Preferred location${preferredLocations.length > 1 ? "s" : ""}:* ${preferredLocations.join(", ")}`] : []),
      `*Current salary:* ${candidate.current_salary || "—"}`,
      `*Expected salary:* ${candidate.expected_salary || "—"}`,
      `*Education:* ${candidate.education}`,
    ].join("\n");
  }
  async function copyText(text) {
    try { await navigator.clipboard.writeText(text); }
    catch {
      const input = document.createElement("textarea"); input.value = text; input.style.position = "fixed"; input.style.opacity = "0"; document.body.append(input); input.select();
      const copied = document.execCommand("copy"); input.remove(); if (!copied) throw new Error("Clipboard access is unavailable.");
    }
  }
  async function doCandidateAction(action, id) {
    const candidate = state.candidates.find((item) => item.id === id); if (!candidate) return;
    state.menuId = null; renderCandidates();
    if (action === "edit") { populateForm(candidate); return; }
    if (action === "history") { await openCandidateHistory(candidate); return; }
    if (action === "delete") { openDeleteConfirmation(candidate); return; }
    if (action === "download") { await downloadResume(candidate); return; }
    const summary = candidateSummary(candidate); const link = `${location.origin}${location.pathname}#profile=${encodeURIComponent(candidate.id)}`;
    if (action === "whatsapp") { await shareResumeOnWhatsApp(candidate); return; }
    if (action === "telegram") window.open(`https://t.me/share/url?url=${encodeURIComponent(link)}&text=${encodeURIComponent(summary)}`, "_blank", "noopener,noreferrer");
    if (action === "copy") { try { await copyText(link); toast("Profile link copied."); } catch (error) { toast(error.message, true); } }
  }
  async function fileBlob(candidate, download = false) {
    const headers = new Headers();
    if (state.token) headers.set("Authorization", `Bearer ${state.token}`);
    const response = await fetch(`/api/resumes/${encodeURIComponent(candidate.id)}/file${download ? "?download=true" : ""}`, { headers });
    if (response.status === 401 && state.token) { logout(false); throw new Error("Your session expired. Please sign in again."); }
    if (!response.ok) {
      const payload = await response.json().catch(() => null);
      throw new Error(payload?.detail || "Unable to load the resume file.");
    }
    return response.blob();
  }
  async function fileUrl(candidate, download = false) {
    return URL.createObjectURL(await fileBlob(candidate, download));
  }
  async function downloadResume(candidate) {
    if (!candidate.has_file) { toast("No resume file is attached.", true); return; }
    try { const url = await fileUrl(candidate, true); const anchor = document.createElement("a"); anchor.href = url; anchor.rel = "noopener"; anchor.download = candidate.file_name || "resume"; document.body.append(anchor); anchor.click(); anchor.remove(); window.setTimeout(() => URL.revokeObjectURL(url), 1000); }
    catch (error) { toast(error.message, true); }
  }
  async function shareResumeOnWhatsApp(candidate) {
    const text = whatsappCandidateSummary(candidate);
    if (!candidate.has_file) {
      window.open(`https://wa.me/?text=${encodeURIComponent(text)}`, "_blank", "noopener,noreferrer");
      toast("No resume is attached; shared the candidate summary only.", true);
      return;
    }
    let blob;
    try { blob = await fileBlob(candidate); }
    catch (error) { toast(error.message, true); return; }
    if (typeof File !== "undefined" && navigator.share) {
      const file = new File([blob], candidate.file_name || "resume", {
        type: candidate.file_mime || blob.type || "application/octet-stream",
      });
      try {
        if (!navigator.canShare || navigator.canShare({ files: [file] })) {
          await navigator.share({ files: [file], text, title: `${candidate.full_name} resume` });
          return;
        }
      } catch (error) {
        if (error.name === "AbortError") return;
      }
    }
    const url = URL.createObjectURL(blob);
    const anchor = document.createElement("a");
    anchor.href = url;
    anchor.rel = "noopener";
    anchor.download = candidate.file_name || "resume";
    document.body.append(anchor);
    anchor.click();
    anchor.remove();
    window.setTimeout(() => URL.revokeObjectURL(url), 1000);
    window.open(`https://wa.me/?text=${encodeURIComponent(text)}`, "_blank", "noopener,noreferrer");
    toast("Resume downloaded. Attach it to the WhatsApp message.");
  }
  function summarySheet(candidate) {
    const skills = String(candidate.skills || "").split(",").map((skill) => skill.trim()).filter(Boolean);
    const preferredLocations = [candidate.preferred_location, candidate.preferred_location_2, candidate.preferred_location_3].filter(Boolean);
    return `<article class="summary-sheet"><p class="eyebrow">CANDIDATE PROFILE</p><h1>${safe(candidate.full_name)}</h1><span class="summary-role">${safe(candidate.role)}</span>
      <div class="summary-meta"><span><strong>Email</strong><br>${safe(candidate.email)}</span><span><strong>Phone</strong><br>${safe(candidate.phone)}</span>${candidate.identity_number ? `<span><strong>PAN / Aadhaar</strong><br>${safe(maskedIdentityNumber(candidate.identity_number))}</span>` : ""}<span><strong>Current location</strong><br>${safe(candidate.current_location)}</span><span><strong>Preferred locations</strong><br>${safe(preferredLocations.join(", ") || "—")}</span><span><strong>Experience</strong><br>${safe(candidate.experience)} years</span><span><strong>Profile status</strong><br>${safe(STATUS_LABEL[candidate.status])}</span><span><strong>Current salary</strong><br>${safe(candidate.current_salary || "—")}</span><span><strong>Expected salary</strong><br>${safe(candidate.expected_salary || "—")}</span><span><strong>Notice period</strong><br>${safe(candidate.notice_period || "—")}</span><span><strong>Profile date</strong><br>${safe(formatDate(candidate.profile_date))}</span></div>
      <h2>Education</h2><p>${safe(candidate.education)}</p>${skills.length ? `<h2>Skills</h2><p>${skills.map(safe).join(" · ")}</p>` : ""}${candidate.remarks ? `<h2>Remarks</h2><p>${safe(candidate.remarks)}</p>` : ""}${candidate.feedback ? `<h2>Feedback</h2><p>${safe(candidate.feedback)}</p>` : ""}</article>`;
  }
  async function openResume(candidate) {
    state.modalCandidate = candidate; $("modal-title").textContent = candidate.full_name; $("modal-filename").textContent = candidate.file_name || "Candidate profile summary";
    $("modal-format").textContent = candidate.file_type || "MANUAL"; $("modal-download").classList.toggle("hidden", !candidate.has_file);
    $("resume-content").innerHTML = `<div class="loading-indicator">Loading resume…</div>`; $("resume-modal").classList.remove("hidden"); syncModalLock();
    try {
      if (candidate.has_file && ["JPEG", "PNG", "PDF"].includes(candidate.file_type)) {
        if (state.modalObjectUrl) URL.revokeObjectURL(state.modalObjectUrl);
        const url = await fileUrl(candidate);
        if (state.modalCandidate?.id !== candidate.id) { URL.revokeObjectURL(url); return; }
        state.modalObjectUrl = url;
        if (["JPEG", "PNG"].includes(candidate.file_type)) $("resume-content").innerHTML = `<img src="${safe(url)}" alt="${safe(candidate.full_name)} resume">`;
        else $("resume-content").innerHTML = `<iframe title="${safe(candidate.full_name)} PDF resume" src="${safe(url)}#toolbar=0"></iframe>`;
      }
      else $("resume-content").innerHTML = summarySheet(candidate);
    } catch (error) { $("resume-content").textContent = error.message; toast(error.message, true); }
  }
  function closeModal() {
    $("resume-modal").classList.add("hidden"); $("resume-content").replaceChildren(); syncModalLock();
    if (state.modalObjectUrl) URL.revokeObjectURL(state.modalObjectUrl);
    state.modalObjectUrl = null; state.modalCandidate = null;
  }
  function previewLocalFile() {
    if (!state.file) {
      const candidate = state.candidates.find((item) => item.id === state.editingId);
      if (candidate?.has_file) openResume(candidate);
      return;
    }
    const candidate = { id: "local-preview", full_name: $("full_name").value || "Attached resume", file_name: state.file.name, file_type: formatOf(state.file), has_file: true };
    $("modal-title").textContent = candidate.full_name; $("modal-filename").textContent = candidate.file_name; $("modal-format").textContent = candidate.file_type; $("modal-download").classList.add("hidden");
    if (state.modalObjectUrl) URL.revokeObjectURL(state.modalObjectUrl);
    const url = URL.createObjectURL(state.file); state.modalObjectUrl = url;
    if (["JPEG", "PNG"].includes(candidate.file_type)) $("resume-content").innerHTML = `<img src="${safe(url)}" alt="Resume preview">`;
    else if (candidate.file_type === "PDF") $("resume-content").innerHTML = `<iframe title="PDF resume preview" src="${safe(url)}#toolbar=0"></iframe>`;
    else { $("resume-content").innerHTML = `<div class="summary-sheet"><h1>${safe(state.file.name)}</h1><p>DOCX attachment · ${safe(prettySize(state.file.size))}</p><p>The original document is attached for download. Candidate details are entered manually.</p></div>`; }
    $("resume-modal").classList.remove("hidden"); syncModalLock();
  }
  function setDateMode(mode) {
    state.dateMode = mode;
    document.querySelectorAll("[data-date-mode]").forEach((button) => button.classList.toggle("selected", button.dataset.dateMode === mode));
    $("date-filter").classList.toggle("hidden", mode !== "date"); $("month-filter").classList.toggle("hidden", mode !== "month"); renderCandidates();
  }
  function debounce(fn, delay = 230) {
    let timer; return (...args) => { clearTimeout(timer); timer = setTimeout(() => fn(...args), delay); };
  }
  function wireEvents() {
    $("hr-login-mode").addEventListener("click", () => setLoginMode("hr"));
    $("admin-login-mode").addEventListener("click", () => setLoginMode("admin"));
    $("login-form").addEventListener("submit", async (event) => { event.preventDefault(); $("login-error").classList.add("hidden"); const button = event.submitter; if (button) button.disabled = true; try { await login($("login-email").value, $("login-password").value, "hr"); } catch (error) { $("login-error").textContent = error.message; $("login-error").classList.remove("hidden"); } finally { if (button) button.disabled = false; } });
    $("admin-login-form").addEventListener("submit", async (event) => {
      event.preventDefault();
      const errorNode = $("admin-login-error");
      const button = event.submitter;
      if (button) button.disabled = true;
      errorNode.classList.add("hidden");
      try {
        await login($("admin-login-email").value, $("admin-login-password").value, "admin");
      } catch (error) {
        errorNode.textContent = error.message;
        errorNode.classList.remove("hidden");
      } finally {
        if (button) button.disabled = false;
      }
    });
    $("admin-setup-form").addEventListener("submit", setupAdminAccount);
    $("show-registration").addEventListener("click", () => showRegistrationView(true));
    $("show-login").addEventListener("click", () => showRegistrationView(false));
    $("registration-form").addEventListener("submit", registerAccount);
    $("account-menu-trigger").addEventListener("click", () => {
      const menu = $("account-menu"); const open = menu.classList.contains("hidden");
      menu.classList.toggle("hidden", !open); $("account-menu-trigger").setAttribute("aria-expanded", String(open));
    });
    $("account-menu").addEventListener("click", (event) => {
      const action = event.target.closest("[data-account-action]")?.dataset.accountAction;
      if (action === "settings") openSettings();
      if (action === "accounts") openAccounts();
      if (action === "activity") openActivity();
      if (action === "logout") { $("account-menu").classList.add("hidden"); logout(); }
    });
    $("admin-manage-accounts").addEventListener("click", openAccounts);
    $("hr-account-list").addEventListener("click", async (event) => {
      const edit = event.target.closest("[data-edit-hr-account]");
      const remove = event.target.closest("[data-delete-hr-account]");
      if (edit) openHRAccountEdit(edit.dataset.editHrAccount);
      if (remove) await deleteHRAccount(remove.dataset.deleteHrAccount);
    });
    $("edit-hr-account-form").addEventListener("submit", saveHRAccount);
    $("profile-settings-form").addEventListener("submit", saveAccountProfile);
    $("password-settings-form").addEventListener("submit", saveAccountPassword);
    $("delete-account-form").addEventListener("submit", deleteAccount);
    $("settings-modal").addEventListener("click", (event) => { if (event.target.closest("[data-close-settings]")) closeSettings(); });
    $("accounts-modal").addEventListener("click", (event) => { if (event.target.closest("[data-close-accounts]")) closeAccounts(); });
    $("hr-account-edit-modal").addEventListener("click", (event) => { if (event.target.closest("[data-close-hr-account-edit]")) closeHRAccountEdit(); });
    $("activity-modal").addEventListener("click", (event) => { if (event.target.closest("[data-close-activity]")) closeActivity(); });
    $("candidate-grid").addEventListener("change", (event) => {
      const select = event.target.closest("[data-card-status]");
      if (select) updateCandidateStatus(select);
    });
    $("export-excel").addEventListener("click", exportExcel);
    $("tab-upload").addEventListener("click", () => switchTab("upload")); $("tab-view").addEventListener("click", () => switchTab("view"));
    $("browse-button").addEventListener("click", (event) => { event.stopPropagation(); $("resume-file").click(); });
    $("dropzone").addEventListener("click", (event) => { if (event.target.id !== "browse-button") $("resume-file").click(); });
    $("dropzone").addEventListener("keydown", (event) => { if (event.key === "Enter" || event.key === " ") { event.preventDefault(); $("resume-file").click(); } });
    $("resume-file").addEventListener("change", (event) => setFile(event.target.files[0]));
    $("dropzone").addEventListener("dragover", (event) => { event.preventDefault(); $("dropzone").classList.add("dragover"); });
    $("dropzone").addEventListener("dragleave", () => $("dropzone").classList.remove("dragover"));
    $("dropzone").addEventListener("drop", (event) => { event.preventDefault(); $("dropzone").classList.remove("dragover"); setFile(event.dataTransfer.files[0]); });
    $("remove-file-button").addEventListener("click", () => { clearFile(); if (state.editingId) $("candidate-form").dataset.hadFile = "true"; });
    $("preview-file-button").addEventListener("click", previewLocalFile); $("clear-button").addEventListener("click", () => {
      const isAdmin = state.user?.is_admin === true;
      clearForm();
      if (isAdmin) switchTab("view");
    });
    $("status-trigger").addEventListener("click", () => {
      const options = $("status-options"); const open = options.classList.contains("hidden");
      options.classList.toggle("hidden", !open); $("status-trigger").setAttribute("aria-expanded", String(open));
    });
    $("status-options").addEventListener("click", (event) => {
      const option = event.target.closest("[data-profile-status]");
      if (option) setProfileStatus(option.dataset.profileStatus);
    });
    $("candidate-form").addEventListener("submit", saveCandidate);
    $("email").addEventListener("blur", checkDuplicate); $("phone").addEventListener("blur", checkDuplicate);
    $("email").addEventListener("input", () => $("duplicate-alert").classList.add("hidden"));
    $("phone").addEventListener("input", () => {
      $("duplicate-alert").classList.add("hidden");
      $("phone").setCustomValidity("");
    });
    $("update-existing-button").addEventListener("click", () => { const candidate = state.candidates.find((item) => item.id === state.duplicateId); if (candidate) populateForm(candidate); });
    const updateFilters = debounce(renderCandidates);
    ["search-filter", "location-filter", "preferred-location-filter", "identity-filter", "role-filter", "experience-filter", "date-filter", "month-filter"].forEach((id) => $(id).addEventListener(["search-filter", "identity-filter"].includes(id) ? "input" : "change", updateFilters));
    document.querySelectorAll("[data-date-mode]").forEach((button) => button.addEventListener("click", () => setDateMode(button.dataset.dateMode)));
    document.querySelectorAll("[data-status-filter]").forEach((button) => button.addEventListener("click", () => { state.filterStatus = button.dataset.statusFilter; document.querySelectorAll("[data-status-filter]").forEach((pill) => pill.classList.toggle("active", pill === button)); renderCandidates(); }));
    $("reset-filters").addEventListener("click", () => { $("search-filter").value = ""; $("location-filter").value = ""; $("preferred-location-filter").value = ""; $("identity-filter").value = ""; $("role-filter").value = ""; $("experience-filter").value = ""; $("date-filter").value = ""; $("month-filter").value = ""; state.filterStatus = ""; document.querySelectorAll("[data-status-filter]").forEach((pill) => pill.classList.toggle("active", pill.dataset.statusFilter === "")); setDateMode("all"); renderCandidates(); });
    $("empty-upload-button").addEventListener("click", () => switchTab("upload"));
    $("candidate-grid").addEventListener("click", async (event) => {
      const menu = event.target.closest("[data-menu]"); const view = event.target.closest("[data-view]"); const action = event.target.closest("[data-action]");
      if (menu) { state.menuId = state.menuId === menu.dataset.menu ? null : menu.dataset.menu; renderCandidates(); return; }
      if (view) { const candidate = state.candidates.find((item) => item.id === view.dataset.view); if (candidate) await openResume(candidate); return; }
      if (action) await doCandidateAction(action.dataset.action, action.dataset.id);
    });
    $("delete-confirm-modal").addEventListener("click", (event) => {
      if (event.target.closest("[data-close-delete]")) closeDeleteConfirmation();
    });
    $("confirm-delete").addEventListener("click", deleteCandidate);
    $("modal-download").addEventListener("click", () => { if (state.modalCandidate) downloadResume(state.modalCandidate); });
    $("resume-modal").addEventListener("click", (event) => { if (event.target.closest("[data-close-modal]")) closeModal(); });
    document.addEventListener("keydown", (event) => { if (event.key === "Escape") { closeModal(); closeSettings(); closeActivity(); closeAccounts(); closeHRAccountEdit(); closeCandidateHistory(); closeDeleteConfirmation(); state.menuId = null; renderCandidates(); } });
    document.addEventListener("click", (event) => {
      if (!event.target.closest(".candidate-actions") && state.menuId) { state.menuId = null; renderCandidates(); }
      if (!event.target.closest(".status-picker")) { $("status-options").classList.add("hidden"); $("status-trigger").setAttribute("aria-expanded", "false"); }
      if (!event.target.closest(".user-controls")) { $("account-menu").classList.add("hidden"); $("account-menu-trigger").setAttribute("aria-expanded", "false"); }
    });
  }
  async function init() {
    populateRoleSelects(); $("profile_date").value = dateToday(); wireEvents();
    const token = storageGet("smarthire_token");
    if (!token) {
      showLogin();
      try {
        await refreshAdminSetupStatus();
      } catch (error) {
        $("login-error").textContent = `Unable to check administrator setup: ${error.message}`;
        $("login-error").classList.remove("hidden");
      }
      return;
    }
    state.token = token;
    try {
      showApp();
      const user = await api("/api/account/profile");
      persistUser(user);
      switchTab(user.is_admin ? "view" : "upload");
      startSessionHeartbeat();
      await refreshCandidates();
    }
    catch { logout(false); }
  }
  init();
})();
