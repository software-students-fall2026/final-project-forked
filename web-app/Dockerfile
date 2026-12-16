FROM python:3.15-slim
WORKDIR /web-app
RUN pip install --no-cache-dir pipenv
COPY Pipfile Pipfile.lock ./
RUN pipenv install --system --deploy
COPY . .
EXPOSE 5000
CMD ["gunicorn", "app:app", "--bind=0.0.0.0:5000", "--workers=2", "--threads=8", "--timeout=60", "--access-logfile=-"]