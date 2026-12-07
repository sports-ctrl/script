FROM python:3.12-slim
WORKDIR /app
RUN pip install --no-cache-dir 'psycopg[binary]>=3.2,<4'
COPY server.py .
ENV PYTHONDONTWRITEBYTECODE=1
CMD ["python","server.py"]
