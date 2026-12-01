FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home auctionforge && mkdir var && chown auctionforge var
COPY backend backend
COPY data/knowledge/ipl-handbook.pdf data/knowledge/ipl-handbook.pdf
USER auctionforge
CMD ["uvicorn", "backend.app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
