#!/usr/bin/env python3
from tw_futures.ops.read_model import build_read_model

if __name__ == "__main__":
    model = build_read_model()
    print("overall:", model["overall"])
    print("wrote reports/ops/read_model.json")
