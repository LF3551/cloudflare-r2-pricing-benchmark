"""Monthly bills for R2, S3 and S3 behind CloudFront, from prices.json.

usage: python bills.py
R2 counts decimal gigabytes and rounds every meter up. AWS counts binary gigabytes.
"""
import json
import math
import pathlib

P = json.loads((pathlib.Path(__file__).parent / "prices.json").read_text())
GIB = 1e9 / 2**30


def tiered(amount, tiers):
    cost = 0
    for size, price in tiers:
        step = amount if size is None else min(amount, size)
        cost += step * price
        amount -= step
        if amount <= 0:
            break
    return cost


def r2(gb, writes, reads, retrieved_gb=0, cls="standard", storage_price=None):
    p, f = P["r2"][cls], P["r2"]["free"]
    free = cls == "standard"
    gbm = max(math.ceil(gb) - (f["storage_gb"] if free else 0), 0)
    a = max(math.ceil(writes / 1e6) - (f["class_a"] / 1e6 if free else 0), 0)
    b = max(math.ceil(reads / 1e6) - (f["class_b"] / 1e6 if free else 0), 0)
    lines = {
        "storage": gbm * (storage_price or p["storage_gb"]),
        "class A": a * p["class_a_million"],
        "class B": b * p["class_b_million"],
        "retrieval": math.ceil(retrieved_gb) * p["retrieval_gb"],
    }
    return lines


def s3(gb, writes, reads, egress_gb=0, cls="standard", retrieved_gb=0, credit_gb=0):
    p = P["s3"][cls]
    out = max(egress_gb * GIB - P["aws_egress"]["free_gib"], 0)
    return {
        "storage": max(gb - credit_gb, 0) * GIB * p["storage_gib"],
        "PUT/LIST": writes * p["put"],
        "GET": reads * p.get("get", 0),
        "retrieval": retrieved_gb * GIB * p.get("retrieval_gib", p.get("bulk_retrieval_gib", 0)),
        "egress": tiered(out, P["aws_egress"]["tiers"]),
    }


def cloudfront(gb, writes, origin_reads, viewers, egress_gb):
    c = P["cloudfront"]["payg"]
    lines = s3(gb, writes, origin_reads)
    lines["CloudFront transfer"] = tiered(max(egress_gb * GIB - c["free_gib"], 0), c["tiers"])
    lines["CloudFront requests"] = max(viewers - c["free_requests"], 0) * c["https_request"]
    return lines


def plan(name, gb, writes, origin_reads, viewers, egress_gb):
    c = P["cloudfront"]["plans"][name]
    fits = viewers <= c["requests"] and egress_gb <= c["gb"]
    return {**s3(gb, writes, origin_reads, credit_gb=c["s3_credit_gb"]), f"{name} plan": c["usd"]}, fits


def show(title, lines):
    parts = ", ".join(f"{k} {v + 1e-9:,.2f}" for k, v in lines.items() if v)
    print(f"  {title:44}{sum(lines.values()) + 1e-9:>12,.2f}   {parts}")


def web(title, gb, writes, viewers, egress_gb, hit):
    print(f"\n{title}: {gb:,} GB stored, {writes:,} writes, {viewers:,} requests, {egress_gb:,} GB out")
    miss = round(viewers * (1 - hit))
    show("R2, every request reaches the bucket", r2(gb, writes, viewers))
    show(f"R2 behind a custom domain, {hit:.0%} cached", r2(gb, writes, miss))
    show("R2 at the old 0.015 storage rate, uncached", r2(gb, writes, viewers, storage_price=0.015))
    show("S3 straight to the internet", s3(gb, writes, viewers, egress_gb))
    show(f"S3 + CloudFront pay-as-you-go, {hit:.0%} cached", cloudfront(gb, writes, miss, viewers, egress_gb))
    for name in P["cloudfront"]["plans"]:
        lines, fits = plan(name, gb, writes, miss, viewers, egress_gb)
        if fits:
            show(f"S3 + CloudFront {name} plan, {hit:.0%} cached", lines)
            break


