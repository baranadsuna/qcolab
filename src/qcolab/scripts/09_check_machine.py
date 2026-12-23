# @name   Test: is my Colab working?
# @name_tr  Test: Colab'ım çalışıyor mu?
# @about  Asks the Colab machine what it is (CPU, memory, GPU) and times a matrix product on the CPU and,
# @about  if there is one, on the GPU. Needs no layer.
# @about_tr  Colab bilgisayarına ne olduğunu sorar (işlemci, hafıza, GPU) ve bir matris çarpımının ne kadar
# @about_tr  sürdüğünü ölçer. Katman gerekmez.
# @result  No map layer: a short text report, shown in the Result box of the panel.
# @result_tr  Harita katmanı gelmez: kısa bir yazı raporu gelir, panelin Sonuç kutusunda görünür.
# @inputs none
# @gpu    no
# @param  matrix_size 3000 | Matrix size for the speed test
# @param_tr  matrix_size | Hız testi için matris boyutu

import os
import platform
import sys
import time

import numpy as np
from qcolab_job import OUTPUT_DIR, PARAMS  # given by QColab when the job runs

lines = []


def say(text):
    print(text)
    lines.append(text)


say(f"Python {sys.version.split()[0]} on {platform.platform()}")
say(f"CPU cores: {os.cpu_count()}")
with open("/proc/meminfo") as fh:
    total_kb = int(fh.readline().split()[1])
say(f"Memory: {total_kb / 1024 / 1024:.1f} GB")

try:
    import torch
except ImportError:
    torch = None
if torch is not None and torch.cuda.is_available():
    say(f"GPU: {torch.cuda.get_device_name(0)}, {torch.cuda.get_device_properties(0).total_memory / 1024**3:.1f} GB")
else:
    say("GPU: none (CPU machine)" if torch is not None else "GPU: unknown (PyTorch is not installed)")

n = int(PARAMS["matrix_size"])
a = np.random.default_rng(0).random((n, n), dtype=np.float32)
t = time.perf_counter()
(a @ a).sum()
say(f"CPU: {n} x {n} matrix product in {time.perf_counter() - t:.2f} s")

if torch is not None and torch.cuda.is_available():
    g = torch.from_numpy(a).cuda()
    (g @ g).sum().item()                           # warm-up
    torch.cuda.synchronize()
    t = time.perf_counter()
    (g @ g).sum().item()
    torch.cuda.synchronize()
    say(f"GPU: the same product in {time.perf_counter() - t:.3f} s")

with open(os.path.join(OUTPUT_DIR, "machine_report.txt"), "w") as fh:
    fh.write("\n".join(lines) + "\n")
