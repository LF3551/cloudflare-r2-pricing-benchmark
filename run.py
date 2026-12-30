"""Run each tool through the counting proxy and print how many R2 operations it made.

usage: python run.py DATA_DIR OUT_FILE [RUNS]
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.request

import boto3

DATA, OUT = os.path.abspath(sys.argv[1]), os.path.abspath(sys.argv[2])
RUNS = int(sys.argv[3]) if len(sys.argv) > 3 else 3
PROXY = "http://127.0.0.1:19001"
KEY, SECRET = "dummy-access-key", "dummy-secret-key"
DOWN = tempfile.mkdtemp(prefix="r2bench-")

os.environ.update(
    AWS_ACCESS_KEY_ID=KEY, AWS_SECRET_ACCESS_KEY=SECRET, AWS_DEFAULT_REGION="auto",
    AWS_CONFIG_FILE="/dev/null", AWS_SHARED_CREDENTIALS_FILE="/dev/null",
    AWS_ENDPOINT_URL=PROXY, S3_ENDPOINT_URL=PROXY, RCLONE_CONFIG="/dev/null",
    RCLONE_CONFIG_R2_TYPE="s3", RCLONE_CONFIG_R2_PROVIDER="Cloudflare",
    RCLONE_CONFIG_R2_ENDPOINT=PROXY, RCLONE_CONFIG_R2_REGION="auto",
    RCLONE_CONFIG_R2_ACCESS_KEY_ID=KEY, RCLONE_CONFIG_R2_SECRET_ACCESS_KEY=SECRET,
)
s3 = boto3.client("s3")
BIG, SMALL = f"{DATA}/big.bin", f"{DATA}/small"


def sh(*cmd):
    subprocess.run(cmd, check=True, stdout=subprocess.DEVNULL)


def boto_small():
    for a in sorted(os.listdir(SMALL)):
        for b in sorted(os.listdir(f"{SMALL}/{a}")):
            s3.upload_file(f"{SMALL}/{a}/{b}", "boto", f"small/{a}/{b}")


def boto_list():
    for _ in s3.get_paginator("list_objects_v2").paginate(Bucket="boto"):
        pass


R = "r2:rclone"
CASES = [
    ("upload 1 GiB", "aws s3 cp", lambda: sh("aws", "s3", "cp", BIG, "s3://aws/big.bin", "--only-show-errors")),
    ("upload 1 GiB", "rclone copy", lambda: sh("rclone", "copy", BIG, R)),
    ("upload 1 GiB", "rclone copy, 100M parts", lambda: sh(
        "rclone", "copy", BIG, "r2:rclone100", "--s3-upload-cutoff", "100M", "--s3-chunk-size", "100M")),
    ("upload 1 GiB", "boto3 upload_file", lambda: s3.upload_file(BIG, "boto", "big.bin")),
    ("upload 1 GiB", "s5cmd cp", lambda: sh("s5cmd", "cp", BIG, "s3://s5cmd/big.bin")),
    ("download 1 GiB", "aws s3 cp", lambda: sh("aws", "s3", "cp", "s3://aws/big.bin", f"{DOWN}/a.bin", "--only-show-errors")),
    ("download 1 GiB", "rclone copy", lambda: sh("rclone", "copy", f"{R}/big.bin", f"{DOWN}/r")),
    ("download 1 GiB", "boto3 download_file", lambda: s3.download_file("boto", "big.bin", f"{DOWN}/b.bin")),
    ("download 1 GiB", "s5cmd cp", lambda: sh("s5cmd", "cp", "s3://s5cmd/big.bin", f"{DOWN}/s.bin")),
    ("download 1 GiB", "curl, one GET", lambda: sh(
        "curl", "-s", "-o", f"{DOWN}/c.bin", s3.generate_presigned_url("get_object", Params={"Bucket": "aws", "Key": "big.bin"}))),
    ("upload 10,000 files", "aws s3 sync", lambda: sh("aws", "s3", "sync", SMALL, "s3://aws/small", "--only-show-errors")),
    ("upload 10,000 files", "rclone sync", lambda: sh("rclone", "sync", SMALL, f"{R}/small")),
    ("upload 10,000 files", "boto3 upload_file", boto_small),
    ("upload 10,000 files", "s5cmd sync", lambda: sh("s5cmd", "sync", f"{SMALL}/", "s3://s5cmd/small/")),
    ("sync, nothing changed", "aws s3 sync", lambda: sh("aws", "s3", "sync", SMALL, "s3://aws/small", "--only-show-errors")),
    ("sync, nothing changed", "rclone sync", lambda: sh("rclone", "sync", SMALL, f"{R}/small")),
    ("sync, nothing changed", "rclone sync --fast-list", lambda: sh("rclone", "sync", SMALL, f"{R}/small", "--fast-list")),
    ("sync, nothing changed", "rclone sync --checksum", lambda: sh("rclone", "sync", SMALL, f"{R}/small", "--checksum")),
    ("sync, nothing changed", "rclone sync --checksum --fast-list", lambda: sh(
        "rclone", "sync", SMALL, f"{R}/small", "--checksum", "--fast-list")),
    ("sync, nothing changed", "s5cmd sync", lambda: sh("s5cmd", "sync", f"{SMALL}/", "s3://s5cmd/small/")),
    ("list everything", "aws s3 ls --recursive", lambda: sh("aws", "s3", "ls", "s3://aws", "--recursive")),
    ("list everything", "rclone size", lambda: sh("rclone", "size", R)),
    ("list everything", "rclone lsl", lambda: sh("rclone", "lsl", R)),
    ("list everything", "boto3 paginator", boto_list),
    ("list everything", "s5cmd ls", lambda: sh("s5cmd", "ls", "s3://s5cmd/*")),
    ("delete 10,000 files", "aws s3 rm --recursive", lambda: sh("aws", "s3", "rm", "s3://aws/small", "--recursive", "--only-show-errors")),
    ("delete 10,000 files", "rclone delete", lambda: sh("rclone", "delete", f"{R}/small")),
    ("delete 10,000 files", "s5cmd rm", lambda: sh("s5cmd", "rm", "s3://s5cmd/small/*")),
]


def counts():
    time.sleep(0.3)
    with urllib.request.urlopen(f"{PROXY}/__counts") as r:
        return json.load(r)


def reset():
    urllib.request.urlopen(urllib.request.Request(f"{PROXY}/__reset", method="POST")).read()


def clean():
    for bucket in s3.list_buckets()["Buckets"]:
        name = bucket["Name"]
        for page in s3.get_paginator("list_objects_v2").paginate(Bucket=name):
            keys = [{"Key": o["Key"]} for o in page.get("Contents", [])]
            if keys:
                s3.delete_objects(Bucket=name, Delete={"Objects": keys})
        s3.delete_bucket(Bucket=name)


rows = []
for run in range(1, RUNS + 1):
    clean()
    shutil.rmtree(DOWN)  # rclone skips a download when the file is already there
    os.makedirs(DOWN)
    for name in ("aws", "rclone", "rclone100", "boto", "s5cmd"):
        s3.create_bucket(Bucket=name)
    for task, tool, fn in CASES:
        reset()
        fn()
        c = counts()
        rows.append({"run": run, "task": task, "tool": tool, **c, "ranges": c["ranges"][:3], "ranged": len(c["ranges"])})
        k = c["classes"]
        print(f"{run} {task:24}{tool:36} A={k['A']:<7} B={k['B']:<7} free={k['free']:<7} other={k['not listed']:<4} {c['ops']} {c['status']}", flush=True)
clean()
shutil.rmtree(DOWN)
with open(OUT, "w") as f:
    json.dump(rows, f, indent=1)
