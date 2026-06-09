FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY app app
COPY static static
COPY scripts scripts
COPY benchmark benchmark
COPY knowledge_base knowledge_base
COPY nanobot_workspace nanobot_workspace
COPY nanobot_config.docker.json /root/.nanobot/config.json
EXPOSE 8000
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000"]
