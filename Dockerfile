FROM python:3.13-slim
RUN apt-get update && apt-get install -y --no-install-recommends fonts-dejavu fonts-liberation \
 && rm -rf /var/lib/apt/lists/*
WORKDIR /srv
COPY fonts-ofl fonts-ofl
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY static static
RUN useradd -r -u 10001 vdp && mkdir /data && chown vdp /data
USER vdp
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
