# OrcaSlicer's binary and libraries come from the LinuxServer image; its desktop is never started.
FROM lscr.io/linuxserver/orcaslicer:v2.5.3-ls56
RUN /lsiopy/bin/pip install --no-cache-dir tinytuya
COPY fetch_profiles.py /app/
RUN /lsiopy/bin/python3 /app/fetch_profiles.py /app/profiles
COPY printq.py slicer.py settings.py energy.py orca_presets.py setup_plug.py index.html settings.html /app/
ENV HOME=/tmp
ENTRYPOINT ["/lsiopy/bin/python3", "-u", "/app/printq.py"]
