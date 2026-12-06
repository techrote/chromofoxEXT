"use strict";
// Shared, dependency-free IBP implementation.
const IBPCore = (function createCore() {
  "use strict";
  const BOUND = 9999;
  const MAX_DRAFT = 250000;
  const normalize = s => s.replace(/\r\n?/g, "\n");
  const high = x => x >= 0xd800 && x <= 0xdbff;
  const low = x => x >= 0xdc00 && x <= 0xdfff;
  function segment(text, bound = BOUND) {
    if (typeof text !== "string" || !Number.isInteger(bound) || bound < 2 || bound > BOUND)
      throw new TypeError("Invalid text or chunk bound");
    const chunks = [];
    for (let start = 0; start < text.length;) {
      let end = Math.min(start + bound, text.length);
      if (end < text.length &&
          ((high(text.charCodeAt(end - 1)) && low(text.charCodeAt(end))) ||
           (text[end - 1] === "\r" && text[end] === "\n"))) end--;
      chunks.push(text.slice(start, end));
      start = end;
    }
    return chunks;
  }
  // Gecko structured editors can discard a terminal native BR when
  // insertText ends in LF. Isolate the terminal run of each bounded
  // insertion so the adapter can use a native line-break command instead.
  // Cap individual line operations before any writes, never truncate.
  function lineSafeSegment(text, bound = BOUND) {
    const chunks = [];
    let breaks = 0;
    for (const chunk of segment(text, bound)) {
      const tail = /\n+$/.exec(chunk);
      if (!tail) { chunks.push(chunk); continue; }
      if (tail.index) chunks.push(chunk.slice(0, tail.index));
      breaks += tail[0].length;
      if (breaks > 256) throw new RangeError("too-many-isolated-line-breaks");
      for (let i = 0; i < tail[0].length; i++) chunks.push("\n");
    }
    return chunks;
  }
  // Only the explicit browser newline normalization contract is permitted.
  // Verification compares the complete editor projection before and after every chunk.
  async function deliver(raw, adapter, {bound = BOUND, initial = "", lineSafe = false, progress = () => {}} = {}) {
    const text = normalize(raw);
    if (typeof initial !== "string" || !text || initial.length + text.length > MAX_DRAFT || text.includes("\0"))
      return {ok: false, verified: 0, total: text.length, reason: "unsupported-length-or-NUL"};
    let chunks;
    try { chunks = lineSafe ? lineSafeSegment(text, bound) : segment(text, bound); }
    catch { return {ok:false, verified:0, total:text.length, reason:"unsupported-insertion-plan"}; }
    let expected = initial, count = 0;
    const result = (ok, reason) => ({ok, reason, verified: expected.length - initial.length, total: text.length, chunksVerified: count, chunksTotal: chunks.length});
    try {
      if (!adapter.valid() || adapter.read() !== initial) return result(false, "initial-draft-changed");
      for (const chunk of chunks) {
        if (!adapter.valid() || adapter.read() !== expected) return result(false, "editor-changed");
        if (!adapter.insert(chunk)) return result(false, "insertion-not-confirmed");
        await adapter.settle();
        if (!adapter.valid()) return result(false, "cancelled-or-focus-lost");
        const next = expected + chunk;
        if (adapter.read() !== next) return result(false, "text-mismatch");
        expected = next;
        count++;
        progress({verified: expected.length - initial.length, total: text.length, chunksVerified: count, chunksTotal: chunks.length});
      }
      return result(true, "complete");
    } catch {
      return result(false, "editor-error");
    }
  }
  // Project only simple plain-text editable trees. Fail closed on unfamiliar markup.
  // Browser-generated empty paragraphs represent one empty line; paragraphs join with LF.
  function terminalPadding(root, node, offset) {
    if (node?.nodeType !== 1 || !root.contains(node) ||
        !Number.isInteger(offset) || offset !== node.childNodes.length - 1) return null;
    const candidate = node.childNodes[offset];
    if (candidate?.tagName !== "BR" || candidate.previousSibling?.tagName !== "BR" ||
        candidate.classList.contains("ProseMirror-trailingBreak")) return null;
    for (let current = node; current !== root; current = current.parentNode) {
      if (!current.parentNode || current.nextSibling) return null;
    }
    return candidate;
  }
  // ProseMirror inserts non-content IMG separators between inline leaves
  // and line breaks. Match only the exact empty decoration, never arbitrary
  // images or authored inline content.
  function editorSeparator(root, node) {
    return !!root.classList?.contains("ProseMirror") &&
      node?.nodeType === 1 && node.tagName === "IMG" &&
      node.className === "ProseMirror-separator" &&
      node.getAttribute("alt") === "" &&
      !node.hasAttribute("src") && !node.hasAttribute("srcset") &&
      node.childNodes.length === 0 && node.nextSibling?.tagName === "BR";
  }
  function project(root, padding = null) {
    function inline(node) {
      if (node.nodeType === 3) return node.nodeValue;
      if (node.nodeType !== 1) throw Error("Unexpected node");
      if (node.tagName === "BR") return "\n";
      if (editorSeparator(root, node)) return "";
      if (node.tagName === "SPAN" && node.getAttribute("contenteditable") !== "false")
        return [...node.childNodes].map(inline).join("");
      throw Error("Unsupported inline element");
    }
    function line(node) {
      const children = [...node.childNodes];
      if (children.length === 1 && children[0].tagName === "BR") return "";
      if (children.at(-1)?.tagName === "BR" &&
          (children.at(-1) === padding || children.at(-1).classList.contains("ProseMirror-trailingBreak"))) children.pop();
      return children.map(inline).join("");
    }
    if (root.tagName === "TEXTAREA") return normalize(root.value);
    const children = [...root.childNodes];
    const isBlock = n => n.nodeType === 1 && ["P", "DIV"].includes(n.tagName);
    // Engines may use a leading run of inline nodes followed by DIV/P blocks.
    // Represent each consecutive inline run and each simple block as one line group.
    if (children.some(isBlock)) {
      const groups = [];
      let run = [];
      const flush = () => { if (run.length) { groups.push(run.map(inline).join("")); run = []; } };
      for (const child of children) {
        if (isBlock(child)) { flush(); groups.push(line(child)); }
        else run.push(child);
      }
      flush();
      return normalize(groups.join("\n"));
    }
    return normalize(line(root));
  }
  return Object.freeze({BOUND, MAX_DRAFT, normalize, segment, lineSafeSegment, deliver, project, terminalPadding, editorSeparator});
})();
if (typeof module !== "undefined" && module.exports) module.exports = IBPCore;
