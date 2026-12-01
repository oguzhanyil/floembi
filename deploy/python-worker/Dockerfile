FROM python:3.13.15-slim
RUN python -m pip install --no-cache-dir --only-binary=:all: --no-deps pyarrow==26.0.1
COPY src/floem_bi/transform/arrow_worker.py /opt/floem/arrow_worker.py
USER 65532:65532
ENTRYPOINT ["/usr/local/bin/python", "-I", "-B", "/opt/floem/arrow_worker.py"]
