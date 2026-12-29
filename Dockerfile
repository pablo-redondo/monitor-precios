FROM python:3.13-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1
WORKDIR /srv

COPY pyproject.toml ./
COPY app ./app
RUN pip install --no-cache-dir .
COPY alembic.ini start.sh ./
COPY alembic ./alembic

RUN useradd --no-create-home web
USER web

EXPOSE 8000
CMD ["sh", "start.sh"]
