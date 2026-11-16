#!/usr/bin/env python3
from tw_futures.execution.kill_switch import KillSwitch

if __name__ == "__main__":
    ks = KillSwitch()
    print("mode: paper-only")
    print("kill_switch:", ks.active)
    print("live: disabled")
