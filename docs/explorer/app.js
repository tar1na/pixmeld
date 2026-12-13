// PixMeld operation explorer. Reads window.PIXMELD from catalog.js.
(() => {
  const data = window.PIXMELD;
  const $ = (id) => document.getElementById(id);
  const byId = new Map(data.entries.map((e) => [e.id, e]));
  let sample = "curl";
  let current = null;

  const escape = (text) =>
    String(text).replace(/[&<>"]/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;" })[c]);
  // Field and note texts use `backticks` for names and values.
  const inline = (text) => escape(text).replace(/`([^`]+)`/g, "<code>$1</code>");
  const show = (value) => (value === null || value === undefined ? "—" : typeof value === "string" ? value : JSON.stringify(value));

  $("release").textContent = "v" + data.version;
  $("version").textContent = data.rendered_with;

  for (const category of data.categories) {
    const option = document.createElement("option");
    option.value = option.textContent = category;
    $("category").append(option);
  }

  function renderIndex() {
    const query = $("search").value.trim().toLowerCase();
    const category = $("category").value;
    const nav = $("index");
    nav.textContent = "";
    let shown = 0;
    for (const group of data.categories) {
      if (category && group !== category) continue;
      const items = data.entries.filter(
        (e) =>
          e.category === group &&
          (!query || [e.title, e.summary, e.task || "", ...e.ops].join(" ").toLowerCase().includes(query)),
      );
      if (!items.length) continue;
      const heading = document.createElement("h3");
      heading.textContent = group;
      nav.append(heading);
      for (const e of items) {
        const link = document.createElement("a");
        link.href = "#" + e.id;
        link.innerHTML = `<span>${escape(e.title)}</span><small>${escape(e.ops.length > 1 ? "recipe" : e.ops[0])}</small>`;
        if (current && e.id === current.id) link.setAttribute("aria-current", "page");
        nav.append(link);
        shown++;
      }
    }
    if (!shown) nav.innerHTML = "<p>No operation matches.</p>";
  }

  function rows(fields, nested) {
    return fields
      .map((f) => {
        const limits = f.limits ? `<small>${escape(f.limits)}</small>` : "";
        const row = `<tr${nested ? ' class="nested"' : ""}><td>${escape(f.name)}</td><td>${escape(f.type)}${limits}</td><td>${escape(show(f.default))}</td><td>${inline(f.text)}</td></tr>`;
        return row + (f.fields ? rows(f.fields, true) : "");
      })
      .join("");
  }

  function renderSample() {
    for (const tab of document.querySelectorAll(".tabs [data-sample]")) {
      tab.setAttribute("aria-selected", String(tab.dataset.sample === sample));
    }
    $("sample").textContent = current.samples[sample];
    const hints = {
      curl: "Start a server with <code>pixmeld serve</code> or Docker, then run this next to the input file.",
      python: "Uses the <code>requests</code> package against a running PixMeld server.",
      mcp: "The tool call an AI agent makes through <code>pixmeld mcp --local</code>. Ask in plain words; the agent fills in these arguments.",
      recipe: "Send this to <code>/v1/render</code> or <code>/v1/jobs</code>, or add more steps to its <code>operations</code>.",
    };
    $("hint").innerHTML = hints[sample];
  }

  function render(id) {
    current = byId.get(id) || data.entries[0];
    const e = current;
    document.title = `${e.title} · PixMeld`;
    $("crumb").textContent = [e.category, e.ops.join(" → ")].join(" / ");
    $("title").textContent = e.title;
    $("summary").textContent = e.summary;
    $("figure").classList.toggle("light", e.backdrop === "light");
    $("before").src = e.images.before;
    $("after").src = e.images.after;
    $("before").alt = `${e.title}: input image`;
    $("after").alt = `${e.title}: result`;
    const [inSize, outSize] = e.sizes || [];
    const size = (s) => (s ? ` · ${s[0]} × ${s[1]}` : "");
    $("before-label").textContent = "Before" + size(inSize);
    $("after-label").textContent = "After" + size(outSize);
    $("path").innerHTML = `<b>POST</b> ${escape(e.samples.path)}`;
    $("options-section").hidden = !e.fields;
    if (e.fields) {
      $("options").tBodies[0].innerHTML = e.fields.length
        ? rows(e.fields)
        : '<tr><td class="empty" colspan="4">No options.</td></tr>';
    }
    $("notes-section").hidden = !e.notes.length;
    $("notes").innerHTML = e.notes.map((n) => `<li>${inline(n)}</li>`).join("");
    renderSample();
    renderIndex();
  }

  $("output").tBodies[0].innerHTML = rows(data.output);
  for (const tab of document.querySelectorAll(".tabs [data-sample]")) {
    tab.addEventListener("click", () => {
      sample = tab.dataset.sample;
      renderSample();
    });
  }
  $("copy").addEventListener("click", async () => {
    try {
      await navigator.clipboard.writeText(current.samples[sample]);
      $("copy").textContent = "Copied";
    } catch {
      $("copy").textContent = "Select and copy";
    }
    setTimeout(() => ($("copy").textContent = "Copy"), 1600);
  });
  $("search").addEventListener("input", renderIndex);
  $("category").addEventListener("change", renderIndex);
  window.addEventListener("hashchange", () => {
    render(location.hash.slice(1));
    $("entry").focus({ preventScroll: true });
    window.scrollTo(0, 0);
  });
  render(location.hash.slice(1));
})();
