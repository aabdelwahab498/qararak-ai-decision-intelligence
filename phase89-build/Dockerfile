FROM qararak-backend:gdal-88n

USER root

COPY independent_agents.py /app/phase89_independent_agents.py
COPY sitecustomize.py /usr/local/lib/python3.11/site-packages/sitecustomize.py

RUN chmod 644 \
    /app/phase89_independent_agents.py \
    /usr/local/lib/python3.11/site-packages/sitecustomize.py

USER appuser
