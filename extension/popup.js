"use strict";

const apiUrlInput = document.getElementById("apiUrlInput");
const demoTokenBtn = document.getElementById("demoTokenBtn");
const scanBtn = document.getElementById("scanBtn");
const optimizeBtn = document.getElementById("optimizeBtn");
const resultsTable = document.getElementById("resultsTable");
const resultsBody = resultsTable.querySelector("tbody");
const tableContainer = document.getElementById("tableContainer");
const statusMsg = document.getElementById("status_msg");
const kpiWaste = document.getElementById("kpiWaste");
const kpiSavings = document.getElementById("kpiSavings");
const azureBadge = document.getElementById("azureBadge");
const dashboardLink = document.getElementById("dashboardLink");

let authToken = "";

function normalizeApiUrl(raw) {
  const value = (raw || "").trim().replace(/\/+$/, "");
  if (!value) {
    return "";
  }
  try {
    const parsed = new URL(value);
    if (parsed.protocol !== "http:" && parsed.protocol !== "https:") {
      return "";
    }
    return parsed.origin;
  } catch (err) {
    console.warn("Invalid API URL input:", err);
    return "";
  }
}

function getApiBase() {
  return normalizeApiUrl(apiUrlInput.value);
}

function loadSavedConfig() {
  if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
    chrome.storage.local.get(["finopsApiBase", "finopsToken"], (res) => {
      if (res && res.finopsApiBase) {
        apiUrlInput.value = res.finopsApiBase;
        updateDashboardLink(res.finopsApiBase);
      }
      if (res && res.finopsToken) {
        authToken = res.finopsToken;
      }
    });
  }
}

function saveConfig(baseUrl, token) {
  if (typeof chrome !== "undefined" && chrome.storage && chrome.storage.local) {
    chrome.storage.local.set({ finopsApiBase: baseUrl, finopsToken: token || "" });
  }
}

function updateDashboardLink(baseUrl) {
  if (baseUrl) {
    dashboardLink.href = baseUrl;
    dashboardLink.classList.remove("hidden");
  } else {
    dashboardLink.classList.add("hidden");
  }
}

function clearElement(node) {
  while (node.firstChild) {
    node.removeChild(node.firstChild);
  }
}

function buildTextNode(tag, className, text) {
  const el = document.createElement(tag);
  if (className) {
    el.className = className;
  }
  el.textContent = text;
  return el;
}

function getBadgeInfo(classification) {
  switch (classification) {
    case "IDLE_WASTE":
      return { label: "IDLE", className: "tag-idle" };
    case "OVERPROVISIONED":
      return { label: "RESIZE", className: "tag-under" };
    case "ORPHANED_STORAGE":
      return { label: "ORPHAN", className: "tag-storage" };
    case "OPTIMIZED":
      return { label: "DONE", className: "tag-done" };
    default:
      return { label: "HEALTHY", className: "tag-optimal" };
  }
}

async function ensureDemoAuth(baseUrl) {
  if (authToken) {
    return authToken;
  }
  const res = await fetch(`${baseUrl}/api/auth/demo`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ role: "operator" }),
  });
  if (!res.ok) {
    throw new Error(`Demo authentication failed (${res.status})`);
  }
  const data = await res.json();
  authToken = data.access_token || "";
  saveConfig(baseUrl, authToken);
  return authToken;
}

demoTokenBtn.addEventListener("click", async () => {
  const baseUrl = getApiBase();
  if (!baseUrl) {
    statusMsg.textContent = "Enter a valid http/https backend URL first.";
    return;
  }
  try {
    authToken = "";
    await ensureDemoAuth(baseUrl);
    updateDashboardLink(baseUrl);
    statusMsg.textContent = "Demo operator session authenticated.";
  } catch (err) {
    console.warn("Extension auth failure:", err);
    statusMsg.textContent = err.message || "Failed to authenticate extension.";
  }
});

