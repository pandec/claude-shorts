#!/usr/bin/env node
/**
 * Compose mode: render reels from storyboards, and capture website screenshots.
 *
 *   node compose.mjs render --work WORK [--only 1,3] [--concurrency N] [--crf 16]
 *       Renders every WORK/compose/short_NN.json (written by
 *       scripts/compose_storyboard.py prepare) to WORK/render/short_NN.mp4,
 *       with a silent AAC track so export.sh, add_music.sh and the platforms
 *       get the audio stream they expect.
 *
 *   node compose.mjs shoot --url URL --out FILE.png [--width 390] [--height 844]
 *       [--scale 3] [--full-page] [--wait 800] [--motion]
 *       [--click SEL] [--fill 'SEL=VALUE'] [--wait-for SEL|MS] ...
 *       Screenshot of a page at phone width (file://, or http(s) for a local
 *       preview server), for the storyboard's screenshot scene. --full-page
 *       captures the whole page height; without it, one viewport, scrolled
 *       to the URL's #anchor if it has one. Reduced motion is requested
 *       unless --motion is given, so intro animations are skipped or
 *       finished. --click, --fill and --wait-for run in the order given
 *       before the capture, e.g. to fill a calculator and show its result.
 *
 * Progress and results are printed as one JSON object per line; exits non-zero
 * on failure. SHORTS_CHROME=/path/to/chrome overrides the browser, as in render.mjs;
 * without it, the first run downloads Chrome Headless Shell once (and says so).
 */
import { bundle } from "@remotion/bundler";
import { ensureBrowser, openBrowser, renderMedia, selectComposition } from "@remotion/renderer";
import { spawn } from "child_process";
import fs from "fs";
import os from "os";
import path from "path";
import { fileURLToPath } from "url";
import { parseArgs } from "util";
import { inRemotionDir, startClipServer } from "./serve.mjs";

const __dirname = path.dirname(fileURLToPath(import.meta.url));
const log = (obj) => console.log(JSON.stringify(obj));
const die = (message, extra = {}) => {
  console.log(JSON.stringify({ error: message, ...extra }));
  process.exit(1);
};

const USAGE = `Usage:
  node compose.mjs render --work WORK [--only 1,3] [--concurrency N] [--crf 16]
  node compose.mjs shoot --url URL --out FILE.png [--width 390] [--height 844] [--scale 3]
                         [--full-page] [--wait 800] [--motion]
                         [--click SEL] [--fill 'SEL=VALUE'] [--wait-for SEL|MS] ...`;

/** Remotion's Chrome Headless Shell, downloaded on first use with a notice first. */
async function ensureChrome() {
  const status = await inRemotionDir(() => ensureBrowser({
    onBrowserDownload: () => {
      log({ action: "browser", status: "downloading",
        note: "First run: downloading Chrome Headless Shell (about 150 MB) once. Set SHORTS_CHROME to use an installed Chrome instead." });
      return { version: null, onProgress: () => {} };
    },
  }));
  if (!("path" in status)) die(`No browser available (${status.type}); set SHORTS_CHROME`);
  return status.path;
}

