/** Loopback file server shared by render.mjs and compose.mjs. */
import fs from "fs";
import http from "http";
import path from "path";
import { fileURLToPath } from "url";

/**
 * Run `fn` with this directory as the working directory. Remotion finds (and
 * downloads) Chrome Headless Shell relative to the working directory, so
 * without this a run from another folder downloads a second copy there.
 */
export async function inRemotionDir(fn) {
  const previous = process.cwd();
  process.chdir(path.dirname(fileURLToPath(import.meta.url)));
  try {
    return await fn();
  } finally {
    process.chdir(previous);
  }
}

const MIME = {
  ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime", ".webm": "video/webm",
  ".mkv": "video/x-matroska", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png",
  ".webp": "image/webp", ".svg": "image/svg+xml", ".ttf": "font/ttf", ".otf": "font/otf",
  ".woff": "font/woff", ".woff2": "font/woff2",
};

/**
 * Serve clip files over HTTP (with Range support) for the Remotion renderer,
 * on the loopback interface only. `extraFiles` maps a URL name to an absolute
 * path (b-roll that lives elsewhere); nothing outside the clips directory and
 * that map is reachable. Responses allow any origin: the bundle is served from
 * another port, and fonts loaded with FontFace are fetched in CORS mode.
 */
export function startClipServer(clipsDir, extraFiles = new Map()) {
  const root = path.resolve(clipsDir);
  const server = http.createServer((req, res) => {
    const name = path.basename(decodeURIComponent((req.url || "/").split("?")[0]));
    const filePath = extraFiles.get(name) || path.join(root, name);
    if (!name || !fs.existsSync(filePath) || !fs.statSync(filePath).isFile()) {
      res.writeHead(404);
      res.end("Not found");
      return;
    }
    const { size } = fs.statSync(filePath);
    const type = MIME[path.extname(filePath).toLowerCase()] || "application/octet-stream";
    const headers = { "Content-Type": type, "Accept-Ranges": "bytes", "Access-Control-Allow-Origin": "*" };
    const range = /^bytes=(\d*)-(\d*)$/.exec(req.headers.range || "");
    if (range && (range[1] || range[2])) {
      const start = range[1] ? parseInt(range[1], 10) : Math.max(0, size - parseInt(range[2], 10));
      const end = range[1] && range[2] ? Math.min(parseInt(range[2], 10), size - 1) : size - 1;
      if (start > end || start >= size) {
        res.writeHead(416, { "Content-Range": `bytes */${size}` });
        res.end();
        return;
      }
      res.writeHead(206, {
        ...headers,
        "Content-Range": `bytes ${start}-${end}/${size}`,
        "Content-Length": end - start + 1,
      });
      fs.createReadStream(filePath, { start, end }).pipe(res);
      return;
    }
    res.writeHead(200, { ...headers, "Content-Length": size });
    fs.createReadStream(filePath).pipe(res);
  });
  return new Promise((resolve) => {
    server.listen(0, "127.0.0.1", () =>
      resolve({ server, baseUrl: `http://127.0.0.1:${server.address().port}` })
    );
  });
}
