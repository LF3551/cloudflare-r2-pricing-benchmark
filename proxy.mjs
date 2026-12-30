// Counting proxy: forwards every request unchanged and counts it by S3 operation.
//   GET  /__counts  -> JSON with the counts since the last reset
//   POST /__reset   -> start again
import http from 'node:http';
import { classOf, operation } from './classify.mjs';

const LISTEN = Number(process.env.PROXY_PORT ?? 19001);
const TARGET = Number(process.env.STORE_PORT ?? 19000);
const agent = new http.Agent({ keepAlive: true, maxSockets: 256 });
let rows = [];

const summary = () => {
    const ops = {};
    const classes = { A: 0, B: 0, free: 0, 'not listed': 0 };
    const status = {};
    for (const r of rows) {
        ops[r.op] = (ops[r.op] ?? 0) + 1;
        classes[classOf(r.op)] += 1;
        status[r.status] = (status[r.status] ?? 0) + 1;
    }
    return { total: rows.length, classes, ops, status, ranges: rows.filter((r) => r.range).map((r) => r.range) };
};

http.createServer((req, res) => {
    if (req.url === '/__counts') {
        res.setHeader('content-type', 'application/json');
        return res.end(JSON.stringify(summary()));
    }
    if (req.url === '/__reset') {
        rows = [];
        return res.end('ok');
    }
    const row = { op: operation(req.method, req.url, req.headers), status: 0, range: req.headers.range };
    rows.push(row);
    // The Host header stays as the client signed it, so the signature is still valid.
    const up = http.request(
        { host: '127.0.0.1', port: TARGET, method: req.method, path: req.url, headers: req.headers, agent },
        (r) => {
            row.status = r.statusCode;
            res.writeHead(r.statusCode, r.rawHeaders);
            r.pipe(res);
        },
    );
    up.on('information', () => res.writeContinue());
    up.on('error', () => {
        row.status = 'error';
        res.destroy();
    });
    res.on('close', () => up.destroy());
    req.pipe(up);
}).listen(LISTEN, '127.0.0.1', () => console.log(`counting proxy on 127.0.0.1:${LISTEN}`));