async function render(argv) {
  const { values: args } = parseArgs({
    args: argv,
    options: {
      work: { type: "string" },
      only: { type: "string" },
      concurrency: { type: "string" },
      crf: { type: "string", default: "16" },
    },
    strict: true,
  });
  if (!args.work) die("Missing --work", { usage: USAGE });
  const composeDir = path.resolve(args.work, "compose");
  const outputDir = path.resolve(args.work, "render");
  const crf = Number(args.crf);
  if (!Number.isFinite(crf) || crf < 0 || crf > 51) die(`Invalid --crf: ${args.crf}`);
  let concurrency = null;
  if (args.concurrency !== undefined) {
    concurrency = Number(args.concurrency);
    if (!Number.isInteger(concurrency) || concurrency < 1) die(`Invalid --concurrency: ${args.concurrency}`);
  }
  const only = args.only ? new Set(args.only.split(",").map((s) => Number(s.trim()))) : null;
  const jobs = (fs.existsSync(composeDir) ? fs.readdirSync(composeDir) : [])
    .map((name) => /^short_(\d+)\.json$/.exec(name))
    .filter((m) => m && (!only || only.has(Number(m[1]))))
    .map((m) => ({ id: Number(m[1]), props: path.join(composeDir, m[0]) }))
    .sort((a, b) => a.id - b.id);
  if (jobs.length === 0) die(`No storyboards prepared in ${composeDir}: run compose_storyboard.py prepare`);
  fs.mkdirSync(outputDir, { recursive: true });

  const { server, baseUrl } = await startClipServer(path.join(composeDir, "assets"));
  log({ action: "bundle", status: "starting" });
  const startBundle = Date.now();
  const serveUrl = await bundle({ entryPoint: path.resolve(__dirname, "src/index.ts") });
  log({ action: "bundle", status: "complete", time_sec: Number(((Date.now() - startBundle) / 1000).toFixed(1)) });
  if (!process.env.SHORTS_CHROME) await ensureChrome();
  const browser = await inRemotionDir(() =>
    openBrowser("chrome", { browserExecutable: process.env.SHORTS_CHROME || undefined }));

  const results = [];
  try {
    for (const job of jobs) {
      const tag = String(job.id).padStart(2, "0");
      const outputPath = path.join(outputDir, `short_${tag}.mp4`);
      fs.rmSync(outputPath, { force: true }); // never leave a stale render behind
      let inputProps;
      try {
        inputProps = { ...JSON.parse(fs.readFileSync(job.props, "utf-8")), assetBase: baseUrl };
      } catch (err) {
        log({ action: "render", segment: job.id, status: "failed", error: `Cannot read ${job.props}: ${err.message}` });
        results.push({ segment: job.id, output: outputPath, status: "failed" });
        continue;
      }
      const duration = inputProps.durationInFrames / inputProps.fps;
      log({ action: "render", segment: job.id, duration_sec: Number(duration.toFixed(1)), scenes: inputProps.scenes?.length, status: "starting" });
      const start = Date.now();
      let lastReported = 0;
      try {
        const composition = await selectComposition({ serveUrl, id: "ComposeVideo", inputProps, puppeteerInstance: browser });
        await renderMedia({
          composition,
          serveUrl,
          codec: "h264",
          crf,
          jpegQuality: 92,
          colorSpace: "bt709",
          audioBitrate: "320k",
          // No audio in the composition: still write a silent AAC track.
          enforceAudioTrack: true,
          outputLocation: outputPath,
          inputProps,
          puppeteerInstance: browser,
          concurrency,
          onProgress: ({ progress }) => {
            const pct = Math.floor(progress * 100);
            if (pct >= lastReported + 25 && pct < 100) {
              lastReported = pct;
              log({ action: "render", segment: job.id, status: "progress", percent: pct });
            }
          },
        });
        const result = {
          action: "render",
          segment: job.id,
          output: outputPath,
          duration_sec: Number(duration.toFixed(1)),
          render_time_sec: Number(((Date.now() - start) / 1000).toFixed(1)),
          file_size_mb: Number((fs.statSync(outputPath).size / 1024 / 1024).toFixed(1)),
          status: "complete",
        };
        results.push(result);
        log(result);
      } catch (err) {
        fs.rmSync(outputPath, { force: true });
        log({ action: "render", segment: job.id, status: "failed", error: err.message });
        results.push({ segment: job.id, output: outputPath, status: "failed" });
      }
    }
  } finally {
    await browser.close({ silent: true });
    server.close();
  }
  const failed = results.filter((r) => r.status !== "complete");
  log({ action: "render_complete", segments_rendered: results.length - failed.length, segments_failed: failed.length, output_dir: outputDir, results });
  if (failed.length) process.exit(2);
}

/** Minimal Chrome DevTools Protocol client over the browser's WebSocket. */
function cdpClient(wsUrl) {
  return new Promise((resolve, reject) => {
    const ws = new WebSocket(wsUrl);
    let nextId = 1;
    const pending = new Map();
    const waiters = [];
    ws.onerror = () => reject(new Error("DevTools connection failed"));
    ws.onmessage = (event) => {
      const msg = JSON.parse(event.data);
      if (msg.id && pending.has(msg.id)) {
        const { ok, fail } = pending.get(msg.id);
        pending.delete(msg.id);
        msg.error ? fail(new Error(`${msg.error.message} (${msg.error.code})`)) : ok(msg.result);
      } else if (msg.method) {
        for (const w of [...waiters]) {
          if (w.method === msg.method && w.sessionId === msg.sessionId) {
            waiters.splice(waiters.indexOf(w), 1);
            w.ok(msg.params);
          }
        }
      }
    };
    ws.onopen = () => resolve({
      send: (method, params = {}, sessionId) => new Promise((ok, fail) => {
        const id = nextId++;
        pending.set(id, { ok, fail });
        ws.send(JSON.stringify({ id, method, params, ...(sessionId ? { sessionId } : {}) }));
      }),
      once: (method, sessionId) => new Promise((ok) => waiters.push({ method, sessionId, ok })),
      close: () => ws.close(),
    });
  });
}

