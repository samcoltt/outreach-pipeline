// Every table.grid: click a header to sort, type in an input.filter (data-table="<id>") to filter rows.
document.addEventListener("click", (e) => {
  const th = e.target.closest("table.grid th");
  if (!th) return;
  const i = [...th.parentNode.children].indexOf(th);
  const dir = th.dataset.dir === "asc" ? "desc" : "asc";
  th.parentNode.querySelectorAll("th").forEach((h) => delete h.dataset.dir);
  th.dataset.dir = dir;
  const body = th.closest("table").tBodies[0];
  const val = (r) => (r.cells[i]?.textContent || "").trim();
  const rows = [...body.rows].sort((a, b) => {
    const x = val(a), y = val(b), nx = parseFloat(x), ny = parseFloat(y);
    const c = isNaN(nx) || isNaN(ny) ? x.localeCompare(y) : nx - ny;
    return dir === "asc" ? c : -c;
  });
  body.append(...rows);
});

document.addEventListener("input", (e) => {
  if (!e.target.matches("input.filter")) return;
  const term = e.target.value.toLowerCase();
  for (const r of document.getElementById(e.target.dataset.table).tBodies[0].rows)
    r.hidden = !r.textContent.toLowerCase().includes(term);
});

document.addEventListener("keydown", (e) => {
  if (e.key === "Escape") document.getElementById("drawer").innerHTML = "";
});

// Settings tabs switch in place; the URL keeps ?tab= so Refresh and Save land on the same tab.
document.addEventListener("click", (e) => {
  const a = e.target.closest(".subnav a[data-tab]");
  if (!a) return;
  e.preventDefault();
  for (const el of document.querySelectorAll("[data-tab]"))
    el.matches("a") ? el.classList.toggle("on", el === a) : (el.hidden = el.dataset.tab !== a.dataset.tab);
  history.replaceState(null, "", a.href);
});
