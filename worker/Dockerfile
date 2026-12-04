# One image for all KubeChron tasks: python -m tasks.runner <task>
# Debian 13 (trixie): its postgresql-client (17) can pg_dump our PostgreSQL 16 server.
# Debian instead of Alpine because Kaniko (the Jenkins image builder) breaks Alpine's
# libcrypto links during `apk add`, while apt-based builds work.
FROM python:3.12-slim-trixie
RUN apt-get update \
 && apt-get install -y --no-install-recommends postgresql-client tzdata \
 && rm -rf /var/lib/apt/lists/* \
 && useradd -u 1000 -m kubechron
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY tasks ./tasks
ENV PYTHONUNBUFFERED=1 DATA_DIR=/data TZ=Asia/Kolkata
USER 1000
ENTRYPOINT ["python", "-m", "tasks.runner"]
CMD ["health-check"]
