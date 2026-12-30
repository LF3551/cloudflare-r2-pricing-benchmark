"""Create the test data: one 1 GiB file and 10,000 files of 4 KiB in 100 folders."""
import os
import sys

root = sys.argv[1]
os.makedirs(root, exist_ok=True)
with open(f"{root}/big.bin", "wb") as f:
    for _ in range(1024):
        f.write(os.urandom(1 << 20))
for a in range(100):
    os.makedirs(f"{root}/small/{a:02d}", exist_ok=True)
    for b in range(100):
        with open(f"{root}/small/{a:02d}/{b:02d}.txt", "wb") as f:
            f.write(os.urandom(4096))
