# cloudflare-r2-pricing-benchmark

Code for the article [Cloudflare R2 Pricing: What You Pay, What Is Free and Where S3 Costs Less](https://www.alekseialeinikov.com/en/blog/topics/cloud/cloudflare-r2-vs-s3-egress-costs-2026).

It answers two questions:

1. How many Class A and Class B operations do aws cli, rclone, boto3 and s5cmd make for common tasks?
2. What does a workload cost on R2, on S3 and on S3 behind CloudFront?

No cloud account is needed. A local S3-compatible server stands in for R2, and a small proxy counts the requests.

## Count the operations

Needs Docker, Node.js 22+, Python 3.10+, aws cli, rclone, s5cmd and curl.

```bash
docker compose up -d
node proxy.mjs &
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
.venv/bin/python make_data.py ./data
.venv/bin/python run.py ./data counts.json 3
docker compose down -v
```

`run.py` deletes every bucket on the local server before each run. The endpoint is fixed to `127.0.0.1:19001`.

`classify.mjs` holds the mapping from S3 requests to R2's Class A, Class B and free lists, taken from the
[R2 pricing page](https://developers.cloudflare.com/r2/pricing/). `DeleteObjects` (bulk delete) is not named there and is reported as "not listed".

## Count the requests of a video player

```bash
npm install && npx playwright-core install chromium webkit
PROXY_PORT=19002 node proxy.mjs &
node video.mjs video.webm video.mp4
```

Upload both files to a bucket named `public` with anonymous read access first.

## Calculate the bills

```bash
python3 bills.py
```

All rates are in `prices.json`, with their sources and the date they were read. Change them there.

## Limits

- Counts depend on tool version, part size and folder layout.
- The local server is a stand-in. Retries caused by a real network or by R2's rate limits do not appear.
- Bills use list prices, without taxes, support plans or negotiated discounts.

## License

MIT
