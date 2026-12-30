# The API image. It is NOT where submitted code runs: it needs a jail for that
# (see Dockerfile.sandbox and the deployment notes in README.md).
FROM python:3.12-slim

# g++ and python3 are needed because the API compiles a submitted .cpp inside the
# sandbox image, not here - but the CLI paths in judge.py still expect a compiler
# to exist for the local (unjailed) mode, so it is installed and left unused.
RUN apt-get update && apt-get install -y --no-install-recommends \
        g++ ca-certificates && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY api/requirements.txt /app/api/requirements.txt
RUN pip install --no-cache-dir -r /app/api/requirements.txt

# judgekit, the bundled problems and the specs
COPY judge.py demo.py /app/
COPY judgekit /app/judgekit
COPY problems /app/problems
COPY specs /app/specs
COPY solutions /app/solutions
COPY api /app/api
COPY web/dist /app/web/dist

# Runs are written here. Mount a volume, or accept that a restart forgets them.
ENV JUDGE_RUNS_DIR=/data/runs \
    JUDGE_SANDBOX=docker \
    JUDGE_SANDBOX_IMAGE=counterexample-judge:1.2 \
    JUDGE_PORT=8000 \
    JUDGE_HOST=0.0.0.0
VOLUME ["/data"]
EXPOSE 8000
CMD ["python", "-m", "api.app"]
