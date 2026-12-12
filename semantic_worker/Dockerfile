FROM python:3.10-slim 

WORKDIR /app

COPY requirements.txt requirements.txt

RUN python -m pip install --no-cache-dir --upgrade pip
RUN python -m pip install --no-cache-dir torch==2.8.0 --index-url https://download.pytorch.org/whl/cpu
RUN python -m pip install --no-cache-dir -r requirements.txt

COPY . . 

CMD ["python", "worker.py"]