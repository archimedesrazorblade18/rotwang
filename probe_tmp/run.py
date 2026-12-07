import runpy, sys
runpy.run_path(sys.argv[1] if len(sys.argv) > 1 else "probe_tmp/asc_probe.py", run_name="__main__")
