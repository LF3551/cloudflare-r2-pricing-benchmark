// Count the GET requests a browser makes for one video: open, play, then five seeks.
// usage: node video.mjs FILE.webm FILE.mp4   (needs playwright-core and its browsers)
import { readFile } from 'node:fs/promises';
import http from 'node:http';
import { basename } from 'node:path';
import { chromium, webkit } from 'playwright-core';

const PROXY = 'http://127.0.0.1:19002';
const STORE = 'http://127.0.0.1:19000';
const page$ = (src) =>
    `<!doctype html><video id=v src="${src}" muted controls preload="metadata" width=640></video>`;

const web = http.createServer((q, s) => {
    s.setHeader('content-type', 'text/html');
    s.end(page$(new URL(q.url, 'http://x').searchParams.get('src')));
}).listen(19003, '127.0.0.1');

const counts = async () => (await fetch(`${PROXY}/__counts`)).json();
const reset = () => fetch(`${PROXY}/__reset`, { method: 'POST' });
const wait = (ms) => new Promise((r) => setTimeout(r, ms));

for (const [name, engine, file] of [
    ['chromium', chromium, process.argv[2]],
    ['webkit', webkit, process.argv[3]],
].filter(([n]) => !process.env.ONLY || process.env.ONLY === n)) {
    for (let run = 1; run <= 3; run++) {
        const b = await engine.launch({ executablePath: process.env[`${name.toUpperCase()}_PATH`] });
        const p = await b.newPage();
        await reset();
        await p.goto(`http://127.0.0.1:19003/?src=${encodeURIComponent(`${PROXY}/public/${basename(file)}`)}`);
        await p.waitForFunction(() => document.getElementById('v').readyState >= 1, null, { timeout: 20000 });
        await wait(1000);
        const open = await counts();
        await p.evaluate(() => document.getElementById('v').play());
        await wait(3000);
        const play = await counts();
        for (const share of [0.5, 0.2, 0.8, 0.35, 0.95]) {
            await p.evaluate(async (x) => {
                const v = document.getElementById('v');
                await new Promise((r) => {
                    v.addEventListener('seeked', r, { once: true });
                    v.currentTime = v.duration * x;
                });
            }, share);
            await wait(1500);
        }
        const seek = await counts();
        console.log(name, b.version(), `run ${run}: metadata ${open.total}, after play ${play.total}, after five seeks ${seek.total}`, JSON.stringify(seek.ops), JSON.stringify(seek.status), seek.ranges.join(' '));
        await b.close();
    }
}
web.close();
