#!/bin/bash
cd "$(dirname "$0")"
source ~/miniconda3/etc/profile.d/conda.sh
conda activate genevault
uvicorn genevault.main:app --host 0.0.0.0 --port 19847 --reload
