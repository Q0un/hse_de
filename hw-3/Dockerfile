FROM python:3.12.8-slim
WORKDIR /work
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY src src
COPY sql sql
COPY data data
ENTRYPOINT ["python", "src/mart.py"]
