# KubeChron worker image: one image, many tasks (chosen by the container argument)
FROM python:3.12-alpine3.20

# pg_dump / pg_isready must match the PostgreSQL 16 server
RUN apk add --no-cache postgresql16-client tzdata \
 && adduser -D -u 1000 kubechron

WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY tasks ./tasks

ENV PYTHONUNBUFFERED=1 DATA_DIR=/data TZ=Asia/Kolkata
USER 1000
ENTRYPOINT ["python", "-m", "tasks.runner"]
CMD ["health-check"]
