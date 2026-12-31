// ---- reading a book with one voice (books.py, Runner): chosen here by the user, never fallen back to. Every line is the
// narrator's, no language model is asked, and a chapter that has lines of its own is never taken over.
const READ_STEPS = {cast: ["split", "cast", "direct", "generate", "export"], one_voice: ["split", "generate", "export"]};
const oneVoiceHere = () => MODE === "book" && BOOKCH?.method === "one_voice" && LINES.book.length > 0;
const oneVoiceJob = bid => BJOB && BJOB.book === bid && BJOB.reading === "one_voice" ? BJOB : null;
// what can read a book: the bank's voices, or the only voice of a speech model that has just one of its own (its facts'
// fixed_voice, shown by the model's name). That one is no voice of the bank, which may be empty
const fixedVoice = () => INFO?.facts?.fixed_voice || null;
const bookVoices = () => fixedVoice() ? [fixedVoice()] : INFO.voices.map(v => v.name);
// the voices to choose from. One that this bank does not have is named and has to be replaced: no other is picked for it
function oneVoiceChoices(select, bid) {
  const book = BOOK?.id === bid ? BOOK : null, voices = bookVoices();
  const wanted = fixedVoice() || oneVoiceJob(bid)?.narrator || book?.narrator || INFO.narrator || "", here = voices.includes(wanted);
  const none = here ? [] : [new Option(wanted ? t("Unavailable · {id}", {id: wanted}) : t("Choose a voice…"), "")];
  select.replaceChildren(...none, ...voices.map(v => new Option(voiceName(v), v)));
  select.value = here ? wanted : "";
}
// a Director is the local language model that splits prose, casts it and directs it: chosen under Settings
function setUpDirector() { if ($("pksheet").open) $("pksheet").close(); openSetup(null, "ai"); studioUI.views.revealRole("llm"); }
$("setupsheet").addEventListener("close", () => { if (MODE === "book" && BOOKCH && !LINES.book.length) refreshChapter(); });

