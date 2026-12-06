"use strict";
(function contentMain() {
  "use strict";
  const {BOUND, MAX_DRAFT, normalize, deliver, project, terminalPadding, editorSeparator} = IBPCore;
  const DELAY_MS = 100, ARM_MS = 15000;
  let armed = null, operation = null, statusNode = null, statusTimer = 0;
  // Track a single native terminal padding node, by identity. This is not a
  // general rule for arbitrary authored BRs. Clear on external edit.
  let nativePadding = null;
  let inserting = false;
  const readDraft = e => project(e, nativePadding);
  window.addEventListener("input", event => {
    if (!inserting) {
      nativePadding = null;
      // A trusted input outside our synchronous native edit is external.
      // Do not continue across a concurrent user/IME mutation even if the
      // resulting draft happens to match the expected prefix.
      if (operation && event.isTrusted &&
          (event.target === operation.editor || operation.editor.contains(event.target))) {
        operation.cancelled = true;
      }
    }
  }, true);
  function status(message, transient = false) {
    clearTimeout(statusTimer);
    if (!statusNode || !statusNode.isConnected) {
      const host = document.createElement("div");
      host.setAttribute("data-chromofox-ibp-status", "");
      Object.assign(host.style, {position:"fixed", bottom:"18px", left:"18px", zIndex:"2147483647", pointerEvents:"none"});
      const shadow = host.attachShadow({mode:"closed"});
      statusNode = document.createElement("div");
      statusNode.setAttribute("role", "status");
      statusNode.setAttribute("aria-live", "polite");
      Object.assign(statusNode.style, {background:"#202124", color:"#fff", padding:"10px 14px", font:"14px system-ui", borderRadius:"8px", boxShadow:"0 2px 8px #0005", maxWidth:"420px"});
      shadow.append(statusNode);
      document.documentElement.append(host);
    }
    statusNode.textContent = "IBP: " + message;
    statusNode.hidden = false;
    if (transient) statusTimer = setTimeout(() => { if (statusNode) statusNode.hidden = true; }, 8000);
  }
  function composer() {
    const e = document.querySelector("#prompt-textarea");
    if (!e || document.activeElement !== e || !(e.tagName === "TEXTAREA" || e.isContentEditable)) return null;
    return e;
  }
  function caret(e) {
    if (e.tagName === "TEXTAREA")
      return e.selectionStart === e.selectionEnd ? [e, e.selectionStart] : null;
    const s = document.getSelection();
    if (!s || !s.isCollapsed || !s.anchorNode || !e.contains(s.anchorNode)) return null;
    return [s.anchorNode, s.anchorOffset];
  }
  function sameCaret(a, b) { return a && b && a[0] === b[0] && a[1] === b[1]; }
  function placeholder(n) {
    return n && n.nodeType === 1 && n.tagName === "BR" &&
      !n.nextSibling && (n.classList.contains("ProseMirror-trailingBreak") ||
      n.parentNode.childNodes.length === 1 || n === nativePadding);
  }
  function trailingDecoration(e, n) {
    return placeholder(n) ||
      (editorSeparator(e, n) && placeholder(n.nextSibling));
  }
  function atEnd(e) {
    const c = caret(e);
    if (!c) return false;
    if (e.tagName === "TEXTAREA") return c[1] === e.value.length;
    // Walk the exact DOM boundary, not just Range.toString(): an empty
    // paragraph still represents a newline and must not be skipped.
    let [node, offset] = c;
    if (node.nodeType === 3) {
      if (offset !== node.length) return false;
    } else if (node.nodeType === 1) {
      if (offset !== node.childNodes.length && !trailingDecoration(e, node.childNodes[offset])) return false;
    } else return false;
    while (node !== e) {
      if (node.nextSibling && !trailingDecoration(e, node.nextSibling)) return false;
      node = node.parentNode;
      if (!node) return false;
    }
    return true;
  }
  // A logical end caret after the last paragraph is not necessarily a
  // native editing insertion point inside that paragraph (notably Gecko).
  // Canonicalize only an already validated end position. No DOM content
  // mutation, no deletion, and no reclassification of actual line breaks.
  function prepareEndCaret(e) {
    if (!atEnd(e)) return false;
    if (e.tagName === "TEXTAREA") return true;
    const c = caret(e);
    let block = e.lastChild;
    if (block?.nodeType !== 1 || !["P","DIV"].includes(block.tagName)) block = e;
    if (c[0] !== e && c[0] !== block) return true;
    if (block === e && !placeholder(e.lastChild)) return true;
    const r = document.createRange();
    if (placeholder(block.lastChild)) {
      const preceding = block.lastChild.previousSibling;
      r.setStartBefore(editorSeparator(e, preceding) ? preceding : block.lastChild);
    } else r.setStart(block, block.childNodes.length);
    r.collapse(true);
    const s = document.getSelection();
    s.removeAllRanges();
    s.addRange(r);
    return atEnd(e);
  }
  function eligible(e) {
    try { return !!e && atEnd(e) && readDraft(e).length < MAX_DRAFT; } catch { return false; }
  }
  function cancel() {
    if (operation) operation.cancelled = true;
    if (armed) {
      clearTimeout(armed.timer);
      armed = null;
      if (!operation) status("Disarmed.", true);
    }
  }
  // Explicit two-step gesture. Ordinary Ctrl+V and Ctrl+Shift+V are untouched.
  window.addEventListener("keydown", event => {
    if (!event.isTrusted) return;
    if (operation) {
      operation.cancelled = true;
      // In particular, do not let Enter submit a partially inserted draft.
      // Scope suppression to the active composer, not unrelated page UI.
      if (composer() === operation.editor) {
        event.preventDefault(); event.stopImmediatePropagation();
      }
      return;
    }
    if (event.key === "Escape" && armed) {
      cancel(); event.preventDefault(); event.stopImmediatePropagation(); return;
    }
    if (event.ctrlKey && event.altKey && !event.shiftKey && !event.metaKey &&
        event.code === "KeyV" && !event.repeat && !event.getModifierState("AltGraph")) {
      const e = composer();
      if (!e) return;
      event.preventDefault(); event.stopImmediatePropagation();
      cancel();
      if (!eligible(e)) { status("Focus the end of a supported draft (no selection).", true); return; }
      armed = {editor:e, href:location.href, initial:readDraft(e), caret:caret(e), timer:setTimeout(cancel, ARM_MS)};
      status("Armed for 15 seconds. Press Ctrl+V; Esc cancels.");
      return;
    }
    if (armed && !["Control","Alt","Shift","Meta"].includes(event.key) &&
        !(event.ctrlKey && event.code === "KeyV" && !event.altKey && !event.metaKey)) cancel();
  }, true);
  window.addEventListener("blur", cancel, true);
  window.addEventListener("pointerdown", e => { if (e.isTrusted) cancel(); }, true);
  document.addEventListener("visibilitychange", () => { if (document.hidden) cancel(); });
  window.addEventListener("compositionstart", e => { if (e.isTrusted) cancel(); }, true);
  window.addEventListener("paste", event => {
    if (!event.isTrusted) return;
    if (operation) { event.preventDefault(); event.stopImmediatePropagation(); operation.cancelled = true; return; }
    if (!armed) return;
    const target = armed;
    clearTimeout(target.timer);
    armed = null;
    const e = composer();
    const raw = event.clipboardData?.getData("text/plain");
    // Leave ordinary short pastes and non-text content entirely alone.
    if (typeof raw !== "string" || raw.length <= BOUND || event.clipboardData.files.length) {
      status("IBP not applied; ordinary paste.", true);
      return;
    }
    // An explicitly armed long paste must fail closed if the target changed.
    // Do not unexpectedly hand the long payload back to the attachment path.
    if (e !== target.editor || target.href !== location.href || !eligible(e) ||
        readDraft(e) !== target.initial || !sameCaret(target.caret, caret(e))) {
      event.preventDefault(); event.stopImmediatePropagation();
      status("Stopped: armed draft or caret changed. Clipboard unchanged.", true);
      return;
    }
    // Reject unsupported payloads before beginning; the clipboard remains intact.
    if (target.initial.length + normalize(raw).length > MAX_DRAFT || raw.includes("\0")) {
      event.preventDefault(); event.stopImmediatePropagation();
      status("Unsupported payload (250,000-code-unit local ceiling or NUL). Clipboard unchanged.", true);
      return;
    }
    event.preventDefault(); event.stopImmediatePropagation();
    const op = {cancelled:false, editor:e, href:location.href};
    operation = op;
    status("Starting bounded insertion. Esc cancels; do not type or change focus.");
    // Leave the paste handler before using an editing command (Firefox disallows nested commands).
    setTimeout(async () => {
      const started = performance.now();
      // Gecko/ProseMirror discarded isolated insertLineBreak edits in the
      // independent model fixture. Try a native paragraph edit instead.
      // This emits no keyboard event or application command; live compatibility
      // and submission safety remain unqualified until tested.
      const lineSafe = e.isContentEditable && e.classList.contains("ProseMirror") &&
        /Firefox\//.test(navigator.userAgent);
      const adapter = {
        valid() {
          return !op.cancelled && !document.hidden && document.hasFocus() && e.isConnected &&
            composer() === e && location.href === op.href && atEnd(e);
        },
        read() { return readDraft(e); },
        insert(chunk) {
          // Standards-based editor surface; no synthetic paste events, private editor API or clipboard writes.
          // execCommand is deprecated; this adapter is experimental until real-browser qualification.
          // The current end may be represented by a root-level DOM range
          // after a paragraph. Move into the same logical final line first.
          if (!prepareEndCaret(e)) return false;
          let ok;
          // Keep existing padding only during the native edit. Recompute
          // afterward from the actual native insertion caret.
          inserting = true;
          try {
            ok = lineSafe && chunk === "\n"
              ? document.execCommand("insertParagraph", false, null)
              : document.execCommand("insertText", false, chunk);
          }
          finally { inserting = false; }
          const insertionCaret = caret(e);
          nativePadding = null;
          if (ok && chunk.endsWith("\n") && insertionCaret && e.isContentEditable) {
            nativePadding = terminalPadding(e, ...insertionCaret);
          }
          // A structured editor may replace the native text node in its
          // transaction. After settling, valid() checks logical end and the
          // core compares the whole expected draft; identity is not required.
          return ok && !!insertionCaret;
        },
        settle() { return new Promise(resolve => setTimeout(resolve, DELAY_MS)); }
      };
      try {
        const r = await deliver(raw, adapter, {initial:target.initial, lineSafe, progress(p) {
          status(p.verified.toLocaleString() + " / " + p.total.toLocaleString() + " code units (" + p.chunksVerified + "/" + p.chunksTotal + "). Esc cancels.");
        }});
        if (r.ok) status("Verified " + r.total.toLocaleString() + " code units in " + ((performance.now()-started)/1000).toFixed(2) + " s. Inspect and submit manually.", true);
        else status("Stopped: " + r.reason + ". " + r.verified.toLocaleString() + " code units verified; draft may contain a partial insertion. Clipboard unchanged. Inspect before continuing.");
      } catch {
        status("Stopped: unexpected editor error. Inspect draft; clipboard unchanged.");
      } finally {
        operation = null;
      }
    }, 0);
  }, true);
})();
