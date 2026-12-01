# 0005 · Isolate the demo at startup

Starting the chart demo on a machine configured for private research must not select the operator's catalog, credentials or scheduled jobs. Use a dedicated browser entry and a loopback launcher with generated files and isolated state. Inject demo services rather than teaching production providers to return fictional prices on failure.

The demo can exercise shared research and option calculations without a market account. It does not exercise live provider identity, data rights or adjustment handling. Keep those acceptance checks separate.

[Launcher](../../scripts/start_demo.py) · [Demo harness](../../scripts/demo_harness.py) · [Browser journey](../../frontend/demo/offline-demo.spec.ts)
