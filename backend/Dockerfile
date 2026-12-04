FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt && useradd --create-home auctionforge && mkdir var && chown auctionforge var
COPY backend backend
COPY data/sample data/sample
COPY data/docs data/docs
COPY data/history data/history
COPY data/franchises.json data/auction_pool.csv data/
COPY data/knowledge/ipl-handbook.pdf data/knowledge/ipl-handbook.pdf
USER auctionforge
CMD ["uvicorn", "backend.app.api.main:app", "--host", "0.0.0.0", "--port", "8000"]
