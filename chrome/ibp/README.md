# IBP-001 — experimental first candidate

Issue: #13. **Draft/HOLD: not yet qualified against the live ChatGPT composer.**

## Installation and use

Firefox: download this branch, open about:debugging#/runtime/this-firefox, choose Load Temporary Add-on, and select firefox/ibp/manifest.json. Refresh ChatGPT. Chromium: open chrome://extensions, enable developer mode, and Load unpacked from chrome/ibp.

1. Open a disposable chat with a composer (empty or with an existing draft; caret at the end) and focus it.
2. Copy a synthetic long plain-text prompt normally. Press **Ctrl+Alt+V** to arm IBP, then Ctrl+V within 15 seconds. If the browser reserves the shortcut, the arm message will not appear: do not proceed expecting IBP.
3. Wait for the verification result. Escape cancels; any further key, pointer press, focus loss or tab hide cancels. Do not type during insertion. Review the final draft before manually sending. Never use a real task as the initial qualification input.
4. Normal pastes remain normal unless explicitly armed. Payloads at or below 9,999 UTF-16 code units and file pastes follow the existing browser path.

This is a browser-only experimental adapter, not an OS-mediated paste utility. It reads the plain-text data of a trusted user paste event, cancels that event, and inserts chunks using the browser's deprecated but undo-aware editing command insertText. It does not write the clipboard, request clipboard access permissions, send network requests, store text, use private editor APIs or submit messages. Clipboard history and cloud sync therefore see only the user's original copy, not individual IBP chunks.

## Contract and limitations

- 9,999 UTF-16 code-unit bound, with surrogate-pair and CRLF-pair boundary protection. CRLF and bare CR are normalized to LF, with no other permitted transformation. Local safety ceiling: 250,000 UTF-16 code units; not a claim about the service's supported limit.
- Supports an empty focused composer or appending at its end, identified by #prompt-textarea, with simple paragraph/div/span/br/text structures or a textarea. No arbitrary middle insertion or selection replacement yet. The pre-existing text is frozen at arm time and included in every full-draft verification; the 250,000 ceiling includes existing text.
- Full editor projection is compared after every 100 ms settling interval; mismatch, unsupported markup, caret replacement or focus change stops without retry. This measures rendered editor text, not the server's serialized message or internal application state.
- On failure the draft may have partial text; no automatic rollback because undo grouping and page editor state are not qualified. Inspect/clear or undo manually. The clipboard remains unchanged. No automatic submission.
- A successful browser-only result is **not** evidence that multiple actual OS paste events succeed, or that backend context limits have changed. If browser insertion is unsupported, preserve the limitation and evaluate the native option independently.
- Shortcut is intentionally a two-step arm + ordinary paste, rather than overriding Ctrl+Shift+V. Configurability, wider editor support, robust composition handling, automatic attachment detection and independent real-browser serialization checks remain follow-up work.

## Tests and qualification

Run `node --test tests/ibp.test.cjs` from the repository root. CI also checks syntax. Tests cover segmentation boundaries, newline normalization, Unicode preservation, fake-editor delivery success/failure/cancellation, partial verification, invalid inputs and browser package parity. Mock tests do not establish browser compatibility.

Owner boundary observations: 9,999 inline, 10,000 attached, 24,999 reversible, 25,000 not reversible. Reproduce with synthetic ASCII text on current Firefox first, then test 2, 3 and 6 ordinary consecutive bounded pastes before using this experimental feature. Compare complete drafts independently with a text editor; test 25k, 60k, 100k and optionally 250k with ASCII, Markdown, emoji and whitespace. Test attachment absence, undo, focus and cancellation, history and ordinary paste regression. Record platform/browser versions, lengths, times and pass/fail; do not submit synthetic stress-test prompts. Stop if a supported application limit is reached.

Current disposition: 0.2.0 offline Chromium fixture passed, Firefox failed 5/7 insertion cases at the initial structured paragraph, with 2/7 passing. See run 47613803115. Windows Firefox, Windows Clipboard History, live ChatGPT and installed-extension qualification are NOT RUN. Native fallback not implemented. No mainline merge requested.

## 0.2.0 fixture qualification

The real-browser fixture suite runs against Chromium and Firefox on Linux/Xvfb with the OS clipboard and trusted Ctrl+V. It loads the exact browser scripts as page-init scripts, not as installed extensions, and simulates an attachment threshold locally. It checks original clipboard preservation, normal unarmed paste, append, Unicode, multiline structure, 25k/60k/100k delivery and Enter cancellation. These are offline fixture witnesses, not current ChatGPT, extension-isolation, or Windows clipboard-history witnesses. An observed mismatch is a failing gate, not an acceptable normalization. Browser fixture failures must be resolved before any readiness claim. Run `pip install playwright==1.57.0`, `playwright install chromium firefox`, install `xclip` and `xvfb`, then `xvfb-run -a python tests/ibp_browser.py chromium` (or firefox).

## 0.2.1 corrective candidate

