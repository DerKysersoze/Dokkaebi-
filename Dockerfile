FROM python:3.12-slim

WORKDIR /app
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1

COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

COPY . .

EXPOSE 8100 8101
# Default: the REST gateway. The compose file overrides per service
# (api / worker / mcp), and the same image ships to any host.
CMD ["uvicorn", "server.main:app", "--host", "0.0.0.0", "--port", "8100"]
