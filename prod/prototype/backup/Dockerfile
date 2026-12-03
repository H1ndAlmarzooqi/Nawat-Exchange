# The backup service: PostgreSQL 16 client tools (pg_dump, pg_restore, psql) plus an SSH client
# for the optional off-host copy (NAWAT_OFFHOST, see backup.sh).
FROM postgres:16.10@sha256:21f6013073bc6b92830a2129570e2f5ec42a6c734b5a985a41e83aa58f54c3c1
RUN apt-get update && apt-get install -y --no-install-recommends openssh-client \
    && rm -rf /var/lib/apt/lists/*
