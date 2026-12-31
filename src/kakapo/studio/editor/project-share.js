// Sharing saves a copy locally. A link describes an already hosted file, never the local workspace.
(() => {
  const sheet = $("pjshare-sheet"), all = $("pjshare-all"), save = $("pjshare-save");
  const counts = $("pjshare-counts"), media = $("pjshare-media"), large = $("pjshare-large");
  const input = $("pjshare-url"), copy = $("pjlink-copy"), result = $("pjshare-result"), status = $("pjshare-status");
  let project, request, summary;

  async function refresh(beforeSave = null) {
    const current = request = {takes:all.checked ? "all" : "chosen"};
    summary = null;
    $("pjshare-changed").hidden = true;
    counts.textContent = t("Checking project…");
    media.textContent = "";
    large.hidden = save.disabled = true;
    save.textContent = t("Save .vsproj");
    try {
      const info = await pjApi("GET", pjUrl("/archive/summary?takes=" + current.takes));
      if (request !== current || !sheet.open) return;
      counts.textContent = [tn(info.tracks, "1 track", "{n} tracks"), tn(info.clips, "1 clip", "{n} clips"),
        tn(info.takes, "1 take", "{n} takes")].join(" · ");
      media.textContent = tn(info.files, "1 file · {size}", "{n} files · {size}", {size:info.bytes ? fileSize(info.bytes) : "0 KB"})
        + (info.video ? " · " + t("Includes video") : "");
      // The archive also includes metadata and the project document.
      large.hidden = info.bytes < 500 * 1024 * 1024;
      summary = info;
    } catch (e) {
      if (request !== current || !sheet.open) return;
      counts.textContent = e.status === 400 ? e.message : t("Media could not be checked.");
      save.textContent = t("Try again");
    }
    save.disabled = false;
    if (!summary || !beforeSave) return;
    if (project !== PJ.id || !pjShown()) {
      counts.textContent = t("This project has changed. Reopen Share.");
      save.disabled = true;
    } else if (summary.revision !== beforeSave.revision) {
      $("pjshare-changed").hidden = false;
    } else {
      pjSaveFile(current.takes, summary.revision);
    }
  }

  function resetLink() {
    copy.disabled = !input.value.trim();
    status.textContent = result.value = "";
    result.hidden = true;
  }

  $("pjshare").onclick = () => {
    if (!PJ.p || sheet.open) return;
    project = PJ.id;
    $("pjshare-name").textContent = PJ.p.name;
    all.checked = false;
    resetLink();
    openSheet(sheet.id);
    refresh();
  };
  $("pjshare-close").onclick = () => sheet.close();
  sheet.addEventListener("close", () => {
    request = summary = project = null;
    input.value = "";
    resetLink();
  });
  all.onchange = () => refresh();
  save.onclick = () => {
    if (project !== PJ.id || !pjShown()) {
      counts.textContent = t("This project has changed. Reopen Share.");
      save.disabled = true;
      return;
    }
    refresh(summary);
  };
  input.oninput = resetLink;
  input.onkeydown = e => {
    if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); copy.click(); }
  };
  copy.onclick = async () => {
    const original = input.value;
    const value = projectLink.parse(original.trim());
    const link = projectLink.webLink(value);
    if (!link) {
      status.textContent = value?.url.includes("?") ? t("Use a public file URL without query parameters.")
                                                  : t("Use a direct public HTTPS link to a .vsproj file.");
      input.focus();
      return;
    }
    try {
      await navigator.clipboard.writeText(link);
      if (sheet.open && input.value === original) status.textContent = t("Project link copied.");
    } catch {
      if (!sheet.open || input.value !== original) return;
      status.textContent = t("Copy the selected link.");
      result.hidden = false;
      result.value = link;
      result.select();
    }
  };
})();
