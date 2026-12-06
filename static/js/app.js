/* AI-EMS UI helpers (vanilla JS, no framework — SRS 6.3) */
document.addEventListener("DOMContentLoaded", () => {
  // Mobile sidebar
  const sidebar = document.querySelector(".app-sidebar");
  const backdrop = document.querySelector(".sidebar-backdrop");
  document.querySelectorAll(".sidebar-toggle").forEach((b) => b.addEventListener("click", () => {
    sidebar.classList.toggle("show"); backdrop.classList.toggle("show");
  }));
  if (backdrop) backdrop.addEventListener("click", () => { sidebar.classList.remove("show"); backdrop.classList.remove("show"); });

  // Toasts from Django messages
  document.querySelectorAll(".toast").forEach((el) => new bootstrap.Toast(el, { delay: 6000 }).show());

  // Confirmation dialogs for destructive actions
  const modalEl = document.getElementById("confirmModal");
  if (modalEl) {
    const modal = new bootstrap.Modal(modalEl);
    let pending = null;
    document.querySelectorAll("form[data-confirm]").forEach((f) => f.addEventListener("submit", (e) => {
      if (f.dataset.confirmed) return;
      e.preventDefault();
      pending = f;
      modalEl.querySelector(".confirm-text").textContent = f.dataset.confirm;
      const btn = modalEl.querySelector(".confirm-go");
      btn.className = "btn confirm-go " + (f.dataset.confirmClass || "btn-danger");
      btn.textContent = f.dataset.confirmLabel || "Confirm";
      modal.show();
    }));
    modalEl.querySelector(".confirm-go").addEventListener("click", () => {
      if (pending) { pending.dataset.confirmed = "1"; modal.hide(); pending.requestSubmit ? pending.requestSubmit() : pending.submit(); }
    });
  }

  // KPI sliders
  document.querySelectorAll("input[type=range][data-score]").forEach((r) => {
    const out = document.getElementById(r.dataset.score);
    const labels = ["", "Poor", "Fair", "Good", "Very good", "Excellent"];
    const update = () => {
      out.textContent = r.value;
      const lbl = document.getElementById(r.dataset.score + "_lbl");
      if (lbl) lbl.textContent = labels[r.value];
      const all = [...document.querySelectorAll("input[type=range][data-score]")].map((x) => +x.value);
      const avg = document.getElementById("kpiAverage");
      if (avg) avg.textContent = (all.reduce((a, b) => a + b, 0) / all.length).toFixed(2);
    };
    r.addEventListener("input", update); update();
  });

  const designationOptionsEl = document.getElementById("designationOptionsByDepartment");
  const departmentSelect = document.getElementById("id_department");
  const designationSelect = document.getElementById("id_designation");
  const customDesignationField = document.getElementById("customDesignationField");
  const customDesignationInput = document.getElementById("id_custom_designation");
  if (designationOptionsEl && departmentSelect && designationSelect && customDesignationField && customDesignationInput) {
    const designationsByDepartment = JSON.parse(designationOptionsEl.textContent);
    const otherValue = "__other__";
    const updateCustomDesignation = () => {
      const isOther = designationSelect.value === otherValue;
      customDesignationField.hidden = !isOther;
      customDesignationInput.required = isOther;
    };
    const updateDesignations = (preserveSelection) => {
      const previous = preserveSelection ? designationSelect.value : "";
      const choices = designationsByDepartment[departmentSelect.value] || [];
      designationSelect.replaceChildren(new Option("Select designation", ""));
      choices.forEach((value) => designationSelect.add(new Option(value, value)));
      designationSelect.add(new Option("Other (enter designation)", otherValue));
      if (choices.includes(previous) || previous === otherValue) designationSelect.value = previous;
      updateCustomDesignation();
    };
    departmentSelect.addEventListener("change", () => {
      customDesignationInput.value = "";
      updateDesignations(false);
    });
    designationSelect.addEventListener("change", updateCustomDesignation);
    updateDesignations(true);
  }

  // Attendance: mark all
  document.querySelectorAll("[data-mark-all]").forEach((b) => b.addEventListener("click", () => {
    document.querySelectorAll(`input.btn-check[value="${b.dataset.markAll}"]`).forEach((i) => { i.checked = true; });
  }));

  // Leave form: live duration
  const s = document.getElementById("id_start_date"), en = document.getElementById("id_end_date"), d = document.getElementById("leaveDays");
  if (s && en && d) {
    const calc = () => {
      if (s.value && en.value) {
        const n = Math.round((new Date(en.value) - new Date(s.value)) / 86400000) + 1;
        d.textContent = n > 0 ? `${n} day${n > 1 ? "s" : ""}` : "Invalid range";
        d.className = "badge " + (n > 0 ? "role-badge" : "st-Rejected");
      }
      if (s.value) en.min = s.value;
    };
    s.addEventListener("change", calc); en.addEventListener("change", calc); calc();
  }

  // Refresh page after chatbot creates a leave on leave pages
  document.addEventListener("aiems:action", () => {
    if (document.body.dataset.refreshOnAction) setTimeout(() => location.reload(), 1500);
  });

  // Auto-submit filter selects
  document.querySelectorAll("select[data-autosubmit], input[data-autosubmit]").forEach((el) =>
    el.addEventListener("change", () => el.form.submit()));
});

/* Chart.js defaults */
if (window.Chart) {
  Chart.defaults.font.family = "Inter, system-ui, sans-serif";
  Chart.defaults.color = "#64748b";
  Chart.defaults.plugins.legend.labels.usePointStyle = true;
  Chart.defaults.plugins.legend.labels.boxWidth = 8;
  Chart.defaults.plugins.tooltip.backgroundColor = "#0f172a";
  Chart.defaults.plugins.tooltip.padding = 10;
  Chart.defaults.plugins.tooltip.cornerRadius = 8;
}
window.AIEMS = {
  colors: { indigo: "#6366f1", violet: "#8b5cf6", green: "#10b981", red: "#ef4444", amber: "#f59e0b", sky: "#0ea5e9", slate: "#cbd5e1" },
  grid: { color: "rgba(148,163,184,.15)", drawBorder: false },
};