Canonicalize a verified logical end caret into the final simple paragraph before native insertion, without changing DOM text or treating extra line breaks as acceptable. This addresses the hypothesis that Gecko inserts outside a placeholder paragraph when the selection is represented at the editor root boundary. Existing rejection of middle caret positions remains. Add composition cancellation and synthetic-only failure diagnostics (DOM shape, projection length, and small synthetic excerpts). Expanded offline tests include root versus interior caret, structured append, trailing empty paragraph, exact local ceiling, and chunk/newline boundary. Firefox correction is pending exact-head fixture results; no assertion of live service compatibility.

## 0.2.2 terminal-newline candidate

0.2.1 corrected the Firefox root-caret failure. Firefox 144.0.2 passed 10/12 expanded delivery cases (including 250,000 UTF-16 code units); the multiline and exact chunk-boundary LF cases still failed because Gecko created a final additional unmarked BR at the native insertion caret. See run 47619717394. 0.2.2 tracks only the identity of the observed terminal padding candidate after an actual insertText call ending with LF, at the exact end caret, with a preceding BR. Arbitrary BRs are not dropped, and external input invalidates the tracked identity. This is an experimental browser representation rule, not a claim about ProseMirror's serialized model. Added separate OS clipboard round-trip checks for terminal-newline fixtures and double/triple terminal LF cases. A failure of the independent witness is a failing gate, not permission to discard whitespace. No runtime clipboard writes; copying the synthetic draft is performed only by the test harness after checking preservation of the original clipboard.

## Independent model qualification (test-only continuation)

The v0.2.2 reference run 47619934650 passed Firefox 14/14, including native clipboard round-trips. Chromium passed DOM projection but failed four independent native plain-text copy witnesses, which are kept failing until adjudicated. The generic fixture now separately constructs known-correct paragraph markup from the expected text and records whether its native clipboard serialization matches the observed discrepancy. That control is attribution evidence, not a waiver of raw-copy fidelity.

A separate CI job drives the exact extension scripts against a real ProseMirror EditorView with an independent minimal schema, transaction dispatcher, document-model text serialization and JSON reconstruction. This is not a clone of ChatGPT's private schema and uses no application internals or live account. Verify exact model text and reconstructed model, no attachment-path events, no submit events, preservation of the original clipboard, and cancellation. Includes ASCII through 250,000 units, ~620-line Markdown, Unicode, CRLF, existing paragraphs, trailing LF and chunk boundaries. Direct test dependency versions pinned; transitive dependency lock not yet checked in. Test dependencies are not shipped in extension packages. Run npm --prefix tests/pm-fixture install --ignore-scripts --no-audit --no-fund; npm --prefix tests/pm-fixture run build; then xvfb-run -a python tests/ibp_pm.py firefox (or chromium). These tests load scripts in page-init context, not actual installed extensions; Windows and live composer acceptance still pending.

## 0.2.3 structured-editor correction

The independent model campaign at 0cc9eea exposed a real Firefox regression not visible in the generic contenteditable fixture: the first 9,999-unit chunk reaches ProseMirror's model, but the view reconciles the DOM selection and IBP stops because its original caret node identity is no longer valid. 0.2.3 retains exact root/focus/navigation checks, collapsed logical end validation, external trusted input cancellation, and whole-draft equality before and after each chunk; it no longer requires the identical native caret node to survive a view transaction. The initial arm/paste snapshot is still strict. The generic Chromium native copy controls reproduced the extra newline behavior byte-for-byte on independently generated correct paragraph documents; native raw copy failures remain separately reported. Actual application state is not accessible to the extension and the reference schema is not ChatGPT's. Do not claim live service qualification from fixture success.

## 0.2.4 Gecko line-break candidate

0.2.3 exact-head run 47620849830: Chromium ProseMirror 11/11; Firefox ProseMirror 7/11. Firefox ASCII, 620-line Markdown, Unicode and existing-draft tests passed. Four cases involving line boundaries/trailing newlines or CRLF still fail (one real model length mismatch, three projector/editor errors, including two with exact final model text). The new Gecko + ProseMirror candidate isolates chunk-terminal LF runs and uses native insertLineBreak rather than native insertText for those single LF operations. It emits no keyboard Enter event and does not invoke any application command. Every operation remains separately verified; a plan requiring >256 isolated LF operations is rejected before writing rather than silently truncating or hanging. Ordinary editors and Chromium retain the previous path. Added synthetic-only DOM shape diagnostics to the model tests. No readiness claim until exact-source tests finish; raw Chromium clipboard serializer discrepancy remains separately recorded.

## 0.2.5 Gecko structured paragraph candidate

0.2.4 exact-head run 47621188677 showed that isolated native insertLineBreak edits were discarded by the ProseMirror model; this trial regressed the previously passing 620-line Markdown case. The new DOM diagnostics independently identified 588 IMG.ProseMirror-separator elements in the CRLF case, whose model already held the correct initial 9,999 code units. 0.2.5 recognizes only exact empty separator decorations (known class, empty alt, no src/srcset, no children, followed by BR, within a ProseMirror root). It also changes the isolated LF operation to native insertParagraph, without emitting a keyboard Enter event. The actual editor's handling of this command, including no submission, remains a live qualification gate. Preserve exact model and DOM equality; no silent normalization of line counts. Other browser paths are unchanged.