scanBtn.addEventListener("click", async () => {
  const baseUrl = getApiBase();
  if (!baseUrl) {
    statusMsg.textContent = "Enter your running FinOps API URL above before scanning.";
    return;
  }

  statusMsg.textContent = "Scanning cloud telemetry and executing K-Means classifier...";
  scanBtn.disabled = true;
  optimizeBtn.classList.add("hidden");
  clearElement(resultsBody);

  try {
    const token = await ensureDemoAuth(baseUrl);
    saveConfig(baseUrl, token);
    updateDashboardLink(baseUrl);

    const response = await fetch(`${baseUrl}/recommendations`, {
      headers: { Authorization: `Bearer ${token}` },
    });
    if (!response.ok) {
      throw new Error(`API returned status ${response.status}`);
    }
    const data = await response.json();
    const resources = data.results || [];

    if (data.azure && data.azure.is_connected) {
      azureBadge.textContent = "Azure Live";
      azureBadge.classList.add("badge-live");
    } else {
      azureBadge.textContent = "Persistent FinOps";
      azureBadge.classList.remove("badge-live");
    }

    if (data.summary) {
      kpiWaste.textContent = `${data.summary.waste_count} / ${data.summary.total_resources}`;
      kpiSavings.textContent = `$${Number(data.summary.total_monthly_savings).toFixed(0)}/mo`;
    }

    displayResults(resources, baseUrl);
    statusMsg.textContent = `Scan complete. Found ${data.summary ? data.summary.waste_count : 0} waste targets.`;
    tableContainer.classList.remove("hidden");

    const actionable = resources.some((r) => r.recommended_action && r.recommended_action !== "RETAIN");
    if (actionable) {
      optimizeBtn.classList.remove("hidden");
    }
  } catch (error) {
    console.warn("Scan error:", error);
    statusMsg.textContent = `Error: ${error.message}`;
  } finally {
    scanBtn.disabled = false;
  }
});

function displayResults(resources, baseUrl) {
  clearElement(resultsBody);
  resources.forEach((resource) => {
    const row = resultsBody.insertRow();

    const resCell = row.insertCell();
    resCell.appendChild(buildTextNode("div", "res-name", String(resource.resource_id)));
    resCell.appendChild(buildTextNode("div", "res-sku", String(resource.region || "")));

    const skuCell = row.insertCell();
    skuCell.appendChild(buildTextNode("div", "sku-label", String(resource.sku)));
    skuCell.appendChild(buildTextNode("div", "cell-muted", `${Number(resource.cpu_avg).toFixed(1)}% CPU`));

    const statusCell = row.insertCell();
    const tagInfo = getBadgeInfo(resource.classification);
    statusCell.appendChild(buildTextNode("span", `tag-badge ${tagInfo.className}`, tagInfo.label));

    const savingsCell = row.insertCell();
    const savings = Number(resource.potential_monthly_savings || 0);
    if (savings > 0) {
      savingsCell.appendChild(buildTextNode("span", "cell-savings", `+$${savings.toFixed(0)}`));
    } else {
      savingsCell.appendChild(buildTextNode("span", "cell-muted", "$0"));
    }

    const actionCell = row.insertCell();
    const action = resource.recommended_action;
    if (action && action !== "RETAIN") {
      const btn = buildTextNode("button", "action-btn", String(action));
      btn.type = "button";
      btn.addEventListener("click", () => executeSingleAction(baseUrl, resource.resource_id, action, actionCell));
      actionCell.appendChild(btn);
    } else {
      actionCell.appendChild(buildTextNode("span", "cell-muted", "Optimal"));
    }
  });
}

async function executeSingleAction(baseUrl, id, action, cell) {
  clearElement(cell);
  cell.appendChild(buildTextNode("span", "cell-applying", "Applying..."));
  try {
    const res = await fetch(`${baseUrl}/api/action`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${authToken}`,
      },
      body: JSON.stringify({ resource_id: id, action: action }),
    });
    const result = await res.json();
    clearElement(cell);
    if (res.ok && result.success) {
      cell.appendChild(buildTextNode("span", "cell-savings", "Applied"));
      statusMsg.textContent = `Executed ${action} on ${id}.`;
      setTimeout(() => scanBtn.click(), 500);
    } else {
      cell.appendChild(buildTextNode("span", "cell-error", "Failed"));
    }
  } catch (err) {
    console.warn("Action failed:", err);
    clearElement(cell);
    cell.appendChild(buildTextNode("span", "cell-error", "Error"));
  }
}

optimizeBtn.addEventListener("click", async () => {
  const baseUrl = getApiBase();
  if (!baseUrl) {
    return;
  }
  statusMsg.textContent = "Executing bulk cloud optimization...";
  optimizeBtn.disabled = true;

  try {
    const token = await ensureDemoAuth(baseUrl);
    const res = await fetch(`${baseUrl}/api/optimize-all`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        Authorization: `Bearer ${token}`,
      },
    });
    const result = await res.json();
    if (res.ok && result.success) {
      statusMsg.textContent = result.message;
      setTimeout(() => scanBtn.click(), 500);
    } else {
      statusMsg.textContent = result.detail || "Bulk optimization failed.";
    }
  } catch (err) {
    console.warn("Bulk optimization failed:", err);
    statusMsg.textContent = "Error executing bulk optimization.";
  } finally {
    optimizeBtn.disabled = false;
  }
});

loadSavedConfig();