const ONE = {ch: null, read: null, run: 0, previewing: false, url: null};  // the sheet: its chapter, the passage it shows, the preview that is on
const oneVoiceOpen = ch => $("onevoice").open && ONE.ch === ch && BOOKCH === ch;
async function openOneVoice() {
  if (!(await bookVoiced())) return;
  ONE.ch = BOOKCH;
  $("ov-chapter").textContent = BOOKCH.chapter.title;
  oneVoiceChoices($("ov-voice"), BOOKCH.book.id);
  openSheet("onevoice"); oneVoicePassage();
}
function oneVoiceIdle(status = "") {
  ONE.run++; ONE.previewing = false;
  if (ONE.url && PLAYER.dataset.url === ONE.url && !PLAYER.paused) PLAYER.pause();
  ONE.url = null;
  $("ov-preview").textContent = t("Preview"); $("ov-status").textContent = status;
}
async function oneVoicePassage() {  // the chapter's first lines, as this voice would be asked for them (nothing is saved)
  const ch = ONE.ch, narrator = $("ov-voice").value;
  oneVoiceIdle(); ONE.read = null; $("ov-text").textContent = "";
  $("ov-preview").disabled = $("ov-go").disabled = true;
  if (!narrator) return;
  const run = ONE.run, mine = () => oneVoiceOpen(ch) && run === ONE.run;
  let r;
  try { r = await api(`/api/books/${ch.book.id}/chapters/${ch.chapter.n}/one-voice?narrator=${encodeURIComponent(narrator)}`); }
  catch (e) { if (mine()) $("ov-status").textContent = e.message; return; }
  if (!mine()) return;
  ONE.read = r;
  $("ov-text").textContent = r.passage.map(x => x.text).join("\n");
  $("ov-preview").disabled = $("ov-go").disabled = !r.passage.length;
  if (!r.passage.length) $("ov-status").textContent = t("This chapter has no text to read.");
}
function heardToTheEnd(url) {  // true when it played to its end, false when it was paused or something else played
  return new Promise(resolve => {
    const done = () => { ["pause", "emptied"].forEach(x => PLAYER.removeEventListener(x, done)); resolve(PLAYER.dataset.url === url && PLAYER.ended); };
    const started = playUrl(url);
    ["pause", "emptied"].forEach(x => PLAYER.addEventListener(x, done));
    Promise.resolve(started).catch(done);
  });
}
async function oneVoicePreview() {
  const ch = ONE.ch, read = ONE.read; if (!read) return;
  if (ONE.previewing) return oneVoiceIdle();
  PLAYER.wake();  // in the click, before anything is awaited
  if (!(await useReadySpeech())) { if (oneVoiceOpen(ch)) chooseNarrator({still: () => oneVoiceOpen(ch), run: oneVoicePreview}); return; }
  if (!oneVoiceOpen(ch) || ONE.read !== read) return;
  oneVoiceIdle(); ONE.previewing = true; $("ov-preview").textContent = t("Stop");
  const run = ONE.run, mine = () => oneVoiceOpen(ch) && run === ONE.run;
  try {
    for (const req of read.passage) {  // the job asks for the same audio, so what is heard here is not made twice
      $("ov-status").textContent = t("Generating…");
      const made = await api("/api/tts", {...req, ref_id: req.ref_id || DEFAULT_REF[req.voice] || null});
      if (!mine()) return;
      $("ov-status").textContent = ""; ONE.url = made.url;
      if (!(await heardToTheEnd(made.url)) || !mine()) break;
    }
    if (mine()) oneVoiceIdle();
  } catch (e) { if (mine()) oneVoiceIdle(t("Generation failed: {err}", {err: e.message})); }
}
async function oneVoiceRead() {
  const ch = ONE.ch, narrator = $("ov-voice").value; if (!narrator || !ONE.read) return;
  if (!(await useReadySpeech())) { if (oneVoiceOpen(ch)) chooseNarrator({still: () => oneVoiceOpen(ch), run: oneVoiceRead}); return; }
  if (!oneVoiceOpen(ch) || $("ov-voice").value !== narrator) return;
  $("onevoice").close();
  bookRun([ch.chapter.n], READ_STEPS.one_voice, null, {reading: "one_voice", narrator});
}
$("ov-voice").onchange = oneVoicePassage;
$("ov-preview").onclick = oneVoicePreview;
$("ov-go").onclick = oneVoiceRead;
$("ov-cancel").onclick = () => $("onevoice").close();
$("onevoice").addEventListener("close", () => oneVoiceIdle());

// ---- the same choice for several chapters, in the sheet of Remaining Chapters
const pickReading = () => $("pk-reading").value;
const pickTaken = c => pickReading() === "one_voice" && c.progress.lines > 0 && !c.progress.one_voice;  // it has lines with their own voices
function pickReadingShown() {  // the chapters this reading may work on; those it may not are unticked and cannot be ticked
  const one = pickReading() === "one_voice", needs = !one && BOOKCH?.director === false;
  $("pk-voice-row").hidden = !one; $("pk-director").hidden = !needs;
  $("pk-reading-hint").textContent = one ? t("The narrator reads every line and no language model is used. Chapters whose characters already have voices are left out.")
    : needs ? t("Finding who speaks, casting and directing need a Director, a language model on this computer. None is set up.")
    : t("Each chapter is split, cast, directed, generated and exported.");
  pickBoxes().forEach(b => {
    const c = PICK.chapters[+b.dataset.k], taken = pickTaken(c);
    if (b.disabled && !taken) b.checked = c.progress.state !== "done";
    b.disabled = taken; b.closest("label").classList.toggle("off", taken);
  });
  pickChanged();
}
function pickReadingStart(bid, plan) {  // a book that is being read with one voice goes on so. A reviewed queue was reviewed as a cast one, and stays so
  $("pk-reading").disabled = !!plan;
  $("pk-reading").value = !plan && (oneVoiceHere() || oneVoiceJob(bid)) ? "one_voice" : "cast";
  oneVoiceChoices($("pk-voice"), bid); pickReadingShown();
}
$("pk-reading").onchange = pickReadingShown;
$("pk-voice").onchange = () => pickChanged();
$("pk-director").onclick = setUpDirector;
