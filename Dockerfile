FROM python:3.12-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY portfolio/ portfolio/
COPY examples/ examples/
COPY run.py project.json ./
ENV PORTFOLIO_DB=/data/app.sqlite3
EXPOSE 8000
CMD ["python", "run.py", "--host", "0.0.0.0", "--port", "8000"]