/** Page-side code for one --click / --fill / --wait-for step; resolves to an error text or "". */
function stepScript({ kind, value }) {
  if (kind === "wait-for") {
    return `(async () => {
      for (let i = 0; i < 100; i++) {
        if (document.querySelector(${JSON.stringify(value)})) return "";
        await new Promise(r => setTimeout(r, 100));
      }
      return "nothing matches after 10 s";
    })()`;
  }
  // --fill: the value follows the last "=", so attribute selectors keep theirs.
  const cut = value.lastIndexOf("=");
  const selector = kind === "fill" ? value.slice(0, cut) : value;
  const find = `const el = document.querySelector(${JSON.stringify(selector)}); if (!el) return "nothing matches";`;
  if (kind === "click") return `(() => { ${find} el.scrollIntoView({ block: "center" }); el.click(); return ""; })()`;
  // Set the value through the native setter so frameworks that track it see the change.
  return `(() => { ${find}
    const proto = Object.getPrototypeOf(el);
    const setter = Object.getOwnPropertyDescriptor(proto, "value")?.set;
    if (!setter) return "not a form field";
    el.focus(); setter.call(el, ${JSON.stringify(value.slice(cut + 1))});
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    el.blur(); return "";
  })()`;
}

async function shoot(argv) {
  const { values: args, tokens } = parseArgs({
    args: argv,
    options: {
      url: { type: "string" },
      out: { type: "string" },
      width: { type: "string", default: "390" },
      height: { type: "string", default: "844" },
      scale: { type: "string", default: "3" },
      wait: { type: "string", default: "800" },
      "full-page": { type: "boolean", default: false },
      motion: { type: "boolean", default: false },
      click: { type: "string", multiple: true },
      fill: { type: "string", multiple: true },
      "wait-for": { type: "string", multiple: true },
    },
    strict: true,
    tokens: true,
  });
  // Page steps in command-line order.
  const steps = tokens
    .filter((t) => t.kind === "option" && ["click", "fill", "wait-for"].includes(t.name))
    .map((t) => ({ kind: t.name, value: t.value ?? "" }));
  for (const step of steps) {
    if (!step.value) die(`--${step.kind} needs a value`);
    if (step.kind === "fill" && step.value.lastIndexOf("=") < 1) die(`--fill needs 'SELECTOR=VALUE': ${step.value}`);
    if (step.kind === "wait-for" && /^\d+$/.test(step.value) && Number(step.value) > 30000) die("--wait-for MS must be 0-30000");
  }
  if (!args.url || !args.out) die("Missing --url or --out", { usage: USAGE });
  let url;
  try {
    url = new URL(args.url);
  } catch {
    die(`Not a URL: ${args.url} (local files: file:///absolute/path.html)`);
  }
  if (!["file:", "http:", "https:"].includes(url.protocol)) die(`Unsupported URL scheme: ${url.protocol}`);
  const [width, height, scale, wait] = [args.width, args.height, args.scale, args.wait].map(Number);
  if (![width, height].every((n) => Number.isInteger(n) && n >= 200 && n <= 4000)) die("--width/--height must be 200-4000 CSS px");
  if (!(scale >= 1 && scale <= 4)) die("--scale must be 1-4");
  if (!(wait >= 0 && wait <= 30000)) die("--wait must be 0-30000 ms");
  if (typeof WebSocket === "undefined") die("shoot needs Node.js 22 or newer (built-in WebSocket)");

  const executable = process.env.SHORTS_CHROME || (await ensureChrome());
  const profile = fs.mkdtempSync(path.join(os.tmpdir(), "compose-shoot-"));
  // Linux: unprivileged Chrome cannot start its sandbox where the kernel or AppArmor restricts user
  // namespaces (Ubuntu 23.10 and later, CI runners), so run without it, as Remotion's own renderer does.
  const noSandbox = process.platform === "linux" ? ["--no-sandbox", "--disable-setuid-sandbox"] : [];
  const chrome = spawn(executable, [
    "--headless", ...noSandbox, "--remote-debugging-port=0", `--user-data-dir=${profile}`, "--no-first-run",
    "--no-default-browser-check", "--hide-scrollbars", "--allow-file-access-from-files", "about:blank",
  ], { stdio: ["ignore", "ignore", "pipe"] });
  const exited = new Promise((resolve) => chrome.once("exit", resolve));
  const cleanup = async () => {
    chrome.kill();
    await Promise.race([exited, new Promise((r) => setTimeout(r, 5000))]);
    fs.rmSync(profile, { recursive: true, force: true, maxRetries: 3 });
  };
  try {
    const wsUrl = await new Promise((resolve, reject) => {
      let buffer = "";
      const timer = setTimeout(() => reject(new Error("Browser did not start")), 20000);
      chrome.stderr.on("data", (chunk) => {
        buffer += chunk;
        const m = /DevTools listening on (ws:\/\/\S+)/.exec(buffer);
        if (m) {
          clearTimeout(timer);
          resolve(m[1]);
        }
      });
      chrome.on("exit", (code, signal) => reject(new Error(
        `Browser exited (${code ?? signal}): ${buffer.trim().split("\n").slice(-3).join(" | ").slice(0, 400) || "no output"}`)));
    });
    const cdp = await cdpClient(wsUrl);
    const { targetId } = await cdp.send("Target.createTarget", { url: "about:blank" });
    const { sessionId } = await cdp.send("Target.attachToTarget", { targetId, flatten: true });
    const send = (method, params) => cdp.send(method, params, sessionId);
    await send("Page.enable");
    await send("Emulation.setDeviceMetricsOverride", { width, height, deviceScaleFactor: scale, mobile: width < 800 });
    if (!args.motion) {
      await send("Emulation.setEmulatedMedia", { features: [{ name: "prefers-reduced-motion", value: "reduce" }] });
    }
    const loaded = cdp.once("Page.loadEventFired", sessionId);
    const nav = await send("Page.navigate", { url: url.href });
    if (nav.errorText) throw new Error(`Cannot open ${url.href}: ${nav.errorText}`);
    await loaded;
    // Scroll through once so lazy images and scroll-triggered reveals load, then back to the top.
    await send("Runtime.evaluate", {
      awaitPromise: true,
      expression: `(async () => {
        await document.fonts.ready;
        const step = innerHeight * 0.8;
        for (let y = 0; y < document.documentElement.scrollHeight; y += step) {
          scrollTo(0, y); await new Promise(r => setTimeout(r, 120));
        }
        scrollTo(0, 0);
        await Promise.all([...document.images].map(i => i.complete ? 0 : new Promise(r => { i.onload = i.onerror = r; })));
      })()`,
    });
    for (const step of steps) {
      if (step.kind === "wait-for" && /^\d+$/.test(step.value)) {
        await new Promise((r) => setTimeout(r, Number(step.value)));
        continue;
      }
      const { result } = await send("Runtime.evaluate", { expression: stepScript(step), awaitPromise: true, returnByValue: true });
      if (result.value) throw new Error(`--${step.kind} ${step.value}: ${result.value}`);
      await new Promise((r) => setTimeout(r, 150)); // let the page react
    }
    // A #anchor: scroll its element to the top of the viewport (the browser's
    // own jump was undone by the scroll-through above).
    let anchorTop = null;
    if (url.hash.length > 1) {
      const { result } = await send("Runtime.evaluate", {
        returnByValue: true,
        expression: `(() => {
          const id = decodeURIComponent(${JSON.stringify(url.hash.slice(1))});
          const el = document.getElementById(id) || document.getElementsByName(id)[0];
          if (!el) return null;
          el.scrollIntoView({ block: "start" });
          return Math.round(el.getBoundingClientRect().top + scrollY);
        })()`,
      });
      anchorTop = result.value ?? null;
      if (anchorTop === null) log({ action: "shoot", warning: `No element with id or name ${url.hash}; capturing from the top` });
    }
    await new Promise((r) => setTimeout(r, wait));
    const { cssContentSize } = await send("Page.getLayoutMetrics");
    const fullHeight = Math.min(Math.ceil(cssContentSize.height), 16000);
    const shot = await send("Page.captureScreenshot", {
      format: "png",
      captureBeyondViewport: args["full-page"],
      ...(args["full-page"] ? { clip: { x: 0, y: 0, width, height: fullHeight, scale: 1 } } : {}),
    });
    fs.mkdirSync(path.dirname(path.resolve(args.out)), { recursive: true });
    fs.writeFileSync(args.out, Buffer.from(shot.data, "base64"));
    cdp.close();
    log({
      action: "shoot", url: url.href, output: path.resolve(args.out),
      css_width: width, css_height: args["full-page"] ? fullHeight : height, scale,
      pixels: `${width * scale}x${(args["full-page"] ? fullHeight : height) * scale}`,
      ...(anchorTop !== null ? { anchor_top_css: anchorTop } : {}),
      ...(steps.length ? { steps: steps.length } : {}),
    });
  } finally {
    await cleanup();
  }
}

const [command, ...rest] = process.argv.slice(2);
if (!command || command === "--help" || command === "-h") {
  console.log(USAGE);
} else if (command === "render") {
  render(rest).catch((err) => die(err.message, { stack: err.stack }));
} else if (command === "shoot") {
  shoot(rest).catch((err) => die(err.message));
} else {
  die(`Unknown command: ${command}`, { usage: USAGE });
}
