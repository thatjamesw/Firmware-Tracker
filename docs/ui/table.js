const columns = [
  ["Category", "category"], ["Device", "name"], ["Latest", "version"],
  ["Released", "date"], ["Age", "age"], ["Source"], ["Details"]
];

function createTable(state, render) {
  const table = document.createElement("table");
  const caption = table.createCaption();
  caption.className = "sr-only";
  caption.textContent = "Tracked firmware. Use the column buttons or Sort by to change the order.";
  const header = table.createTHead().insertRow();
  for (const [title, key] of columns) {
    const th = document.createElement("th");
    th.scope = "col";
    header.appendChild(th);
    if (!key) {
      th.textContent = title;
      continue;
    }
    const button = document.createElement("button");
    button.className = "sort-button";
    button.dataset.key = key;
    button.setAttribute("aria-label", `Sort by ${title.toLowerCase()}`);
    button.innerHTML = `${title} <span aria-hidden="true"></span>`;
    button.addEventListener("click", () => {
      state.sortDir = state.sortKey === key && state.sortDir === "asc" ? "desc" : "asc";
      state.sortKey = key;
      render();
    });
    th.appendChild(button);
  }
  table.createTBody();
  document.getElementById("table-container").appendChild(table);
  return table;
}

// Keep sort controls mounted so filtering and sorting preserve keyboard focus.
export function tableBody(state, render) {
  const table = document.querySelector("#table-container table") || createTable(state, render);
  for (const button of table.tHead.querySelectorAll("button")) {
    const active = state.sortKey === button.dataset.key;
    const ascending = state.sortDir === "asc";
    if (active) button.parentElement.setAttribute("aria-sort", ascending ? "ascending" : "descending");
    else button.parentElement.removeAttribute("aria-sort");
    button.querySelector("span").textContent = active ? (ascending ? "↑" : "↓") : "↕";
  }
  const body = table.tBodies[0];
  body.replaceChildren();
  return body;
}
