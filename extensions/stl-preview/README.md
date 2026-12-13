# STL Preview 001 — Firefox prototype

A standalone Firefox WebExtension implementing issue #15. No network services, external libraries or native helper; STL contents are rendered on the device.

## Install for temporary evaluation

1. Open about:debugging#/runtime/this-firefox in Firefox.
2. Choose **Load Temporary Add-on** and select this directory's manifest.json.
3. Open a direct HTTP(S) STL URL (not a GitHub HTML blob page). When an eligible successful top-level response is received, the tab is redirected to the extension viewer.
4. Left-drag to orbit; shift/right/middle-drag to pan; wheel to zoom. Fit and Reset view are available, as is Download original. Keyboard arrows, +/- and Home also work.
5. Click the extension toolbar icon to toggle automatic preview (ON/OFF). For attachment responses, right-click the original HTTP(S) link and select **Open link in STL viewer**.

## Design and initial limitations

- Firefox MV2 blocking webRequest onHeadersReceived inspects only top-level successful GET responses. STL-specific MIME types or an STL pathname with a generic/text MIME qualify. HTML pages, partial responses, other file types and Content-Disposition: attachment are left untouched. Explicit download handling and browser navigation require real Firefox acceptance.
- Broad HTTP(S) host access is necessary for automatic preview across arbitrary sites. This prototype does not read cookies, inject content scripts, or send models to third parties. The viewer uses an opaque, tab-bound session token instead of embedding URLs in viewer links. The model is fetched without credentials or referrer; sites requiring cookies or HTTP authentication may fail and should be downloaded normally. A second GET is required after redirect; signed one-use links may fail. Session grants are in memory only and expire when the tab closes or extension restarts (bounded history).
- Local parser worker supports binary STL (including a header starting with solid) and conventional ASCII STL with one solid, finite coordinates, and complete facets. 64 MiB input and 750,000-triangle caps; a 90-second timeout and cancel control limit impact. Normals are recomputed; dimensions use the source coordinate units because STL does not declare units. WebGL 1 renders the normalized mesh with depth testing and two-sided lighting.
- No support for local file navigation, compressed STL, multi-solid ASCII STL, colors, editing, or Chromium MV3 interception in this first increment. Firefox-only deliberately; Chromium support needs a separate API/permission design.
- Loaded bytes are preserved for original download. If loading fails, the Download original button invokes the browser download API for the original URL. This is not guaranteed to succeed for authenticated or expired URLs.

## Automated and manual qualification

Run from the repository root: node --test extensions/stl-preview/tests/*.test.cjs. CI also syntax-checks the scripts. This tests parsing and interception predicates, not actual browser behaviour.

Manual Firefox acceptance (pending):
- Serve one conventional ASCII STL and one binary STL from a local HTTP server. Click each link and paste each URL into the address bar; repeat with query strings and redirects, and use Ctrl+click/open new tab.
- Test a raw GitHub STL link, generic binary MIME, extensionless model/stl, an HTML GitHub blob page, an attachment header and an explicit browser download. Check context-menu fallback on attachment responses.
- Rotate, pan, zoom, reset and resize; compare displayed bounds to a known fixture. Download and compare SHA-256 with the source file.
- Back/forward, reload, enable/disable, malformed files, slow/oversized files, cancellation, and WebGL unavailable. Confirm no unintended download, repeated redirect, or preview of unrelated resources.
- Confirm no credentials or referrer are forwarded by the second GET, and arbitrary web-accessible viewer URLs cannot grant access to an unrelated tab's source.
