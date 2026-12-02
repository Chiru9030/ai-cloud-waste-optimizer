(function ($) {
  "use strict";

  const state = {
    token: sessionStorage.getItem("finops_token") || "",
    username: sessionStorage.getItem("finops_user") || "",
    role: sessionStorage.getItem("finops_role") || "",
    resources: [],
    summary: null,
  };

  function showToast(msg) {
    const $toast = $("<div>").addClass("toast").text(msg);
    $("#toastStack").append($toast);
    setTimeout(function () {
      $toast.fadeOut(250, function () {
        $(this).remove();
      });
    }, 3200);
  }

  function apiFetch(path, options) {
    const opts = Object.assign({ method: "GET", headers: {} }, options || {});
    if (state.token) {
      opts.headers["Authorization"] = "Bearer " + state.token;
    }
    return fetch(path, opts).then(async function (res) {
      const data = await res.json().catch(function () {
        return { detail: "Invalid server JSON response" };
      });
      if (!res.ok) {
        if (res.status === 401) {
          clearAuth();
        }
        throw new Error(data.detail || data.error || "Request failed (" + res.status + ")");
      }
      return data;
    });
  }

  function setAuth(token, user) {
    state.token = token;
    state.username = user.username;
    state.role = user.role;
    sessionStorage.setItem("finops_token", token);
    sessionStorage.setItem("finops_user", user.username);
    sessionStorage.setItem("finops_role", user.role);
    syncAuthUi();
  }

  function clearAuth() {
    state.token = "";
    state.username = "";
    state.role = "";
    sessionStorage.removeItem("finops_token");
    sessionStorage.removeItem("finops_user");
    sessionStorage.removeItem("finops_role");
    syncAuthUi();
  }

  function syncAuthUi() {
    const loggedIn = Boolean(state.token);
    $("#authCard").toggleClass("hidden", loggedIn);
    $("#logoutBtn").toggleClass("hidden", !loggedIn);
    $("#scanBtn, #optimizeAllBtn, #resetBtn").prop("disabled", !loggedIn);
    if (loggedIn) {
      $("#userPill").removeClass("pill-muted").addClass("pill-ok").text(state.username + " (" + state.role + ")");
    } else {
      $("#userPill").removeClass("pill-ok").addClass("pill-muted").text("Signed Out");
    }
  }

  function updateKpis(summary, clusters, azureInfo) {
    state.summary = summary;
    if (!summary) return;
    $("#kpiWasteCount").text(summary.waste_count + " / " + summary.total_resources);
    $("#kpiWastePct").text(summary.waste_percentage + "% waste ratio across monitored workloads");
    $("#kpiSavings").text("$" + summary.total_monthly_savings.toFixed(2));
    $("#kpiAnnual").text("$" + summary.total_annual_savings.toFixed(2) + "/yr • " + summary.total_co2_reduction_kg.toFixed(1) + " kg CO2e/mo");
    $("#kpiSpend").text("$" + summary.total_monthly_spend.toFixed(2));
    const health = Math.max(15, Math.round(100 - summary.waste_percentage * 0.75));
    $("#kpiScore").text(health + " / 100");
    if (clusters) {
      const cText = Object.keys(clusters).map(function (k) { return k + ":" + clusters[k]; }).join(" | ");
      $("#kpiClusters").text("KMeans (" + cText + ")");
    }
    if (azureInfo && azureInfo.mode) {
      $("#connPill").removeClass("pill-muted").addClass("pill-accent").text(azureInfo.is_connected ? "Live Azure SDK" : "Persistent FinOps Engine");
    }
  }

  function getBadgeClass(classification) {
    switch (classification) {
      case "IDLE_WASTE": return "tag-red";
      case "OVERPROVISIONED": return "tag-amber";
      case "ORPHANED_STORAGE": return "tag-purple";
      case "OPTIMIZED": return "tag-sky";
      default: return "tag-green";
    }
  }

  function renderResources() {
    const query = ($("#searchInput").val() || "").trim().toLowerCase();
    const cat = $("#categoryFilter").val() || "ALL";
    const filtered = state.resources.filter(function (r) {
      const matchesCat = cat === "ALL" || r.classification === cat;
      const matchesText =
        !query ||
        r.resource_id.toLowerCase().indexOf(query) !== -1 ||
        r.sku.toLowerCase().indexOf(query) !== -1 ||
        r.region.toLowerCase().indexOf(query) !== -1 ||
        r.classification.toLowerCase().indexOf(query) !== -1;
      return matchesCat && matchesText;
    });

    const $tbody = $("#resourcesBody").empty();
    if (!filtered.length) {
      const $row = $("<tr>").append(
        $("<td>").attr("colspan", "7").addClass("empty-cell").text("No cloud resources match the active filter.")
      );
      $tbody.append($row);
      return;
    }

    filtered.forEach(function (r) {
      const $tr = $("<tr>");

      const $colRes = $("<td>")
        .append($("<div>").css("font-weight", "700").text(r.resource_id))
        .append($("<div>").addClass("muted small").text(r.provider + " • " + r.resource_type + " (" + r.status + ")"));

      const $colSku = $("<td>")
        .append($("<div>").addClass("mono").text(r.sku))
        .append($("<div>").addClass("muted small").text(r.region + " • " + r.pricing_tier));

      const $colTel = $("<td>")
        .append($("<div>").text("CPU " + r.cpu_avg.toFixed(1) + "% • RAM " + r.memory_avg.toFixed(1) + "%"))
        .append($("<div>").addClass("muted small").text("Disk IOPS: " + r.disk_iops));

      const $colAi = $("<td>")
        .append($("<span>").addClass("tag " + getBadgeClass(r.classification)).text(r.classification + " • C" + r.cluster_id))
        .append($("<div>").addClass("muted small").text(r.rationale));

      const $colCost = $("<td>").addClass("num").text("$" + r.monthly_cost.toFixed(2));
      const $colSave = $("<td>").addClass("num text-green").text(
        r.potential_monthly_savings > 0 ? "+$" + r.potential_monthly_savings.toFixed(2) : "$0.00"
      );

      const $colAct = $("<td>").addClass("center");
      if (r.recommended_action && r.recommended_action !== "RETAIN") {
        const cls = r.recommended_action === "DEALLOCATE" ? "btn-danger" : (r.recommended_action === "RESIZE" ? "btn-amber" : "btn-purple");
        const $btn = $("<button>")
          .attr("type", "button")
          .addClass("btn " + cls)
          .text(r.recommended_action)
          .on("click", function () {
            runAction(r.resource_id, r.recommended_action);
          });
        $colAct.append($btn);
      } else {
        $colAct.append($("<span>").addClass("muted small").text("Retained"));
      }

      $tr.append($colRes, $colSku, $colTel, $colAi, $colCost, $colSave, $colAct);
      $tbody.append($tr);
    });
  }

  function drawDoughnutChart(resources) {
    const canvas = document.getElementById("categoryCanvas");
    if (!canvas || !canvas.getContext) return;
    const ctx = canvas.getContext("2d");
    const counts = { IDLE_WASTE: 0, OVERPROVISIONED: 0, ORPHANED_STORAGE: 0, OPTIMAL: 0, OPTIMIZED: 0 };
    resources.forEach(function (r) {
      counts[r.classification] = (counts[r.classification] || 0) + 1;
    });

    const segments = [
      { key: "IDLE_WASTE", val: counts.IDLE_WASTE, color: "#f43f5e" },
      { key: "OVERPROVISIONED", val: counts.OVERPROVISIONED, color: "#f59e0b" },
      { key: "ORPHANED_STORAGE", val: counts.ORPHANED_STORAGE, color: "#a855f7" },
      { key: "OPTIMAL", val: counts.OPTIMAL, color: "#10b981" },
      { key: "OPTIMIZED", val: counts.OPTIMIZED, color: "#0ea5e9" },
    ];
    const total = segments.reduce(function (acc, s) { return acc + s.val; }, 0);
    ctx.clearRect(0, 0, canvas.width, canvas.height);

    const cx = canvas.width / 2;
    const cy = canvas.height / 2;
    const radius = Math.min(cx, cy) - 18;
    if (!total) return;

    let angle = -Math.PI / 2;
    segments.forEach(function (s) {
      if (s.val <= 0) return;
      const slice = (s.val / total) * Math.PI * 2;
      ctx.beginPath();
      ctx.moveTo(cx, cy);
      ctx.arc(cx, cy, radius, angle, angle + slice);
      ctx.closePath();
      ctx.fillStyle = s.color;
      ctx.fill();
      angle += slice;
    });

    ctx.beginPath();
    ctx.arc(cx, cy, radius * 0.6, 0, Math.PI * 2);
    ctx.fillStyle = "#111b31";
    ctx.fill();

    ctx.fillStyle = "#ffffff";
    ctx.font = "bold 20px sans-serif";
    ctx.textAlign = "center";
    ctx.fillText(String(total) + " Assets", cx, cy + 7);
  }

  function drawTrendChart(trends) {
    const canvas = document.getElementById("trendsCanvas");
    if (!canvas || !canvas.getContext) return;
    const ctx = canvas.getContext("2d");
    ctx.clearRect(0, 0, canvas.width, canvas.height);
    if (!trends || !trends.length) return;

    const pad = { left: 56, right: 24, top: 22, bottom: 34 };
    const w = canvas.width - pad.left - pad.right;
    const h = canvas.height - pad.top - pad.bottom;
    const maxVal = Math.max(
      100,
      ...trends.map(function (t) { return Math.max(t.cloud_spend, t.waste_cost, t.savings); })
    ) * 1.1;

    ctx.strokeStyle = "#223252";
    ctx.lineWidth = 1;
    ctx.fillStyle = "#94a3b8";
    ctx.font = "11px sans-serif";
    for (let i = 0; i <= 4; i++) {
      const y = pad.top + (h * i) / 4;
      const labelVal = Math.round(maxVal * (1 - i / 4));
      ctx.beginPath();
      ctx.moveTo(pad.left, y);
      ctx.lineTo(pad.left + w, y);
      ctx.stroke();
      ctx.fillText("$" + labelVal, 6, y + 4);
    }

    function plotSeries(values, color) {
      ctx.beginPath();
      ctx.strokeStyle = color;
      ctx.lineWidth = 2.5;
      values.forEach(function (val, idx) {
        const x = pad.left + (w * idx) / Math.max(1, values.length - 1);
        const y = pad.top + h - (val / maxVal) * h;
        if (idx === 0) ctx.moveTo(x, y);
        else ctx.lineTo(x, y);
      });
      ctx.stroke();
      values.forEach(function (val, idx) {
        const x = pad.left + (w * idx) / Math.max(1, values.length - 1);
        const y = pad.top + h - (val / maxVal) * h;
        ctx.beginPath();
        ctx.arc(x, y, 4, 0, Math.PI * 2);
        ctx.fillStyle = color;
        ctx.fill();
      });
    }

    plotSeries(trends.map(function (t) { return t.cloud_spend; }), "#38bdf8");
    plotSeries(trends.map(function (t) { return t.waste_cost; }), "#f43f5e");
    plotSeries(trends.map(function (t) { return t.savings; }), "#10b981");

    ctx.fillStyle = "#cbd5e1";
    ctx.textAlign = "center";
    trends.forEach(function (t, idx) {
      const x = pad.left + (w * idx) / Math.max(1, trends.length - 1);
      ctx.fillText(t.month, x, pad.top + h + 20);
    });
  }

  function loadAllTelemetry() {
    if (!state.token) return Promise.resolve();
    return Promise.all([
      apiFetch("/recommendations"),
      apiFetch("/api/trends"),
      apiFetch("/api/audit?limit=25"),
    ])
      .then(function ([recData, trendData, auditData]) {
        state.resources = recData.results || [];
        updateKpis(recData.summary, recData.clusters, recData.azure);
        renderResources();
        drawDoughnutChart(state.resources);
        drawTrendChart(trendData.trends || []);
        renderAudit(auditData.events || []);
      })
      .catch(function (err) {
        showToast(err.message);
      });
  }

  function renderAudit(events) {
    const $tbody = $("#auditBody").empty();
    if (!events.length) {
      $tbody.append($("<tr>").append($("<td>").attr("colspan", "8").addClass("empty-cell").text("No remediation events logged yet.")));
      return;
    }
    events.forEach(function (ev) {
      const $tr = $("<tr>").append(
        $("<td>").text((ev.created_at || "").slice(0, 19).replace("T", " ")),
        $("<td>").text(ev.actor),
        $("<td>").addClass("mono").text(ev.resource_id),
        $("<td>").append($("<span>").addClass("tag tag-sky").text(ev.action)),
        $("<td>").addClass("num").text("$" + Number(ev.previous_cost).toFixed(2)),
        $("<td>").addClass("num").text("$" + Number(ev.new_cost).toFixed(2)),
        $("<td>").addClass("num text-green").text("$" + Number(ev.monthly_savings).toFixed(2)),
        $("<td>").addClass("muted small").text(ev.rationale)
      );
      $tbody.append($tr);
    });
  }

  function runAction(resourceId, action) {
    apiFetch("/api/action", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ resource_id: resourceId, action: action }),
    })
      .then(function (data) {
        showToast(data.message);
        return loadAllTelemetry();
      })
      .catch(function (err) {
        showToast(err.message);
      });
  }

  $(function () {
    syncAuthUi();

    $("#demoLoginBtn").on("click", function () {
      apiFetch("/api/auth/demo", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ role: "operator" }),
      })
        .then(function (data) {
          setAuth(data.access_token, data.user);
          showToast("Signed in as Demo FinOps Operator.");
          return loadAllTelemetry();
        })
        .catch(function (err) {
          showToast(err.message);
        });
    });

    $("#loginForm").on("submit", function (e) {
      e.preventDefault();
      apiFetch("/api/auth/login", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          username: $("#loginUsername").val().trim(),
          password: $("#loginPassword").val(),
        }),
      })
        .then(function (data) {
          setAuth(data.access_token, data.user);
          showToast("Authenticated as " + data.user.username);
          return loadAllTelemetry();
        })
        .catch(function (err) {
          showToast(err.message);
        });
    });

    $("#logoutBtn").on("click", function () {
      clearAuth();
      state.resources = [];
      $("#resourcesBody").empty().append(
        $("<tr>").append($("<td>").attr("colspan", "7").addClass("empty-cell").text("Session ended. Sign in to view telemetry."))
      );
      showToast("Signed out cleanly.");
    });

    $("#scanBtn").on("click", function () {
      loadAllTelemetry().then(function () {
        showToast("Telemetry cluster scan refreshed.");
      });
    });

    $("#optimizeAllBtn").on("click", function () {
      apiFetch("/api/optimize-all", { method: "POST" })
        .then(function (data) {
          showToast(data.message);
          return loadAllTelemetry();
        })
        .catch(function (err) {
          showToast(err.message);
        });
    });

    $("#resetBtn").on("click", function () {
      apiFetch("/api/reset", { method: "POST" })
        .then(function (data) {
          showToast(data.message);
          return loadAllTelemetry();
        })
        .catch(function (err) {
          showToast(err.message);
        });
    });

    $("#searchInput, #categoryFilter").on("input change", renderResources);

    $(".tab-btn").on("click", function () {
      const target = $(this).data("tab");
      $(".tab-btn").removeClass("active");
      $(this).addClass("active");
      $("#panelInventory, #panelAdvisor, #panelAudit").addClass("hidden");
      if (target === "inventory") $("#panelInventory").removeClass("hidden");
      if (target === "advisor") $("#panelAdvisor").removeClass("hidden");
      if (target === "audit") $("#panelAudit").removeClass("hidden");
    });

    $("#resourceForm").on("submit", function (e) {
      e.preventDefault();
      const payload = {
        resource_id: $("#resIdInput").val().trim(),
        provider: $("#resProviderInput").val(),
        region: $("#resRegionInput").val().trim(),
        sku: $("#resSkuInput").val().trim(),
        cpu_avg: parseFloat($("#resCpuInput").val()),
        memory_avg: parseFloat($("#resMemInput").val()),
        monthly_cost: parseFloat($("#resCostInput").val()),
        disk_iops: parseInt($("#resIopsInput").val(), 10) || 10,
      };
      apiFetch("/api/resources", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(payload),
      })
        .then(function () {
          showToast("Ingested workload " + payload.resource_id);
          $("#resIdInput").val("");
          return loadAllTelemetry();
        })
        .catch(function (err) {
          showToast(err.message);
        });
    });

    $("#advisorBtn").on("click", function () {
      const focus = $("#advisorFocusInput").val().trim();
      apiFetch("/api/advisor", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ focus: focus }),
      })
        .then(function (data) {
          const adv = data.advisor;
          $("#advisorEngineBadge").text(adv.engine);
          $("#advisorSummary").text(adv.summary);
          const $list = $("#advisorSteps").empty();
          (adv.recommended_cli_runbook || []).forEach(function (step) {
            $list.append(
              $("<li>").text("[" + step.monthly_savings_usd + "/mo] " + step.cli_command)
            );
          });
          showToast("Generated FinOps advisor runbook.");
        })
        .catch(function (err) {
          showToast(err.message);
        });
    });

    if (state.token) {
      loadAllTelemetry();
    }
  });
})(jQuery);
