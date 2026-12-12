FROM python:3.10-slim

WORKDIR /app

COPY requirements.txt requirements.txt
RUN pip install -r requirements.txt 

COPY . .

CMD ["fastapi", "run", "main.py", "--host=0.0.0.0", "--port=8000"]