FROM python:3.12-slim
ENV PYTHONUNBUFFERED=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 MKL_NUM_THREADS=1
WORKDIR /opt/program
COPY requirements-container.txt .
RUN pip install --no-cache-dir -r requirements-container.txt
COPY model.py .
ENTRYPOINT ["python", "/opt/program/model.py"]
