(() => {
  const hostSelect = document.querySelector("[data-torrent-host]");
  if (hostSelect) {
    hostSelect.addEventListener("change", () => {
      const target = hostSelect.value;
      if (target && target !== window.location.href) {
        window.location.assign(target);
      }
    });
  }

  const list = document.querySelector("[data-torrent-list]");
  if (!list) {
    return;
  }

  const refreshUrl = list.dataset.refreshUrl;
  const visibleInterval = Number(list.dataset.visibleInterval || 4000);
  const hiddenInterval = Number(list.dataset.hiddenInterval || 60000);
  const messages = document.querySelector("[data-messages]");
  let timer = 0;
  let inFlight = false;

  const showMessage = (message, category) => {
    if (!messages || !message) return;
    const item = document.createElement("div");
    item.className = `message ${category || "success"}`;
    item.textContent = message;
    messages.replaceChildren(item);
  };

  const schedule = () => {
    window.clearTimeout(timer);
    const interval = document.hidden ? hiddenInterval : visibleInterval;
    timer = window.setTimeout(refresh, interval);
  };

  // With no `selected` attribute a browser shows the first enabled option, so compare
  // against that; `defaultSelected` alone would read such a select as edited forever.
  const isChanged = (select) => {
    const options = Array.from(select.options);
    if (select.multiple) return options.some((o) => o.selected !== o.defaultSelected);
    let initial = options.findIndex((o) => o.defaultSelected);
    if (initial < 0) initial = options.findIndex((o) => !o.disabled);
    return select.selectedIndex !== initial;
  };

  // The list is replaced wholesale, which would discard a half-made choice or typed
  // number in a per-torrent control. Hold the refresh while one is focused or changed.
  const isEditing = () => {
    const active = document.activeElement;
    if (
      active &&
      list.contains(active) &&
      active.matches("input, select, textarea")
    ) {
      return true;
    }
    for (const control of list.querySelectorAll("input[name], select[name], textarea[name]")) {
      if (control.type === "hidden" || control.type === "submit") {
        continue;
      }
      if (control.tagName === "SELECT") {
        if (isChanged(control)) {
          return true;
        }
      } else if (control.type === "checkbox" || control.type === "radio") {
        if (control.checked !== control.defaultChecked) {
          return true;
        }
      } else if (control.value !== control.defaultValue) {
        return true;
      }
    }
    return false;
  };

  const refresh = async () => {
    if (inFlight || !refreshUrl) {
      schedule();
      return;
    }
    if (isEditing()) {
      list.classList.add("is-editing");
      schedule();
      return;
    }
    list.classList.remove("is-editing");

    inFlight = true;
    try {
      const response = await fetch(refreshUrl, {
        cache: "no-store",
        credentials: "same-origin",
        headers: { "X-Requested-With": "fetch" },
      });
      const html = await response.text();
      const open = Array.from(list.querySelectorAll("details[open]"), (d) => d.closest("article").id);
      list.innerHTML = html;
      for (const id of open) {
        const details = list.querySelector(`#${id} details`);
        if (details) details.open = true;
      }
      list.classList.toggle("is-stale", !response.ok);
    } catch (_error) {
      list.classList.add("is-stale");
    } finally {
      inFlight = false;
      schedule();
    }
  };

  list.addEventListener("submit", async (event) => {
    const form = event.target.closest("form");
    if (!form || form.method.toLowerCase() !== "post") return;
    const action = new URL(form.action, window.location.href);
    if (!/^\/torrents\/\d+\//.test(action.pathname)) return;
    event.preventDefault();
    if (inFlight) return;
    window.clearTimeout(timer);
    inFlight = true;
    const submitter = event.submitter;
    if (submitter) submitter.disabled = true;
    list.setAttribute("aria-busy", "true");
    try {
      const response = await fetch(action, {
        method: "POST",
        body: new FormData(form),
        credentials: "same-origin",
        headers: { "X-Requested-With": "fetch" },
      });
      const data = await response.json();
      if (typeof data.html !== "string") throw new Error("missing canonical torrent list");
      list.innerHTML = data.html;
      list.classList.toggle("is-stale", !data.list_ok);
      showMessage(data.message, data.category);
    } catch (_error) {
      list.classList.add("is-stale");
      showMessage("Could not refresh the torrent state.", "error");
    } finally {
      list.removeAttribute("aria-busy");
      inFlight = false;
      schedule();
    }
  });

  document.addEventListener("visibilitychange", () => {
    window.clearTimeout(timer);
    if (document.hidden) {
      schedule();
    } else {
      refresh();
    }
  });

  window.addEventListener("pageshow", () => {
    if (!document.hidden) {
      refresh();
    }
  });

  schedule();
})();
