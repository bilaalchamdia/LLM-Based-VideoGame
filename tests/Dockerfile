FROM python:3.10-slim

WORKDIR /app

RUN pip install --no-cache-dir pytest requests

COPY test_system.py .

CMD ["pytest", "-v", "test_system.py"]