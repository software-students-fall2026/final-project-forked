FROM python:3.15-slim
WORKDIR /web-app
RUN pip install --no-cache-dir pipenv
COPY Pipfile Pipfile.lock ./
RUN pipenv install --system --deploy
COPY . .
EXPOSE 5000
CMD ["sh", "-c", "exec gunicorn app:app --bind=0.0.0.0:${WEB_APP_PORT:-5000} --workers=2 --threads=8 --timeout=60 --access-logfile=-"]