web("Small site", 5, 20_000, 900_000, 60, 0.9)
web("Image hosting", 500, 1_000_000, 100_000_000, 5_000, 0.9)
web("Downloads and video", 2_000, 10_000, 200_000, 50_000, 0.9)

def deep_archive(gb, files, parts, restored_gb=0):
    """Uploads: parts are billed at the S3 Standard rate, the completing request at the archive rate."""
    p = P["s3"]["deep_archive"]
    lines = s3(gb, 0, 0, restored_gb, "deep_archive", restored_gb)
    lines["PUT/LIST"] = files * (parts + 1) * p["part"] + files * p["put"]
    return lines


print("\nBackups: 10,000 GB kept, 1,000 GB new a month in 1 GiB files (rclone defaults, 207 operations each)")
files = math.ceil(1000 / 1.073741824)
w = files * 207
show("R2 Standard", r2(10_000, w, 0))
show("R2 Infrequent Access", r2(10_000, w, 0, cls="infrequent"))
show("R2 IA, month with one full restore", r2(10_000, w, 9_314 * 17, 10_000, cls="infrequent"))
show("S3 Standard-IA", s3(10_000, w, 0, cls="standard_ia"))
show("S3 Standard-IA, with one full restore", s3(10_000, w, 9_314 * 17, 10_000, "standard_ia", 10_000))
show("S3 Glacier Deep Archive", deep_archive(10_000, files, 205))
show("S3 Deep Archive, bulk restore out of AWS", deep_archive(10_000, files, 205, 10_000))

print("\nJob on EC2 in the bucket's region: 1,000 GB stored, 50,000 GB read in 8 MB ranges")
reads = 50_000_000 // 8
show("S3 through a gateway endpoint", s3(1_000, 0, reads))
show("R2, instance with a public address", r2(1_000, 0, reads))
show("R2, private subnet behind a NAT gateway", {**r2(1_000, 0, reads), "NAT": 50_000 * GIB * P["nat_gateway"]["per_gb"]})

print("\nCloudflare's own examples")
show("Standard, 1,000 x 1 GB, 1M reads", r2(1000, 1000, 1_000_000))
show("IA, same, all read 1,000 times", r2(1000, 1000, 1_000_000, 1_000_000, cls="infrequent"))
show("Asset hosting, 300M reads", r2(10, 100_000, 300_000_000))

print("\nSync of 10,000 unchanged files, 30 days")
for label, per_month in (("hourly", 720), ("every 5 minutes", 8640), ("every minute", 43200)):
    show(f"rclone sync, {label}", r2(0, 101 * per_month, 10_001 * per_month))
    show(f"aws s3 sync, {label}", r2(0, 10 * per_month, 0))
    show(f"rclone sync, S3, {label}", s3(0, 101 * per_month, 10_001 * per_month))

print("\nIA pays off while reads stay below this share of the stored data per month:")
for std in (0.015, 0.0185):
    print(f"  Standard at {std}: {(std - 0.01) / 0.01:.0%}")


# IA has no free tier and its operations round up to a full million, so one write costs $9.
std, ia, free = P["r2"]["standard"], P["r2"]["infrequent"], P["r2"]["free"]["storage_gb"]
for label, ops in (("writes only", ia["class_a_million"]), ("writes and reads", ia["class_a_million"] + ia["class_b_million"])):
    gb = (ops + std["storage_gb"] * free) / (std["storage_gb"] - ia["storage_gb"])
    print(f"IA beats Standard above {gb:,.0f} GB stored, {label} below one million each, nothing retrieved")

print("\nUpload volume per month covered by the free million Class A operations")
for tool, ops in (("rclone default", 208), ("aws s3 cp / boto3", 130), ("s5cmd", 23), ("rclone, 100M parts", 14)):
    print(f"  {tool:22}{1e6 / ops * 2**30 / 1e12:6.1f} TB in 1 GiB files")
